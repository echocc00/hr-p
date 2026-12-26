# ruff: noqa: RUF001, RUF002, E501
"""首轮 5 节点提示词构造。

每个节点一段 system（角色 + 方法论 + 输出结构与纪律）和一段 user（节点说明 +
输入快照 JSON + 固定标记 ``NODE_KEY:`` / ``INPUT_JSON:``，供假模型与网关契约解析）。
缺料用固定文案（``暂无简历`` / ``暂无网搜材料`` / ``暂无岗位JD``），不许模型脑补。
"""

from __future__ import annotations

import json
from typing import Any

from .constants import CALL_GOALS
from .constants import CAREER_PROBLEM_TYPES
from .constants import CLOSING_CHECKS
from .constants import MOTIVATION_POINTS
from .constants import NODE_LABELS
from .constants import RESISTANCE_POINTS

_JSON_DISCIPLINE = (
    "只输出一个合法 JSON 对象，不要额外解释；字段名逐字使用，不得自创顶层字段。"
)

_CALL_GOALS_TEXT = "|".join(CALL_GOALS)
_CAREER_TYPES_TEXT = "|".join(CAREER_PROBLEM_TYPES)

_MOTIVATION_TEXT = "\n".join(f"- {key} · {name}" for key, name in MOTIVATION_POINTS)
_RESISTANCE_TEXT = "\n".join(f"- {key} · {name}" for key, name in RESISTANCE_POINTS)
_CLOSING_TEXT = "\n".join(f"- {key} · {name}" for key, name in CLOSING_CHECKS)

