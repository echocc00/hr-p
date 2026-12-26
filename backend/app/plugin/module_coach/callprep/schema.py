"""沟通提纲的结构定义。

分两类（与 ``diagnosis/schema.py`` 同款分法）：

- **LLM 产出结构**（``CallPrepMustAskItem`` / ``CallPrepOut``）：模型必须按它返回；
- **接口出入参**（请求 / 响应）：与 LLM 产出结构分开，避免把「模型契约」和
  「接口契约」耦在一起 —— 改接口字段不该改到模型的输出协议。

**必问项必须逐条带「依据」**：一条没有依据的必问项，猎头无法判断该不该问，
AI 就退化成「凭感觉列问题」。故 ``basis`` 是**必填**（模型契约，不是提示词里的软要求）。

**必问项必须挂到方法论维度**：``dimension_key`` 只许取给定维度（服务层校验，
不在方法论里 → 502）。这是「AI 的判断必须贴着猎头本人的方法论跑」在提纲上的落点。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.plugin.module_coach.common.core_adapter import BaseSchema


class CallPrepMustAskItem(BaseModel):
    """一条必问项：问题 + 依据 + 方法论维度。"""

    question: str = Field(..., min_length=1, description="必问的问题")
    basis: str = Field(..., min_length=1, description="依据：为什么必须问（挂到漏洞证据/上轮顾虑/方法论出处）")
    dimension_key: str = Field(..., min_length=1, description="对应的方法论维度key（必须来自给定维度）")


class CallPrepOut(BaseModel):
    """模型产出的沟通提纲（五段）。"""

    goals: list[str] = Field(default_factory=list, description="本次目标")
    must_ask: list[CallPrepMustAskItem] = Field(default_factory=list, description="必问清单")
    talking_points: list[str] = Field(default_factory=list, description="建议话术")
    risks: list[str] = Field(default_factory=list, description="风险预警")
    closings: list[str] = Field(default_factory=list, description="收尾确认项")


class CallPrepGenerateSchema(BaseModel):
    """生成沟通提纲的请求模型。"""

    case_id: int = Field(..., ge=1, description="案件ID")
    round_id: int | None = Field(default=None, ge=1, description="所属轮次ID（可空：为空则自动开一轮）")


class CallPrepCreateSchema(BaseModel):
    """沟通提纲入库模型。"""

    case_id: int = Field(..., ge=1, description="所属案件ID(可见性维度)")
    round_id: int = Field(..., ge=1, description="所属轮次ID")
    rubric_version: int = Field(..., ge=1, description="装配本次提纲所用方法论版本号")
    goals: str = Field(default="", description="本次目标")
    must_ask: str = Field(default="", description="必问清单")
    talking_points: str = Field(default="", description="建议话术")
    risks: str = Field(default="", description="风险预警")
    closings: str = Field(default="", description="收尾确认项")


class CallPrepOutSchema(BaseSchema):
    """沟通提纲响应模型（五段按行读出，猎头直接照着用）。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int = Field(description="所属案件ID")
    round_id: int = Field(description="所属轮次ID")
    rubric_version: int = Field(description="装配本次提纲所用方法论版本号")
    goals: str = Field(default="", description="本次目标")
    must_ask: str = Field(default="", description="必问清单")
    talking_points: str = Field(default="", description="建议话术")
    risks: str = Field(default="", description="风险预警")
    closings: str = Field(default="", description="收尾确认项")
