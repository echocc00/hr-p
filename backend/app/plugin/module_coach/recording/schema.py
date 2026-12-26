"""聊天记录材料的输入 / 输出模型。

**处理状态取值**（与 ``coach_recording.status`` 注释一致）：

======== =============== =========================================
值        含义            说明
======== =============== =========================================
0        待处理          刚入库，还没转写
1        已转写          转写成功，但还没抽出草稿
2        已抽取          草稿已就绪，可由顾问确认
3        失败            转写或抽取失败，原因在 ``error``
======== =============== =========================================

**材料类型取值**：

======== ===============
值        含义
======== ===============
0        文字（顾问直接贴的聊天记录）
1        语音（通话录音，转写后才变成文字）
======== ===============
"""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.plugin.module_coach.common.core_adapter import BaseSchema, UserBySchema

# 处理状态取值
STATUS_PENDING = 0  # 待处理
STATUS_TRANSCRIBED = 1  # 已转写
STATUS_EXTRACTED = 2  # 已抽取
STATUS_FAILED = 3  # 失败

# 材料类型取值
KIND_TEXT = 0  # 文字
KIND_AUDIO = 1  # 语音


class CommunicationDraft(BaseModel):
    """从聊天材料里抽出的**沟通记录草稿**（顾问确认前只当草稿看）。

    字段与 ``coach_communication`` 的沟通字段一一对应 ——
    确认时按同名字段落库，顾问不用做字段映射。
    """

    goal: str | None = Field(default=None, description="沟通目标")
    discussed: str | None = Field(default=None, description="沟通内容原文")
    concerns: str | None = Field(default=None, description="候选人顾虑")
    outcome: str | None = Field(default=None, description="沟通结论")
    next_action: str | None = Field(default=None, description="下一步动作")


class RecordingCreateSchema(BaseModel):
    """新增模型"""

    case_id: int = Field(..., ge=1, description="所属案件ID")
    round_id: int | None = Field(default=None, ge=1, description="所属轮次ID(可空)")
    kind: int = Field(default=KIND_TEXT, ge=0, le=1, description="材料类型(0文字 1语音)")
    file_name: str = Field(..., max_length=255, description="原始文件名")
    storage_path: str = Field(..., max_length=512, description="存储适配器中的相对路径")
    file_size: int = Field(default=0, ge=0, description="文件字节数")
    mime_type: str | None = Field(default=None, max_length=128, description="MIME 类型")
    duration_seconds: int | None = Field(default=None, ge=0, description="语音时长(秒)")
    transcript: str | None = Field(default=None, description="转写全文")
    speakers_json: str | None = Field(default=None, description="分说话人结果(JSON)")
    extracted_json: str | None = Field(default=None, description="抽取出的沟通草稿(JSON)")
    status: int = Field(default=STATUS_PENDING, ge=0, le=3, description="处理状态(0待处理 1已转写 2已抽取 3失败)")
    error: str | None = Field(default=None, max_length=512, description="失败原因")


class RecordingUpdateSchema(BaseModel):
    """更新模型"""

    round_id: int | None = Field(default=None, ge=1, description="所属轮次ID(可空)")
    duration_seconds: int | None = Field(default=None, ge=0, description="语音时长(秒)")
    transcript: str | None = Field(default=None, description="转写全文")
    speakers_json: str | None = Field(default=None, description="分说话人结果(JSON)")
    extracted_json: str | None = Field(default=None, description="抽取出的沟通草稿(JSON)")
    status: int | None = Field(default=None, ge=0, le=3, description="处理状态(0待处理 1已转写 2已抽取 3失败)")
    error: str | None = Field(default=None, max_length=512, description="失败原因")
    confirmed_communication_id: int | None = Field(default=None, ge=1, description="确认后落下的沟通记录ID")


class RecordingConfirmSchema(BaseModel):
    """确认草稿的入参。

    **必须同时给录音与案件**：录音 ID 决定「确认哪份草稿」，
    案件 ID 决定「落到哪个案件」—— 后端会校验两者确实相关（防串味）。
    """

    case_id: int = Field(..., ge=1, description="档案(案件)ID")
    round_id: int | None = Field(default=None, ge=1, description="归属轮次ID(可空)")


class RecordingOutSchema(RecordingCreateSchema, BaseSchema, UserBySchema):
    """响应模型"""

    model_config = ConfigDict(from_attributes=True)

    confirmed_communication_id: int | None = Field(default=None, description="确认后落下的沟通记录ID")
    draft: CommunicationDraft | None = Field(default=None, description="抽取出的沟通草稿(已解析成对象)")
    speakers: list[dict[str, Any]] = Field(default_factory=list, description="分说话人结果(已解析成对象)")

    @model_validator(mode="after")
    def _fill_parsed(self) -> "RecordingOutSchema":
        """把 ``extracted_json`` / ``speakers_json`` 解析成对象。

        **为什么响应里给对象而不是只给 JSON 串**：前端要逐行展示「AI 从这段聊天里
        读到了什么」并让顾问确认，解析成对象后前端只做展示与映射，
        不用自己 parse 一串 JSON（解析失败也不该让页面整个崩掉）。

        参数:
        - 无（校验器入参为模型自身）。

        返回:
        - RecordingOutSchema: 自身。
        """
        if self.draft is None and self.extracted_json:
            try:
                self.draft = CommunicationDraft.model_validate_json(self.extracted_json)
            except ValidationError:
                # 存档里的 JSON 坏了 → 降级成「没有草稿」（status 仍是事实来源）
                self.draft = None
        if not self.speakers and self.speakers_json:
            try:
                parsed = json.loads(self.speakers_json)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, list):
                self.speakers = parsed
        return self
