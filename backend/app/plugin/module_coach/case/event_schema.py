"""案件事件的输入 / 输出模型。"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.plugin.module_coach.common.core_adapter import DateTimeStr


class CaseEventCreateSchema(BaseModel):
    """事件写入模型（只追加 —— 没有对应的 Update 模型）。"""

    case_id: int = Field(..., ge=1, description="所属案件ID")
    event_type: str = Field(..., min_length=1, max_length=64, description="事件类型")
    payload: dict[str, Any] | None = Field(default=None, description="事件载荷(JSON)")
    actor_id: int | None = Field(default=None, description="触发人ID")


class CaseEventOutSchema(BaseModel):
    """事件响应模型。

    **不继承底座 ``BaseSchema``**：那套输出模型带 ``uuid`` / ``created_time`` /
    ``updated_time`` / ``is_deleted`` / ``deleted_time``，而事件表（只追加）根本没有
    这些列 —— 继承只会让响应里出现一排恒为 null 的假字段。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int | None = Field(default=None, description="主键ID")
    case_id: int = Field(default=0, description="所属案件ID")
    event_type: str = Field(default="", description="事件类型")
    payload: dict[str, Any] | None = Field(default=None, description="事件载荷(JSON)")
    actor_id: int | None = Field(default=None, description="触发人ID")
    occurred_at: DateTimeStr | None = Field(default=None, description="发生时间")
    created_id: int | None = Field(default=None, description="创建人ID")
