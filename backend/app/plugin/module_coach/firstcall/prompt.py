"""首轮深度沟通的输入来源表与提示词构造。

**来源编号（唯一口径）**：按 [简历 → 网搜/内线材料 → 岗位 JD] 的顺序**连续**编号
``S1..Sn``（缺简历时第一条材料就是 ``S1``）—— 编号既是提示词里让模型引用的锚点，
也是服务端 ``align_brief`` 清洗 ``facts[].source_id`` 的白名单：两处共用同一份
``build_source_index``，不会出现「提示词写 S2、清洗表认 S1」的错位。

**缺料显式写固定文案**（``暂无简历`` / ``暂无网搜材料`` / ``暂无岗位JD``）——
与 callprep 的「材料缺失必须显式说明」同一条纪律：缺料不写出来，模型就会自己编。

**超长截断**：简历 / 材料 / JD 各有上限（``RESUME_PROMPT_MAX_CHARS`` 等）——
提示词必须可控；截断发生在来源表构建时，提示词与清洗表看到的是同一份正文。

**提示词标记**：必须含 ``candidate_snapshot`` / ``entry_points`` / ``structured_pitch``
（假网关按它分流到首轮场景），且不得含其它场景的标记（``简历原文`` / ``沟通提纲`` /
``must_ask`` / ``评判维度`` / ``verdict`` / ``沟通纪要`` 等）—— 否则本地验收会被
假网关误分流成别的场景。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .constants import (
    CALL_GOALS,
    CAREER_PROBLEM_TYPES,
    CLOSING_CHECKS,
    DEFAULT_CREDIBILITY,
    JD_PROMPT_MAX_CHARS,
    MATERIAL_CONTENT_MAX_CHARS,
    MOTIVATION_POINTS,
    NO_JD_TEXT,
    NO_MATERIALS_TEXT,
    NO_RESUME_TEXT,
    RESISTANCE_POINTS,
    RESUME_PROMPT_MAX_CHARS,
    SOURCE_TYPE_LABELS,
)


@dataclass(frozen=True)
class MaterialInput:
    """一条待进提示词的网搜/内线材料（与 ORM 行解耦的轻量入参）。"""

    source_type: str
    title: str
    url: str | None
    content: str
    credibility: str


@dataclass(frozen=True)
class SourceEntry:
    """来源表里的一项（提示词渲染与来源清洗共用）。"""

    source_id: str
    source_type: str
    source_ref: str
    credibility: str
    label: str
    body: str
    url: str | None = None
    collected_at: str | None = None


def _truncate(text: str, limit: int) -> str:
    """按字符上限截断正文。"""
    return text[:limit]


def build_source_index(
    resume_text: str | None,
    materials: Sequence[MaterialInput],
    jd_text: str | None,
) -> dict[str, SourceEntry]:
    """按 [简历 → 材料 → JD] 连续编号构造来源表 ``S1..Sn``。

    参数:
    - resume_text (str | None): 已解析简历正文；空则无简历来源。
    - materials (Sequence[MaterialInput]): 材料列表（按展示顺序编号）。
    - jd_text (str | None): 岗位 JD 正文；空则无 JD 来源。

    返回:
    - dict[str, SourceEntry]: ``{"S1": SourceEntry, ...}``（保持编号顺序）。
    """
    index: dict[str, SourceEntry] = {}
    seq = 0

    if resume_text and resume_text.strip():
        seq += 1
        sid = f"S{seq}"
        index[sid] = SourceEntry(
            source_id=sid,
            source_type="简历",
            source_ref=f"{sid} 简历",
            credibility="高",
            label="简历",
            body=_truncate(resume_text.strip(), RESUME_PROMPT_MAX_CHARS),
        )

    for material in materials:
        seq += 1
        sid = f"S{seq}"
        type_label = SOURCE_TYPE_LABELS.get(material.source_type, "其他")
        label = f"{type_label}：{material.title}"
        ref = f"{sid} {label}"
        if material.url:
            ref = f"{ref}（{material.url}）"
        index[sid] = SourceEntry(
            source_id=sid,
            source_type=type_label,
            source_ref=ref,
            credibility=material.credibility or DEFAULT_CREDIBILITY,
            label=label,
            body=_truncate(material.content.strip(), MATERIAL_CONTENT_MAX_CHARS),
            url=material.url,
        )

    if jd_text and jd_text.strip():
        seq += 1
        sid = f"S{seq}"
        index[sid] = SourceEntry(
            source_id=sid,
            source_type="岗位JD",
            source_ref=f"{sid} 岗位JD",
            credibility="高",
            label="岗位JD",
            body=_truncate(jd_text.strip(), JD_PROMPT_MAX_CHARS),
        )

    return index


def _render_source(entry: SourceEntry) -> str:
    """渲染一条来源块（``[S{n}] 标题`` 行供假网关解析来源编号）。"""
    lines = [f"[{entry.source_id}] {entry.label}"]
    if entry.source_type == "简历":
        lines.append(entry.body)
    elif entry.source_type == "岗位JD":
        lines.append(entry.body)
    else:
        lines.append(f"URL：{entry.url or '未填写'}")
        lines.append(f"可信度：{entry.credibility}")
        lines.append(f"采集时间：{entry.collected_at or '未填写'}")
        lines.append(f"内容：{entry.body}")
    return "\n".join(lines)


def _render_profile(case_profile: Mapping[str, Any]) -> str:
    """渲染候选人档案块（缺字段写「未填写」）。"""

    def pick(key: str) -> str:
        value = case_profile.get(key)
        text = "" if value is None else str(value).strip()
        return text or "未填写"

    return "\n".join(
        [
            "## 候选人档案",
            f"姓名：{pick('name')}",
            f"目标岗位：{pick('job_title')}",
            f"目标公司：{pick('job_company')}",
            f"当前公司：{pick('current_company')}",
            f"当前职位：{pick('current_title')}",
        ]
    )


def _render_materials_block(source_index: Mapping[str, SourceEntry]) -> str:
    """渲染输入材料块（缺哪类就写哪类的固定文案）。"""
    entries = list(source_index.values())
    resume_entries = [e for e in entries if e.source_type == "简历"]
    material_entries = [e for e in entries if e.source_type not in ("简历", "岗位JD")]
    jd_entries = [e for e in entries if e.source_type == "岗位JD"]

    lines = ["## 输入材料（引用编号必须来自这里）"]
    if resume_entries:
        lines.extend(_render_source(e) for e in resume_entries)
    else:
        lines.append(f"简历：{NO_RESUME_TEXT}")
    lines.append("")
    if material_entries:
        lines.extend(_render_source(e) for e in material_entries)
    else:
        lines.append(f"网搜/内线材料：{NO_MATERIALS_TEXT}")
    lines.append("")
    if jd_entries:
        lines.extend(_render_source(e) for e in jd_entries)
    else:
        lines.append(f"岗位 JD：{NO_JD_TEXT}")
    return "\n".join(lines)


def build_firstcall_prompt(
    case_profile: Mapping[str, Any],
    resume_text: str | None,
    materials: Sequence[MaterialInput],
    jd_text: str | None,
    source_index: Mapping[str, SourceEntry],
) -> str:
    """构造《首轮深度沟通要点》的提示词。

    参数:
    - case_profile (Mapping[str, Any]): 候选人档案字段（name / job_title / job_company /
      current_company / current_title）。
    - resume_text (str | None): 简历正文（保留入参：调用方与来源表同源构造）。
    - materials (Sequence[MaterialInput]): 材料列表（保留入参：同上）。
    - jd_text (str | None): 岗位 JD 正文（保留入参：同上）。
    - source_index (Mapping[str, SourceEntry]): ``build_source_index`` 的结果。

    返回:
    - str: 提示词全文（正文渲染一律以 ``source_index`` 为准，保证编号与清洗表一致）。
    """
    del resume_text, materials, jd_text  # 正文以 source_index 为唯一渲染来源

    motivation_lines = "\n".join(f"- {key} · {name}" for key, name in MOTIVATION_POINTS)
    resistance_lines = "\n".join(f"- {key} · {name}" for key, name in RESISTANCE_POINTS)
    closing_lines = "\n".join(f"- {key} · {name}" for key, name in CLOSING_CHECKS)

    career_options = "|".join(CAREER_PROBLEM_TYPES)
    goal_options = "|".join(CALL_GOALS)

    structure = (
        "## 输出结构（只输出一个 JSON 对象，字段名逐字使用）\n"
        "{\n"
        '  "candidate_snapshot": "候选人速览（1–3 句）",\n'
        f'  "career_problem_type": "{career_options} 五选一",\n'
        '  "career_problem_reason": "判断理由",\n'
        f'  "call_goal": "{goal_options} 三选一",\n'
        '  "goal_reason": "目标理由",\n'
        '  "facts": [{"id": "F1", "source_id": "S1", "content": "关键事实", "value": "对本次沟通的作用"}],\n'
        '  "entry_points": [{"priority": 1, "type": "市场动态|简历问题|个人成果|公司变化|其他", '
        '"basis_fact_ids": ["F1"], "script": "一句话切入脚本"}],\n'
        '  "motivations": [{"key": "M1", "name": "模板名称", "prediction": "预判（依据）", '
        '"basis_fact_ids": ["F1"], "light_question": "轻问", "deep_question": "深问", '
        '"hit_signal": "命中信号", "leverage": "可放大的抓手"}],\n'
        '  "resistances": [{"key": "R1", "name": "模板名称", "prediction": "预判（依据）", '
        '"basis_fact_ids": ["F1"], "light_question": "轻问", "deep_question": "深问", '
        '"hit_signal": "命中信号", "elimination": "消除方向"}],\n'
        '  "closing_checks": [{"key": "C1", "name": "模板名称", "question": "可以这么问", "answer_hint": "记录提示"}],\n'
        '  "notice_points": ["本次通话注意点"],\n'
        '  "script": {"opening_30s": "开场（30 秒内，不卖职位）", "entry": "切入", "transition": "过渡到排查", '
        '"motivation_probes": ["动力试探话术"], "resistance_reframes": ["阻力消除话术"], '
        '"objection_handling": [{"candidate_says": "候选人说", "response": "应对"}], '
        '"closing_next_step": "收尾与下一步", "structured_pitch": "结构化岗位推荐话术（不用于开场）"}\n'
        "}"
    )

    return "\n\n".join(
        [
            (
                "你是资深猎头顾问的首轮深度沟通准备助手。请根据候选人档案与输入材料，"
                "生成一份《首轮深度沟通要点》，只输出 JSON。"
            ),
            (
                "## 纪律（必须遵守）\n"
                "1. 先事实、后判断：所有预判都要能回指到输入材料里的事实；facts 的 id 供 basis_fact_ids 引用。\n"
                "2. facts 的 source_id 只能取下面输入材料的编号（[S1]..[Sn]）；材料没写的内容不要脑补。\n"
                "3. 没有事实依据时，basis_fact_ids 留空，并在 prediction 里写明「待核实」；绝不编造数字、公司或经历。\n"
                "4. 不开口推职位：通话目标是先建深度链接时，话术里不要推销岗位；结构化推荐话术只放在 structured_pitch。\n"
                "5. 判定由顾问在通话中确认（命中 / 排除 / 待确认），你只给预判，不替顾问下结论。\n"
                "6. 只输出一个合法 JSON 对象，不要额外解释。"
            ),
            _render_profile(case_profile),
            _render_materials_block(source_index),
            structure,
            (
                "## 动力点（必须恰好 10 条，key 与名称逐字使用）\n" + motivation_lines
            ),
            (
                "## 阻力点（必须恰好 10 条，key 与名称逐字使用）\n" + resistance_lines
            ),
            (
                "## 收尾必确认四项（必须恰好 4 条，key 与名称逐字使用）\n" + closing_lines
            ),
        ]
    )
