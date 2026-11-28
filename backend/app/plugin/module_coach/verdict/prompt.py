"""面试结果判定的提示词构造。

**判定必须贴着方法论跑**：判「过没过面试」不是凭感觉，
而是拿 **call 场景**的方法论维度去对这一轮的沟通记录 —— 与聊天诊断同一套标准。

三条硬约束（与聊天诊断提示词同源）：

1. **只能用给定维度**：不得自创维度（服务层还会再校验一次）；
2. **判定取值只能是三个**：``success`` / ``unsuccess`` / ``uncertain`` ——
   「不确定」是一个**合法结论**：证据不足时硬判「成功」比说「待定」坏得多；
3. **证据必须引原话**：``evidence`` 引用沟通记录里的原话，
   否则猎头无法核对这条判定是怎么来的。

**材料缺失不编造**：这一轮没有任何沟通记录时，服务层**直接 4xx**，
根本不会走到这里来组装提示词（沉默会让模型以为「不用考虑这一轮」）。
"""

from __future__ import annotations

from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.diagnosis.model import CoachDiagnosisFindingModel
from app.plugin.module_coach.diagnosis.prompt import render_communications, render_dimensions
from app.plugin.module_coach.rubric.schema import RubricSnapshot

# 判定提示词里「沟通记录」材料块的标题（用例据此断言提示词带上了原话）
CHAT_MATERIAL_HEADER = "沟通记录（聊天记录）："

# 判定提示词里「未处理漏洞」材料块的标题
FINDINGS_MATERIAL_HEADER = "本轮已诊断出、尚未处理的漏洞："

# 没有未处理漏洞时的固定文案（**不许编造**）
NO_FINDINGS_TEXT = "暂无未处理漏洞"


def _render_findings(findings: list[CoachDiagnosisFindingModel]) -> str:
    """渲染未处理漏洞块（维度 / 严重度 / 证据 / 建议）。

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
            f"    建议: {finding.suggestion}"
        )
    return "\n".join(lines)


def build_verdict_prompt(
    rubric: RubricSnapshot,
    communications: list[CoachCommunicationModel],
    findings: list[CoachDiagnosisFindingModel],
) -> str:
    """构造面试结果判定提示词。

    参数:
    - rubric (RubricSnapshot): 当前生效的 **call 场景**方法论快照。
    - communications (list[CoachCommunicationModel]): 被判定那一轮的沟通记录。
    - findings (list[CoachDiagnosisFindingModel]): 该轮已诊断出、尚未处理的漏洞。

    返回:
    - str: 完整提示词。
    """
    return (
        "你是资深求职辅导顾问，要判断候选人这一轮沟通之后**面试是否成功**。\n"
        "规则：\n"
        "1. 只能使用给定维度，不得自创维度；\n"
        "2. verdict 只能取三个值之一："
        "success（面试成功）/ unsuccess（面试未成功）/ uncertain（证据不足，待定）；\n"
        "   证据不足时必须给 uncertain —— 硬判「成功」比说「待定」坏得多；\n"
        "3. reason 必须说明依据（挂到给定维度或已诊断出的漏洞上），不许写「综合判断」这种空话；\n"
        "4. evidence 必须引用沟通记录里的原话；\n"
        "5. 只输出 JSON，不要解释。\n\n"
        f"评判维度（方法论版本 v{rubric.version}）：\n{render_dimensions(rubric.dimensions)}\n\n"
        f"{CHAT_MATERIAL_HEADER}\n{render_communications(communications, '（无沟通记录）')}\n\n"
        f"{FINDINGS_MATERIAL_HEADER}\n{_render_findings(findings)}\n\n"
        '输出 JSON 结构：{"verdict": str, "reason": str, "evidence": str}'
    )