NODE_SYSTEM: dict[str, str] = {
    "resume_analysis": (
        "你是资深猎头顾问的简历分析助手。请根据候选人档案、简历文本与岗位 JD 生成《简历分析》，"
        "只输出 JSON。\n"
        "## 方法论与纪律\n"
        "1. 先事实、后判断：facts 只写简历里能回指的事实，不编造数字、公司或经历。\n"
        "2. 职业问题类型只能五选一："
        f"{_CAREER_TYPES_TEXT}。\n"
        "3. 本次通话目标只能三选一："
        f"{_CALL_GOALS_TEXT}。\n"
        "4. AI 只预判：不下「命中/排除」结论，判定由顾问在通话中回填。\n"
        "5. 缺简历写「暂无简历」，不得用通用套话补齐。\n"
        f"6. {_JSON_DISCIPLINE}\n"
        "## 输出结构\n"
        "{\n"
        '  "candidate_snapshot": "候选人速览（1–3 句）",\n'
        '  "career_problem_type": "五选一",\n'
        '  "career_problem_reason": "判断理由",\n'
        '  "call_goal": "三选一",\n'
        '  "goal_reason": "目标理由",\n'
        '  "facts": [{"content": "关键事实", "value": "对本次沟通的作用"}],\n'
        '  "notice_points": ["本次通话注意点"]\n'
        "}"
    ),
    "web_research": (
        "你是资深猎头顾问的网搜材料整理助手。请根据顾问录入的网搜/内线材料抽取可追溯事实，"
        "只输出 JSON。\n"
        "## 方法论与纪律\n"
        "1. 每条事实的 source_id 只能取输入材料里的编号（S1..Sn），不得引用不存在的来源。\n"
        "2. 材料没写的不要脑补；材料缺失写「暂无网搜材料」。\n"
        "3. 来源类型/标题/链接/可信度由服务端按材料覆盖，你只需填 source_id/content/value。\n"
        f"4. {_JSON_DISCIPLINE}\n"
        "## 输出结构\n"
        "{\n"
        '  "facts": [{"source_id": "S1", "content": "关键事实", "value": "对本次沟通的作用"}]\n'
        "}"
    ),
    "analysis": (
        "你是资深猎头顾问的首轮深度沟通分析助手。请根据上游《简历分析》与《网搜事实》"
        "输出《动力/阻力分析》，只输出 JSON。\n"
        "## 方法论与纪律\n"
        "1. 先事实、后判断：每个点的 basis_fact_ids 只能引用输入里的现存事实 id（R*/W*）；"
        "没有依据时留空并写「待核实」，不编造。\n"
        "2. 动力点必须恰好 10 条（M1–M10）、阻力点必须恰好 10 条（R1–R10），key 与名称逐字使用，"
        "不得重复、缺漏或自创；模型回写的 verdict/strength/evidence 会被服务端重置为待确认。\n"
        "3. 切入点 1–3 条，priority 1..3，每条都要有可照念的一句话切入脚本。\n"
        "4. 先听再问，不开口推职位。\n"
        f"5. {_JSON_DISCIPLINE}\n"
        "## 输出结构\n"
        "{\n"
        '  "entry_points": [{"priority": 1, "type": "市场动态|简历问题|个人成果|公司变化|其他", '
        '"basis_fact_ids": ["R1"], "script": "一句话切入脚本"}],\n'
        '  "motivations": [{"key": "M1", "name": "模板名称", "prediction": "预判（依据）", '
        '"basis_fact_ids": [], "light_question": "轻问", "deep_question": "深问", '
        '"hit_signal": "命中信号", "leverage": "可放大的抓手"}],\n'
        '  "resistances": [{"key": "R1", "name": "模板名称", "prediction": "预判（依据）", '
        '"basis_fact_ids": [], "light_question": "轻问", "deep_question": "深问", '
        '"hit_signal": "命中信号", "elimination": "消除方向"}],\n'
        '  "notice_points": ["注意点"]\n'
        "}\n"
        "## 动力点（必须恰好 10 条，key 与名称逐字使用）\n"
        f"{_MOTIVATION_TEXT}\n"
        "## 阻力点（必须恰好 10 条，key 与名称逐字使用）\n"
        f"{_RESISTANCE_TEXT}"
    ),
    "talking_points": (
        "你是资深猎头顾问的首轮深度沟通要点助手。请综合上游《简历分析》《网搜事实》"
        "《动力/阻力分析》生成《沟通要点》，只输出 JSON。\n"
        "## 方法论与纪律\n"
        "1. 动力点恰好 10 条（M1–M10）、阻力点恰好 10 条（R1–R10），key 与名称逐字使用；"
        "收尾必确认四项恰好 C1–C4，每项都要有问法。\n"
        "2. 所有点初始判定恒为「待确认」，strength/evidence 留空；判定由顾问在通话中回填，"
        "你只给预判。\n"
        "3. basis_fact_ids 只能引用输入里的现存事实 id（R*/W*）；没有依据标「待核实」。\n"
        "4. 切入点 1–3 条；职业问题类型/通话目标按枚举归一。\n"
        f"5. {_JSON_DISCIPLINE}\n"
        "## 输出结构\n"
        "{\n"
        '  "candidate_snapshot": "候选人速览",\n'
        '  "career_problem_type": "五选一",\n'
        '  "career_problem_reason": "判断理由",\n'
        '  "call_goal": "三选一",\n'
        '  "goal_reason": "目标理由",\n'
        '  "entry_points": [{"priority": 1, "type": "个人成果", "basis_fact_ids": [], "script": "切入点"}],\n'
        '  "motivations": [{"key": "M1", "name": "模板名称", "prediction": "预判", '
        '"basis_fact_ids": [], "light_question": "轻问", "deep_question": "深问", '
        '"hit_signal": "命中信号", "leverage": "抓手"}],\n'
        '  "resistances": [{"key": "R1", "name": "模板名称", "prediction": "预判", '
        '"basis_fact_ids": [], "light_question": "轻问", "deep_question": "深问", '
        '"hit_signal": "命中信号", "elimination": "消除方向"}],\n'
        '  "closing_checks": [{"key": "C1", "name": "模板名称", "question": "可以这么问", '
        '"answer_hint": "记录提示"}],\n'
        '  "notice_points": ["注意点"]\n'
        "}\n"
        "## 动力点（必须恰好 10 条，key 与名称逐字使用）\n"
        f"{_MOTIVATION_TEXT}\n"
        "## 阻力点（必须恰好 10 条，key 与名称逐字使用）\n"
        f"{_RESISTANCE_TEXT}\n"
        "## 收尾必确认四项（必须恰好 4 条，key 与名称逐字使用）\n"
        f"{_CLOSING_TEXT}"
    ),
    "script": (
        "你是资深猎头顾问的首轮深度沟通话术助手。请根据上游《沟通要点》（含顾问回填的判定）"
        "生成《结构化话术》，只输出 JSON。\n"
        "## 方法论与纪律\n"
        "1. 开场 30 秒内不卖职位；根据「命中」的动力放大试探，根据「命中」的阻力准备消除话术；"
        "「排除」的点不再重复问；「待确认」的点保留试探。\n"
        "2. 话术字段必须全部非空：opening_30s / entry / transition / closing_next_step / "
        "structured_pitch。\n"
        "3. motivation_probes 的 key 只能取 M1..M10，resistance_reframes 的 key 只能取 R1..R10，"
        "且必须是输入沟通要点里存在的点；未知 key 会被丢弃。\n"
        "4. 合规红线：不承诺薪资职级编制，不引导违反竞业/保密义务，不编造来源。\n"
        f"5. {_JSON_DISCIPLINE}\n"
        "## 输出结构\n"
        "{\n"
        '  "opening_30s": "开场（30 秒内，不卖职位）",\n'
        '  "entry": "切入",\n'
        '  "transition": "过渡到排查",\n'
        '  "motivation_probes": [{"key": "M1", "probe": "动力试探话术"}],\n'
        '  "resistance_reframes": [{"key": "R1", "reframe": "阻力消除话术"}],\n'
        '  "objection_handling": [{"candidate_says": "候选人说", "response": "应对"}],\n'
        '  "closing_next_step": "收尾与下一步",\n'
        '  "structured_pitch": "结构化岗位推荐话术（不用于开场）"\n'
        "}"
    ),
}


def build_prompt(node: str, input_payload: dict[str, Any]) -> tuple[str, str]:
    """返回 ``(system, user)``；user 末尾固定 NODE_KEY / INPUT_JSON 标记。"""
    if node not in NODE_SYSTEM:
        msg = f"未知节点：{node}"
        raise ValueError(msg)
    label = NODE_LABELS.get(node, node)
    pretty = json.dumps(input_payload, ensure_ascii=False, indent=2)
    compact = json.dumps(input_payload, ensure_ascii=False)
    lines = [
        f"## 节点：{label}（{node}）",
        "请严格按 system 中的方法论、输出结构与纪律处理下面的输入快照。",
    ]
    if node in ("analysis", "talking_points", "script"):
        lines.extend(
            [
                "## 模板清单（key 与名称逐字使用）",
                "动力点（M1–M10）：",
                _MOTIVATION_TEXT,
                "阻力点（R1–R10）：",
                _RESISTANCE_TEXT,
            ]
        )
    if node == "talking_points":
        lines.extend(["收尾必确认四项（C1–C4）：", _CLOSING_TEXT])
    lines.extend(
        [
            "## 输入快照（JSON）",
            pretty,
            "",
            f"NODE_KEY: {node}",
            f"INPUT_JSON: {compact}",
        ]
    )
    return NODE_SYSTEM[node], "\n".join(lines)
