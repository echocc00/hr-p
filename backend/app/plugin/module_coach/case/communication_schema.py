"""沟通记录的输入 / 输出模型。

**来源常量**（唯一事实来源；调用方一律用常量，不写裸数字）：

======== ==============================================
值        含义
======== ==============================================
0        人工录入（猎头自己写的）
1        AI 产出
======== ==============================================

沟通内容是**用户自由文本**（G10）：只入库、只经接口读出，不落任何仓库文件。
"""

from pydantic import BaseModel, ConfigDict, Field

from app.plugin.module_coach.common.core_adapter import DateTimeStr

# ── 沟通记录来源 ──────────────────────────────────────────
COMMUNICATION_KIND_MANUAL = 0
COMMUNICATION_KIND_AI = 1


class CommunicationCreateSchema(BaseModel):
    """录入沟通记录模型。

    ``round_id`` 可空：沟通可以先记着、之后归轮次。
    """

    case_id: int = Field(..., ge=1, description="所属案件ID")
    round_id: int | None = Field(default=None, ge=1, description="所属轮次ID(可空)")
    kind: int = Field(default=COMMUNICATION_KIND_MANUAL, ge=0, le=1, description="来源(0人工录入 1AI产出)")
    goal: str | None = Field(default=None, description="沟通目标")
    discussed: str | None = Field(default=None, description="沟通内容原文")
    concerns: str | None = Field(default=None, description="候选人顾虑")
    outcome: str | None = Field(default=None, description="沟通结论")
    next_action: str | None = Field(default=None, description="下一步动作")


class CommunicationOutSchema(BaseModel):
    """沟通记录响应模型。

    **不含** ``updated_time`` / ``is_deleted`` 等对猎头无意义的字段；
    写者以 ``created_id`` 呈现（底座审计列，与 ``created_by`` 关系不同名）。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int | None = Field(default=None, description="主键ID")
    case_id: int = Field(default=0, description="所属案件ID")
    round_id: int | None = Field(default=None, description="所属轮次ID(可空)")
    kind: int = Field(default=0, description="来源(0人工录入 1AI产出)")
    goal: str | None = Field(default=None, description="沟通目标")
    discussed: str | None = Field(default=None, description="沟通内容原文")
    concerns: str | None = Field(default=None, description="候选人顾虑")
    outcome: str | None = Field(default=None, description="沟通结论")
    next_action: str | None = Field(default=None, description="下一步动作")
    created_id: int | None = Field(default=None, description="写者ID")
    created_time: DateTimeStr | None = Field(default=None, description="创建时间")
