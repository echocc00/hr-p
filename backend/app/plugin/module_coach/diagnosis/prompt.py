"""诊断提示词构造。

关键约束：AI 的每条判断必须挂到 rubric 的 source_ref 上 ——
这是「AI 贴着方法论跑」的落地方式，也是猎头能审核的前提。

提示词里同时给出：维度 key、名称、权重、**方法论出处**与各档位标准 ——
模型只需要在**给定维度**里做「多严重」的判断，判断依据由方法论提供。

**必须显式声明 ``severity`` 的方向（裁决 R）**：rubric 的档位写作 ``level N``
（N 越大越**符合标准**），而漏洞的 ``severity`` 是**越大越严重** —— 两者方向相反。
而 ``LLMClient.chat_json`` 只发 ``response_format={"type":"json_object"}``，
**pydantic 的字段描述到不了模型** → 方向只能靠提示词字符串声明，
否则模型会把 level 的档位直觉套到 severity 上 → 严重度系统性反转 → 得分反向。

**``criteria_text`` 是可选的末位参数**：给了就用它替换「评判维度」块
（两段式只装载被挑中维度的分片）；不给走既有全量渲染 → **单段路径逐字不变**。

**两个场景共用同一套渲染函数**（``render_dimensions`` / ``render_communications``）：
聊天诊断（call 场景）与沟通提纲（``callprep/prompt.py``）都要渲染
「维度块」和「沟通块」—— 两处各写一份必然漂移（同一份沟通在提纲里一种写法、
在诊断里另一种写法，猎头会拿到对不上的两处描述）。
"""

from __future__ import annotations

from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.resume.schema import ResumeStructure
from app.plugin.module_coach.rubric.schema import RubricDimension, RubricSnapshot

# 聊天诊断提示词里「沟通记录」材料块的标题（用例据此断言提示词带上了原话）
CHAT_MATERIAL_HEADER = "沟通记录（聊天记录）："


def render_dimensions(dimensions: list[RubricDimension]) -> str:
    """渲染方法论维度块（维度 key / 名称 / 权重 / 出处 / 各档标准）。

    **唯一实现**：简历诊断、聊天诊断、沟通提纲三处都用它 ——
    维度块是「模型只许用哪些维度」的**唯一契约载体**，
    三处各写一份必然漂移（提纲里出现的维度 key 不在诊断的维度块里 → 猎头拿到对不上的两处依据）。

    参数:
    - dimensions (list[RubricDimension]): 方法论维度。

    返回:
    - str: 维度块文本。
    """
    lines: list[str] = []
    for dim in dimensions:
        criteria = "\n".join(f"      - level {c.level}: {c.desc}" for c in dim.criteria)
        lines.append(
            f"  - key: {dim.key}\n    名称: {dim.name}\n    权重: {dim.weight}\n"
            f"    方法论出处: {dim.source_ref}\n    评判标准:\n{criteria}"
        )
    return "\n".join(lines)


def render_communications(communications: list[CoachCommunicationModel], empty_text: str) -> str:
    """渲染沟通记录块（目标 / 聊到 / 顾虑 / 结论 / 下一步）。

    **唯一实现**：聊天诊断与沟通提纲共用 —— 同一轮沟通在两处必须是**逐字同一份描述**。

    参数:
    - communications (list[CoachCommunicationModel]): 沟通记录。
    - empty_text (str): 一条都没有时写的固定文案（各提示词自己的说法：
        提纲说「暂无上轮沟通」，聊天诊断根本不会走到这里 —— 没有沟通记录时直接 4xx）。

    返回:
    - str: 沟通块文本。
    """
    if not communications:
        return empty_text
    lines: list[str] = []
    for item in communications:
        parts: list[str] = []
        if item.goal:
            parts.append(f"目标: {item.goal}")
        if item.discussed:
            parts.append(f"聊到: {item.discussed}")
        if item.concerns:
            parts.append(f"顾虑: {item.concerns}")
        if item.outcome:
            parts.append(f"结论: {item.outcome}")
        if item.next_action:
            parts.append(f"下一步: {item.next_action}")
        lines.append("  - " + ("；".join(parts) if parts else "（无内容）"))
    return "\n".join(lines)


