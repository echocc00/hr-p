"""沟通提纲的提示词构造。

关键约束（三条都必须在提示词里**显式声明**，否则模型会自己发挥）：

1. **只用给定维度**：必问项的 ``dimension_key`` 只能取给定方法论的维度 key，
   不得自创维度（服务层还会再校验一次，自创维度 → 502）；
2. **每条必问项要带依据**：``basis`` 必填 —— 一条没有依据的必问项，
   猎头无法判断该不该问，AI 就退化成「凭感觉列问题」；
3. **只输出 JSON**：模型产出走 ``LLMClient.chat_json`` 的 ``response_format=json_object``。

**没有的输入必须显式写「暂无…」**（不许编造）：没有上轮沟通 → 「暂无上轮沟通」；
没有未处理漏洞 → 「暂无未处理漏洞」；没有岗位 JD → 「暂无岗位JD」。
理由与诊断提示词同源：材料缺失时**沉默**会让模型以为「本次不需要考虑这块」，
而模型总会找话说 → 编造出来的顾虑与依据会直接污染猎头的判断。
"""

from __future__ import annotations

from ..case.communication_model import CoachCommunicationModel
from ..diagnosis.model import CoachDiagnosisFindingModel
from ..rubric.schema import RubricDimension

# 材料缺失时的**固定文案**（服务层与提示词共用同一套说法，便于用例断言）
NO_JD_TEXT = "暂无岗位JD"
NO_FINDINGS_TEXT = "暂无未处理漏洞"
NO_COMMUNICATIONS_TEXT = "暂无上轮沟通"


def _render_dimensions(dimensions: list[RubricDimension]) -> str:
    """渲染方法论维度块（维度 key / 名称 / 权重 / 出处 / 各档标准）。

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


def _render_findings(findings: list[CoachDiagnosisFindingModel]) -> str:
    """渲染未处理漏洞块（维度 / 严重度 / 证据 / 建议 / 出处）。

    参数:
    - findings (list[CoachDiagnosisFindingModel]): 未处理（未审）的诊断漏洞。

    返回:
    - str: 漏洞块文本；一条都没有时返回「暂无未处理漏洞」。
    """
    if not findings:
        return NO_FINDINGS_TEXT
    lines: list[str] = []
    for finding in findings:
        lines.append(
            f"  - 维度: {finding.dimension_key}\n"
            f"    严重度: {finding.severity}\n"
            f"    证据: {finding.evidence}\n"
            f"    建议: {finding.suggestion}\n"
            f"    方法论出处: {finding.source_ref}"
        )
    return "\n".join(lines)


def _render_communications(communications: list[CoachCommunicationModel]) -> str:
    """渲染上一轮沟通块（目标 / 聊到 / 顾虑 / 结论 / 下一步）。

    参数:
    - communications (list[CoachCommunicationModel]): 上一轮的沟通记录。

    返回:
    - str: 沟通块文本；一条都没有时返回「暂无上轮沟通」。
    """
    if not communications:
        return NO_COMMUNICATIONS_TEXT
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


def build_call_prep_prompt(
    jd_text: str | None,
    rubric_dimensions: list[RubricDimension],
    findings: list[CoachDiagnosisFindingModel],
    previous_communications: list[CoachCommunicationModel],
) -> str:
    """构造沟通提纲提示词。

    参数:
    - jd_text (str | None): 岗位 JD 原文；为空时写「暂无岗位JD」。
    - rubric_dimensions (list[RubricDimension]): 可用的方法论维度（必问项只许用这些）。
    - findings (list[CoachDiagnosisFindingModel]): 未处理（未审）的诊断漏洞。
    - previous_communications (list[CoachCommunicationModel]): 上一轮的沟通记录。

    返回:
    - str: 完整提示词。
    """
    jd_block = jd_text.strip() if jd_text and jd_text.strip() else NO_JD_TEXT
    return (
        "你是资深求职辅导顾问，必须严格按下面给定的材料装配本次沟通提纲。\n"
        "规则：\n"
        "1. 只能使用给定维度，不得自创维度；每条必问项的 dimension_key 必须取自「评判维度」里的 key；\n"
        "2. 每条必问项都必须给出依据（basis）：说明为什么必须问，"
        "要挂到未处理漏洞的证据、上轮沟通的顾虑或方法论出处上，不许写「通用建议」这种空话；\n"
        "3. 材料里没有的内容不许编造：没有上轮沟通就按「暂无上轮沟通」处理，"
        "没有未处理漏洞就按「暂无未处理漏洞」处理，没有岗位 JD 就按「暂无岗位JD」处理；\n"
        "4. 五段都要给：本次目标(goals) / 必问清单(must_ask) / 建议话术(talking_points) / "
        "风险预警(risks) / 收尾确认项(closings)；\n"
        "5. 只输出 JSON，不要解释。\n\n"
        f"岗位 JD：\n{jd_block}\n\n"
        f"评判维度（方法论，维度 key 是唯一合法取值来源）：\n{_render_dimensions(rubric_dimensions)}\n\n"
        f"未处理的诊断漏洞（adopt_state=未审）：\n{_render_findings(findings)}\n\n"
        f"上一轮沟通记录：\n{_render_communications(previous_communications)}\n\n"
        '输出 JSON 结构：{"goals": [str], "must_ask": [{"question": str, "basis": str, "dimension_key": str}], '
        '"talking_points": [str], "risks": [str], "closings": [str]}'
    )
