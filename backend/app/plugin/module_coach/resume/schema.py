from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseQueryParam, BaseSchema, UserByQueryParam, UserBySchema

# 解析状态取值（与 coach_resume.status 注释一致）
STATUS_PENDING = 0  # 待解析
STATUS_PARSED = 1  # 已解析
STATUS_FAILED = 2  # 解析失败


class ResumeCreateSchema(BaseModel):
    """新增模型"""

    case_id: int = Field(..., ge=1, description="所属案件ID")
    file_name: str = Field(..., max_length=255, description="原始文件名")
    storage_path: str = Field(..., max_length=512, description="存储适配器中的相对路径")
    file_size: int = Field(default=0, ge=0, description="文件字节数")
    mime_type: str | None = Field(default=None, max_length=128, description="MIME 类型")
    raw_text: str | None = Field(default=None, description="解析出的纯文本")
    status: int = Field(default=STATUS_PENDING, ge=0, le=2, description="解析状态(0待解析 1已解析 2解析失败)")
    parse_error: str | None = Field(default=None, description="解析失败原因")


class ResumeUpdateSchema(BaseModel):
    """更新模型"""

    file_name: str | None = Field(default=None, max_length=255, description="原始文件名")
    storage_path: str | None = Field(default=None, max_length=512, description="存储适配器中的相对路径")
    file_size: int | None = Field(default=None, ge=0, description="文件字节数")
    mime_type: str | None = Field(default=None, max_length=128, description="MIME 类型")
    raw_text: str | None = Field(default=None, description="解析出的纯文本")
    status: int | None = Field(default=None, ge=0, le=2, description="解析状态(0待解析 1已解析 2解析失败)")
    parse_error: str | None = Field(default=None, description="解析失败原因")


class ResumeOutSchema(ResumeCreateSchema, BaseSchema, UserBySchema):
    """响应模型"""

    model_config = ConfigDict(from_attributes=True)


class ResumeQueryParam(BaseQueryParam, UserByQueryParam):
    """简历查询参数"""

    case_id: int | None = Field(None, description="所属案件", json_schema_extra={"q": "eq"})
    file_name: str | None = Field(None, description="原始文件名", json_schema_extra={"q": "like"})
    status: int | None = Field(None, description="解析状态", json_schema_extra={"q": "eq"})
