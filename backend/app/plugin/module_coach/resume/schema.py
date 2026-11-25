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


class ResumeExperience(BaseModel):
    """一段工作经历（简历结构化抽取的领域模型）。"""

    company: str | None = Field(default=None, description="公司名")
    title: str | None = Field(default=None, description="职位")
    period: str | None = Field(default=None, description="时间段")
    bullets: list[str] = Field(default_factory=list, description="工作内容要点")


class ResumeStructure(BaseModel):
    """简历结构化结果（领域模型）。

    住在 ``resume/schema.py`` 而不是 ``llm/schema.py``（裁决 F）：
    它是**简历领域模型**，不是 LLM 传输层模型 ——
    领域模型放在 ``llm/`` 下会造成「LLM 层依赖业务层」的反向依赖。
    """

    name: str | None = Field(default=None, description="姓名")
    summary: str | None = Field(default=None, description="个人概述")
    experiences: list[ResumeExperience] = Field(default_factory=list, description="工作经历")
    education: list[str] = Field(default_factory=list, description="教育经历")
    skills: list[str] = Field(default_factory=list, description="技能")
    projects: list[str] = Field(default_factory=list, description="项目")
