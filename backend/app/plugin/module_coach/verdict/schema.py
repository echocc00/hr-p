"""面试结果判定的结构定义。

**判定的取值域是唯一事实来源**：模型与顾问都用同一套取值
（``success`` / ``unsuccess`` / ``uncertain``）——
模型回了取值域之外的值 → 502（上游产出不符合约定，客户端无法修正）。

**两类结构分开**：
- ``VerdictLLMOut``：模型**产出**结构（模型必须按它返回）；
- ``VerdictJudgeSchema`` / ``VerdictConfirmSchema`` / ``*OutSchema``：接口出入参。
  改接口字段不该改到模型的输出协议。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ── 判定取值（唯一事实来源；调用方一律用常量，不写裸字符串）────────
VERDICT_SUCCESS = "success"  # 面试成功
VERDICT_UNSUCCESS = "unsuccess"  # 面试未成功
VERDICT_UNCERTAIN = "uncertain"  # 证据不足，待定

VERDICTS: frozenset[str] = frozenset({VERDICT_SUCCESS, VERDICT_UNSUCCESS, VERDICT_UNCERTAIN})

# 判定取值的中文名（小结文案与前端摘要用）
VERDICT_LABELS: dict[str, str] = {
    VERDICT_SUCCESS: "面试成功",
    VERDICT_UNSUCCESS: "面试未成功",
    VERDICT_UNCERTAIN: "待定",
}


def verdict_label(verdict: str) -> str:
    """取判定取值的中文名（未知取值回落到原值）。

    参数:
    - verdict (str): 判定取值。

    返回:
    - str: 中文名。
    """
    return VERDICT_LABELS.get(verdict, verdict)


class VerdictJudgeSchema(BaseModel):
    """判定请求模型。

    ``round_id`` 可空：不给时取该案件**最新一轮**的沟通记录
    （与聊天诊断、沟通提纲同一口径）。
    """

    case_id: int = Field(..., ge=1, description="案件ID")
    round_id: int | None = Field(default=None, ge=1, description="被判定的沟通轮次ID(不给则取最新一轮)")


class VerdictLLMOut(BaseModel):
    """模型返回的判定（LLM 产出结构）。"""

    verdict: str = Field(description="判定取值(success面试成功/unsuccess面试未成功/uncertain待定)")
    reason: str = Field(default="", description="判定理由")
    evidence: str = Field(default="", description="判定依据（沟通记录里的原话）")


class VerdictConfirmSchema(BaseModel):
    """顾问确认请求模型。

    **``reason`` 必填且不许是空白**：确认理由是**治理记录**
    （为什么判成成功、依据是什么），不是装饰 ——
    与「审批驳回必须填理由」同一条纪律。
    """

    case_id: int = Field(..., ge=1, description="案件ID")
    round_id: int | None = Field(default=None, ge=1, description="被确认的沟通轮次ID(不给则取最新一轮)")
    verdict: str = Field(..., description="顾问确认的判定(success/unsuccess/uncertain)")
    reason: str = Field(..., min_length=1, max_length=2000, description="顾问填的确认理由（必填）")

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, value: str) -> str:
        """理由不许是纯空白（``min_length`` 拦不住 ``"  "``）。"""
        if not value.strip():
            raise ValueError("确认理由不能为空")
        return value.strip()


class VerdictOutSchema(BaseModel):
    """判定响应模型（AI 判定的**建议**，未落库）。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int = Field(description="案件ID")
    round_id: int | None = Field(default=None, description="被判定的沟通轮次ID")
    verdict: str = Field(description="判定取值(success/unsuccess/uncertain)")
    verdict_label: str = Field(default="", description="判定中文名")
    reason: str = Field(default="", description="判定理由")
    evidence: str = Field(default="", description="判定依据（沟通记录里的原话）")
    scene: str = Field(default="call", description="判定所用方法论场景")
    rubric_version: int = Field(default=0, description="判定所用方法论版本号")


class VerdictConfirmOutSchema(BaseModel):
    """确认结果响应模型（顾问确认后的落库事实）。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int = Field(description="案件ID")
    round_id: int | None = Field(default=None, description="被确认的沟通轮次ID")
    verdict: str = Field(description="顾问确认的判定")
    verdict_label: str = Field(default="", description="判定中文名")
    reason: str = Field(default="", description="顾问填的确认理由")
    stage: int = Field(default=0, description="案件当前阶段")
    round_status: int = Field(default=0, description="轮次当前状态")
    round_summary: str = Field(default="", description="写入轮次的小结")