def build_diagnosis_prompt(
    rubric: RubricSnapshot,
    resume: ResumeStructure,
    raw_text: str,
    criteria_text: str | None = None,
) -> str:
    """构造诊断提示词。

    参数:
    - rubric (RubricSnapshot): 当前生效的方法论快照。
    - resume (ResumeStructure): 结构化简历。
    - raw_text (str): 简历原文。
    - criteria_text (str | None): **可选**的评判标准文本 ——
      给了就用它替换「评判维度」块（两段式：只装载被挑中维度的分片）；
      不给走既有全量渲染（单段路径**逐字不变**）。

    返回:
    - str: 完整提示词。
    """
    if criteria_text is None:
        dims = render_dimensions(rubric.dimensions)
    else:
        # 两段式：注入的是**按需装载**的分片文本（与装载预算计数的文本同源）
        dims = criteria_text

    return (
        "你是资深求职辅导顾问，必须严格按照下面给定的评判维度（方法论）诊断简历。\n"
        "规则：\n"
        "1. 只能使用给定维度，不得自创维度；\n"
        "2. 每条结论必须给出简历中的证据原文（evidence）；\n"
        "3. 每条结论的 source_ref 必须原样取自该维度的『方法论出处』；\n"
        "4. severity 表示问题的严重程度，数值越大问题越严重（1 轻微 / 2 一般 / 3 严重）；\n"
        "   注意它与评判标准的 level 方向相反（level 越大表示越符合标准）；\n"
        "5. 只输出 JSON，不要解释。\n\n"
        f"评判维度（方法论版本 v{rubric.version}）：\n{dims}\n\n"
        f"结构化简历：\n{resume.model_dump_json(indent=2)}\n\n"
        f"简历原文：\n{raw_text}\n\n"
        '输出 JSON 结构：{"findings": [{"dimension_key": str, "severity": int, '
        '"evidence": str, "suggestion": str, "before_text": str, "after_text": str, '
        '"source_ref": str}]}'
    )


def build_call_diagnosis_prompt(
    rubric: RubricSnapshot,
    communications: list[CoachCommunicationModel],
    criteria_text: str | None = None,
) -> str:
    """构造**聊天记录诊断**提示词（call 场景）。

    **与简历诊断的差别只有一个**：被诊断的对象是**聊天记录**而不是简历。
    规则、输出结构、severity 方向声明全部一致 —— 两套提示词若各写一份，
    迟早会出现「同一份方法论在两个场景被解释成两个意思」。

    参数:
    - rubric (RubricSnapshot): 当前生效的 **call 场景**方法论快照。
    - communications (list[CoachCommunicationModel]): 被诊断的沟通记录（一轮）。
    - criteria_text (str | None): **可选**的评判标准文本（两段式分片）；
      不给走全量渲染。

    返回:
    - str: 完整提示词。
    """
    if criteria_text is None:
        dims = render_dimensions(rubric.dimensions)
    else:
        dims = criteria_text

    return (
        "你是资深求职辅导顾问，必须严格按照下面给定的评判维度（方法论）诊断沟通记录（聊天记录）。\n"
        "规则：\n"
        "1. 只能使用给定维度，不得自创维度；\n"
        "2. 每条结论必须给出聊天记录中的原话证据（evidence）；\n"
        "3. 每条结论的 source_ref 必须原样取自该维度的『方法论出处』；\n"
        "4. severity 表示问题的严重程度，数值越大问题越严重（1 轻微 / 2 一般 / 3 严重）；\n"
        "   注意它与评判标准的 level 方向相反（level 越大表示越符合标准）；\n"
        "5. 只输出 JSON，不要解释。\n\n"
        f"评判维度（方法论版本 v{rubric.version}）：\n{dims}\n\n"
        f"{CHAT_MATERIAL_HEADER}\n{render_communications(communications, '（无沟通记录）')}\n\n"
        '输出 JSON 结构：{"findings": [{"dimension_key": str, "severity": int, '
        '"evidence": str, "suggestion": str, "before_text": str, "after_text": str, '
        '"source_ref": str}]}'
    )
