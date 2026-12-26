"""首轮深度沟通 —— 模板对齐 / 提示词 / 防编造清洗（纯函数单元测试，不登录、不连库）。

守护五件事：

1. **模板逐字对齐**：20 个动力/阻力点与收尾 4 项必须与
   ``docs/双三角/模板-首轮深度沟通要点-v1.md`` 逐字一致（不是凭记忆手抄）；
2. **来源编号连续**：按 [简历 → 网搜/内线材料 → 岗位 JD] 顺序编号 ``S1..Sn``，
   缺简历时第一条材料就是 ``S1``（提示词与清洗表共用同一份编号）；
3. **提示词纪律**：缺料显式写「暂无简历 / 暂无网搜材料 / 暂无岗位JD」；
   写清「先事实后判断 / 无依据标待核实 / 不开口推职位」；
   含假网关分流标记，且**不含**其它场景标记（避免被误认成诊断/提纲/抽取）；
4. **模板强制对齐**：缺乏/多余/重复/未知 key → 502（``RET.BAD_GATEWAY``），
   合规模板（即使乱序）被归一为模板顺序并由服务端覆盖名称；
5. **防编造清洗**：未知来源的 fact 被丢弃；引用不存在事实的要点
   ``basis_status="待核实"`` 且 ``basis_fact_ids=[]``；fact 的来源字段由服务端
   按输入来源表覆盖（不采信模型回写）；所有点初始 ``verdict="待确认"``。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.plugin.module_coach.firstcall import constants as C
from app.plugin.module_coach.firstcall.prompt import (
    MaterialInput,
    build_firstcall_prompt,
    build_source_index,
)
from app.plugin.module_coach.firstcall.schema import (
    FirstCallBriefOut,
    FirstCallClosingOut,
    FirstCallEntryPointOut,
    FirstCallFactOut,
    FirstCallPointOut,
    FirstCallScriptOut,
)
from app.plugin.module_coach.firstcall.service import align_brief

TEMPLATE_DOC = Path(__file__).resolve().parents[2] / "docs" / "双三角" / "模板-首轮深度沟通要点-v1.md"


def _doc_point_titles() -> tuple[list[str], list[str]]:
    """从模板 v1 文档抽取 10 动力 + 10 阻力标题（唯一事实来源）。"""
    assert TEMPLATE_DOC.is_file(), f"缺少模板文档：{TEMPLATE_DOC}"
    text = TEMPLATE_DOC.read_text(encoding="utf-8")
    motivations = [m.strip() for m in re.findall(r"^## 动力 \d+ · (.+)$", text, re.M)]
    resistances = [m.strip() for m in re.findall(r"^## 阻力 \d+ · (.+)$", text, re.M)]
    return motivations, resistances


def _doc_closing_titles() -> list[str]:
    """从模板 v1 文档 §5.1 必确认四项表格抽取名称。"""
    text = TEMPLATE_DOC.read_text(encoding="utf-8")
    block = text.split("## 5.1 必确认四项", 1)[1].split("## 5.2", 1)[0]
    rows = re.findall(r"^\|\s*\d\s*\|\s*([^|]+?)\s*\|", block, re.M)
    return [r.strip() for r in rows]


# ============================================================
# 1) 模板逐字对齐
# ============================================================


def test_template_points_match_v1_doc() -> None:
    """20 点 key/名称与收尾 4 项必须与模板 v1 文档逐字一致。"""
    doc_motivations, doc_resistances = _doc_point_titles()
    assert len(doc_motivations) == 10
    assert len(doc_resistances) == 10

    assert [k for k, _ in C.MOTIVATION_POINTS] == [f"M{i}" for i in range(1, 11)]
    assert [n for _, n in C.MOTIVATION_POINTS] == doc_motivations
    assert [k for k, _ in C.RESISTANCE_POINTS] == [f"R{i}" for i in range(1, 11)]
    assert [n for _, n in C.RESISTANCE_POINTS] == doc_resistances

    doc_closings = _doc_closing_titles()
    assert len(doc_closings) == 4
    assert [k for k, _ in C.CLOSING_CHECKS] == ["C1", "C2", "C3", "C4"]
    assert [n for _, n in C.CLOSING_CHECKS] == doc_closings

    assert C.POINT_KEYS == frozenset([f"M{i}" for i in range(1, 11)] + [f"R{i}" for i in range(1, 11)])


# ============================================================
# 2) 来源编号连续
# ============================================================


def test_source_index_numbers_contiguously() -> None:
    """有简历：S1=简历、S2..=材料、S{n}=JD；无简历：第一条材料就是 S1；无 JD 无 JD 来源。"""
    materials = [
        MaterialInput(source_type="web_person", title="研究员访谈", url="https://example.com/a", content="内容A", credibility="高"),
        MaterialInput(source_type="web_company", title="公司合并公告", url=None, content="内容B", credibility="中"),
    ]
    with_all = build_source_index(resume_text="简历正文", materials=materials, jd_text="岗位要求")
    assert list(with_all.keys()) == ["S1", "S2", "S3", "S4"]
    assert with_all["S1"].source_type == "简历"
    assert with_all["S1"].source_ref == "S1 简历"
    assert with_all["S1"].credibility == "高"
    assert with_all["S2"].source_type == "网搜·个人"
    assert "网搜·个人：研究员访谈" in with_all["S2"].source_ref
    assert "https://example.com/a" in with_all["S2"].source_ref
    assert with_all["S2"].credibility == "高"
    assert with_all["S3"].source_type == "网搜·公司"
    assert with_all["S3"].credibility == "中"
    assert with_all["S4"].source_type == "岗位JD"
    assert with_all["S4"].source_ref == "S4 岗位JD"
    assert with_all["S4"].credibility == "高"

    no_resume = build_source_index(resume_text=None, materials=materials, jd_text=None)
    assert list(no_resume.keys()) == ["S1", "S2"]
    assert no_resume["S1"].source_type == "网搜·个人"
    assert no_resume["S2"].source_type == "网搜·公司"
    assert all(entry.source_type != "岗位JD" for entry in no_resume.values())

    jd_only = build_source_index(resume_text=None, materials=[], jd_text="岗位要求")
    assert list(jd_only.keys()) == ["S1"]
    assert jd_only["S1"].source_type == "岗位JD"


def test_source_index_truncates_overlong_bodies() -> None:
    """超长正文按各自上限截断（简历 / 材料 / JD 不同上限）。"""
    resume = "简" * (C.RESUME_PROMPT_MAX_CHARS + 50)
    material = MaterialInput(source_type="other", title="t", url=None, content="料" * (C.MATERIAL_CONTENT_MAX_CHARS + 50), credibility="低")
    jd = "岗" * (C.JD_PROMPT_MAX_CHARS + 50)
    index = build_source_index(resume_text=resume, materials=[material], jd_text=jd)
    assert len(index["S1"].body) == C.RESUME_PROMPT_MAX_CHARS
    assert len(index["S2"].body) == C.MATERIAL_CONTENT_MAX_CHARS
    assert len(index["S3"].body) == C.JD_PROMPT_MAX_CHARS


# ============================================================
# 3) 提示词内容与纪律
# ============================================================


def _prompt_all_present() -> str:
    """构造一份「简历 + 1 条材料 + JD 全有」的提示词。"""
    material = MaterialInput(source_type="web_person", title="研究员访谈", url="https://example.com/a", content="材料正文甲", credibility="高")
    index = build_source_index(resume_text="简历正文乙", materials=[material], jd_text="岗位要求丙")
    return build_firstcall_prompt(
        case_profile={"name": "候选人甲", "job_title": "研究员", "job_company": "某机构", "current_company": "某公司", "current_title": "高级研究员"},
        resume_text="简历正文乙",
        materials=[material],
        jd_text="岗位要求丙",
        source_index=index,
    )


def test_prompt_states_missing_material_texts() -> None:
    """缺料必须显式写固定文案，不许让模型自己补。"""
    empty = build_firstcall_prompt(
        case_profile={"name": "候选人甲"},
        resume_text=None,
        materials=[],
        jd_text=None,
        source_index={},
    )
    assert C.NO_RESUME_TEXT in empty
    assert C.NO_MATERIALS_TEXT in empty
    assert C.NO_JD_TEXT in empty

    full = _prompt_all_present()
    assert C.NO_RESUME_TEXT not in full
    assert C.NO_MATERIALS_TEXT not in full
    assert C.NO_JD_TEXT not in full
    assert "简历正文乙" in full
    assert "材料正文甲" in full
    assert "岗位要求丙" in full


def test_prompt_contains_template_and_markers() -> None:
    """提示词必须含 20 点 key+名称（逐字）、C1..C4、纪律声明与假网关分流标记。"""
    prompt = _prompt_all_present()

    for key, name in C.MOTIVATION_POINTS + C.RESISTANCE_POINTS:
        assert f"- {key} · {name}" in prompt, f"缺少模板行：{key} · {name}"
    for key, name in C.CLOSING_CHECKS:
        assert f"- {key} · {name}" in prompt, f"缺少收尾行：{key} · {name}"

    # 纪律声明（先事实后判断 / 待核实 / 不开口推职位）
    assert "先事实" in prompt
    assert C.BASIS_PENDING_TEXT in prompt
    assert "不开口推职位" in prompt

    # 假网关分流标记（scripts/mock_llm_gateway.py::_FIRSTCALL_MARKERS 逐字一致）
    for marker in ("candidate_snapshot", "entry_points", "structured_pitch"):
        assert marker in prompt, f"缺少首轮场景标记：{marker}"

    # 不得含其它场景的标记（否则会被假网关误分流 / 触发错场景解析）
    for forbidden in (
        "简历原文",
        "沟通提纲",
        "must_ask",
        "talking_points",
        "评判维度",
        "dimension_key",
        "findings",
        "verdict",
        "沟通纪要",
        "experiences",
    ):
        assert forbidden not in prompt, f"提示词不应包含其它场景标记：{forbidden}"

    # 来源编号行格式（假网关按 `[S{n}] 标题` 解析来源）
    assert "[S1] 简历" in prompt
    assert "[S2] 网搜·个人：研究员访谈" in prompt
    assert "[S3] 岗位JD" in prompt


# ============================================================
# 4) & 5) 模板对齐 + 防编造清洗
# ============================================================


def _materials() -> list[MaterialInput]:
    """一条网搜材料（用于构造来源表）。"""
    return [MaterialInput(source_type="web_person", title="研究员访谈", url="https://example.com/a", content="内容A", credibility="高")]


def _point(key: str, name: str = "", *, basis=("F1",), **overrides) -> FirstCallPointOut:
    """构造一个要点（默认带合法依据 F1）。"""
    data = {
        "key": key,
        "name": name or f"模型自拟名称-{key}",
        "prediction": f"预判-{key}",
        "basis_fact_ids": list(basis),
        "light_question": f"轻问-{key}",
        "deep_question": f"深问-{key}",
        "hit_signal": f"信号-{key}",
        "leverage": f"抓手-{key}",
        "elimination": f"消除-{key}",
    }
    data.update(overrides)
    return FirstCallPointOut(**data)


def _valid_motivations() -> list[FirstCallPointOut]:
    return [_point(k) for k, _ in C.MOTIVATION_POINTS]


def _valid_resistances() -> list[FirstCallPointOut]:
    return [_point(k) for k, _ in C.RESISTANCE_POINTS]


def _valid_closings() -> list[FirstCallClosingOut]:
    return [FirstCallClosingOut(key=k, name=f"模型自拟-{k}", question=f"问-{k}", answer_hint=f"记-{k}") for k, _ in C.CLOSING_CHECKS]


def _brief(**overrides) -> FirstCallBriefOut:
    """构造一份合规模板的首轮要点（可逐项覆盖）。"""
    data = {
        "candidate_snapshot": "候选人速览",
        "career_problem_type": "正常看机会",
        "career_problem_reason": "理由",
        "call_goal": "先建深度链接",
        "goal_reason": "目标理由",
        "facts": [
            FirstCallFactOut(
                id="F1",
                source_id="S1",
                source_type="模型伪造类型",
                source_ref="模型伪造出处",
                content="事实一",
                value="作用一",
                credibility="低",
            )
        ],
        "entry_points": [
            FirstCallEntryPointOut(priority=1, type="市场动态", basis_fact_ids=["F1"], script="切入脚本"),
        ],
        "motivations": _valid_motivations(),
        "resistances": _valid_resistances(),
        "closing_checks": _valid_closings(),
        "notice_points": ["注意点一"],
        "script": FirstCallScriptOut(opening_30s="开场", entry="切入", transition="过渡", closing_next_step="收尾", structured_pitch="结构化话术"),
    }
    data.update(overrides)
    return FirstCallBriefOut(**data)


def _assert_502(coro_factory) -> None:
    """断言调用抛 502 业务异常（上游模型产出不符合模板）。"""
    with pytest.raises(CustomException) as excinfo:
        coro_factory()
    assert excinfo.value.code == RET.BAD_GATEWAY.code, excinfo.value.msg


def test_align_rejects_missing_unknown_duplicate_points() -> None:
    """缺乏 / 未知 / 重复 key 一律 502（不静默补齐）。"""
    index = build_source_index(resume_text="简历正文", materials=_materials(), jd_text="岗位要求")

    # 缺 M3
    missing = _valid_motivations()
    missing = [p for p in missing if p.key != "M3"]
    _assert_502(lambda: align_brief(_brief(motivations=missing), index))

    # 多/未知 key（M99）
    unknown = _valid_motivations()
    unknown[-1] = _point("M99")
    _assert_502(lambda: align_brief(_brief(motivations=unknown), index))

    # 重复 key（两个 M1，缺 M2）
    duplicate = _valid_motivations()
    duplicate[1] = _point("M1")
    _assert_502(lambda: align_brief(_brief(motivations=duplicate), index))

    # 阻力缺 R10
    res_missing = _valid_resistances()[:-1]
    _assert_502(lambda: align_brief(_brief(resistances=res_missing), index))

    # 收尾少一项
    _assert_502(lambda: align_brief(_brief(closing_checks=_valid_closings()[:-1]), index))

    # 收尾未知 key
    bad_closings = _valid_closings()
    bad_closings[-1] = FirstCallClosingOut(key="C9", name="x", question="q")
    _assert_502(lambda: align_brief(_brief(closing_checks=bad_closings), index))


def test_align_normalizes_order_names_and_initial_state() -> None:
    """合规模板（乱序）被归一为模板顺序、覆盖名称、全部点初始「待确认」。"""
    index = build_source_index(resume_text="简历正文", materials=_materials(), jd_text="岗位要求")

    shuffled_m = list(reversed(_valid_motivations()))
    # 模型自带判定：服务端必须重置为初始态（AI 只预判，判定由顾问签字）
    shuffled_m[0] = shuffled_m[0].model_copy(update={"verdict": "命中", "strength": "强", "evidence": "模型自填证据"})
    shuffled_r = list(reversed(_valid_resistances()))
    shuffled_c = list(reversed(_valid_closings()))

    aligned = align_brief(
        _brief(motivations=shuffled_m, resistances=shuffled_r, closing_checks=shuffled_c),
        index,
    )

    assert [p.key for p in aligned.motivations] == [k for k, _ in C.MOTIVATION_POINTS]
    assert [p.name for p in aligned.motivations] == [n for _, n in C.MOTIVATION_POINTS]
    assert [p.key for p in aligned.resistances] == [k for k, _ in C.RESISTANCE_POINTS]
    assert [p.name for p in aligned.resistances] == [n for _, n in C.RESISTANCE_POINTS]
    assert [c.key for c in aligned.closing_checks] == [k for k, _ in C.CLOSING_CHECKS]
    assert [c.name for c in aligned.closing_checks] == [n for _, n in C.CLOSING_CHECKS]

    for point in aligned.motivations + aligned.resistances:
        assert point.verdict == C.DEFAULT_VERDICT
        assert point.strength == C.DEFAULT_STRENGTH
        assert point.evidence == ""
        assert point.basis_status == C.BASIS_VERIFIED_TEXT


def test_align_drops_unknown_sources_and_flags_pending_basis() -> None:
    """未知来源 fact 被丢弃；引用不存在事实 → 待核实；来源字段由服务端覆盖。"""
    index = build_source_index(resume_text="简历正文", materials=_materials(), jd_text="岗位要求")

    facts = [
        FirstCallFactOut(
            id="F1",
            source_id="S1",
            source_type="模型伪造类型",
            source_ref="模型伪造出处",
            content="事实一",
            value="作用一",
            credibility="低",
        ),
        # 未知来源（不在来源表）→ 必须丢弃
        FirstCallFactOut(id="F2", source_id="S9", content="幻觉事实"),
        # 重复 id → 只保留第一条（避免 basis 指向歧义）
        FirstCallFactOut(id="F1", source_id="S1", content="重复事实"),
    ]

    motivations = _valid_motivations()
    # M1：一条合法 + 一条不存在 → 清洗后只剩 F1
    motivations[0] = _point("M1", basis=["F1", "F2"])
    # M2：只引用被丢弃的 F2 → 待核实 + 空依据
    motivations[1] = _point("M2", basis=["F2"])
    # M3：原本就空依据 → 待核实
    motivations[2] = _point("M3", basis=[])

    resistances = _valid_resistances()
    resistances[0] = _point("R1", basis=["F1", "F9"])

    entry_points = [
        FirstCallEntryPointOut(priority=2, type="简历问题", basis_fact_ids=["F1", "F2"], script="脚本2"),
        FirstCallEntryPointOut(priority=1, type="市场动态", basis_fact_ids=["F2"], script="脚本1"),
        FirstCallEntryPointOut(priority=3, type="个人成果", basis_fact_ids=["F1"], script="脚本3"),
        FirstCallEntryPointOut(priority=3, type="公司变化", basis_fact_ids=["F1"], script="脚本4"),
    ]

    aligned = align_brief(
        _brief(facts=facts, motivations=motivations, resistances=resistances, entry_points=entry_points),
        index,
    )

    # 只剩 F1 一条事实，且来源字段被服务端按来源表覆盖
    assert [f.id for f in aligned.facts] == ["F1"]
    fact = aligned.facts[0]
    assert fact.source_type == "简历"
    assert fact.source_ref == "S1 简历"
    assert fact.credibility == "高"
    assert fact.content == "事实一"

    m1, m2, m3 = aligned.motivations[0], aligned.motivations[1], aligned.motivations[2]
    assert m1.basis_fact_ids == ["F1"] and m1.basis_status == C.BASIS_VERIFIED_TEXT
    assert m2.basis_fact_ids == [] and m2.basis_status == C.BASIS_PENDING_TEXT
    assert m3.basis_fact_ids == [] and m3.basis_status == C.BASIS_PENDING_TEXT

    r1 = aligned.resistances[0]
    assert r1.basis_fact_ids == ["F1"] and r1.basis_status == C.BASIS_VERIFIED_TEXT

    # 切入点：按 priority 升序、最多 3 条、basis 清洗 + 空依据标待核实
    assert [ep.script for ep in aligned.entry_points] == ["脚本1", "脚本2", "脚本3"]
    ep_by_script = {ep.script: ep for ep in aligned.entry_points}
    assert ep_by_script["脚本1"].basis_fact_ids == []
    assert ep_by_script["脚本1"].basis_status == C.BASIS_PENDING_TEXT
    assert ep_by_script["脚本2"].basis_fact_ids == ["F1"]
    assert ep_by_script["脚本2"].basis_status == C.BASIS_VERIFIED_TEXT


def test_align_normalizes_unknown_enums_to_defaults() -> None:
    """职业问题类型 / 通话目标不在枚举内时归一为兜底项（不 502）。"""
    index = build_source_index(resume_text="简历正文", materials=_materials(), jd_text="岗位要求")
    aligned = align_brief(_brief(career_problem_type="模型自创类型", call_goal="模型自创目标"), index)
    assert aligned.career_problem_type == "其他"
    assert aligned.call_goal == "边聊边判断"
