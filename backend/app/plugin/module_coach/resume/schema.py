from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.plugin.module_coach.common.core_adapter import BaseQueryParam, BaseSchema, UserByQueryParam, UserBySchema

# 解析状态取值（与 coach_resume.status 注释一致）
STATUS_PENDING = 0  # 待解析
STATUS_PARSED = 1  # 已解析
STATUS_FAILED = 2  # 解析失败

# 结构化抽取状态取值（与 coach_resume.structure_status 注释一致）
# **与上面那组是两件事**：status 说「文本解析出来没有」，structure_status 说
# 「AI 把结构化信息抽出来没有」—— 文本解析成功但 AI 抽取失败是常态（网关挂了、模型没返回合法 JSON）。
STRUCTURE_STATUS_NOT_EXTRACTED = 0  # 未抽取
STRUCTURE_STATUS_EXTRACTED = 1  # 已抽取
STRUCTURE_STATUS_FAILED = 2  # 抽取失败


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
    structure_json: str | None = Field(default=None, description="结构化抽取结果原文(JSON)")
    structure_status: int = Field(
        default=STRUCTURE_STATUS_NOT_EXTRACTED,
        ge=0,
        le=2,
        description="结构化抽取状态(0未抽取 1已抽取 2抽取失败)",
    )
    structure_error: str | None = Field(default=None, description="结构化抽取失败原因")


class ResumeUpdateSchema(BaseModel):
    """更新模型"""

    file_name: str | None = Field(default=None, max_length=255, description="原始文件名")
    storage_path: str | None = Field(default=None, max_length=512, description="存储适配器中的相对路径")
    file_size: int | None = Field(default=None, ge=0, description="文件字节数")
    mime_type: str | None = Field(default=None, max_length=128, description="MIME 类型")
    raw_text: str | None = Field(default=None, description="解析出的纯文本")
    status: int | None = Field(default=None, ge=0, le=2, description="解析状态(0待解析 1已解析 2解析失败)")
    parse_error: str | None = Field(default=None, description="解析失败原因")
    structure_json: str | None = Field(default=None, description="结构化抽取结果原文(JSON)")
    structure_status: int | None = Field(default=None, ge=0, le=2, description="结构化抽取状态(0未抽取 1已抽取 2抽取失败)")
    structure_error: str | None = Field(default=None, description="结构化抽取失败原因")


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

    **字段顺序即排序约定**：``experiences`` 按**时间倒序**（最近的一段在最前），
    抽取提示词里写明了这条约定 —— 「当前公司/当前职位」据此取 ``experiences[0]``，
    不是靠猜。
    """

    name: str | None = Field(default=None, description="姓名")
    phone: str | None = Field(default=None, description="手机号")
    email: str | None = Field(default=None, description="邮箱")
    summary: str | None = Field(default=None, description="个人概述")
    experiences: list[ResumeExperience] = Field(default_factory=list, description="工作经历(按时间倒序)")
    education: list[str] = Field(default_factory=list, description="教育经历")
    skills: list[str] = Field(default_factory=list, description="技能")
    projects: list[str] = Field(default_factory=list, description="项目")


class ResumeOutSchema(ResumeCreateSchema, BaseSchema, UserBySchema):
    """响应模型"""

    model_config = ConfigDict(from_attributes=True)

    structure: ResumeStructure | None = Field(default=None, description="结构化抽取结果(已解析成对象)")

    @model_validator(mode="after")
    def _fill_structure(self) -> "ResumeOutSchema":
        """把 ``structure_json`` 解析成 ``structure`` 对象。

        **为什么响应里给对象而不是只给 JSON 串**：前端要逐行展示「AI 从简历里
        读到了什么」并让顾问逐项应用，解析成对象后前端只做展示与映射，
        不用自己 parse 一串 JSON（解析失败也不该让页面整个崩掉）。

        参数:
        - 无（校验器入参为模型自身）。

        返回:
        - ResumeOutSchema: 自身。
        """
        if self.structure is None and self.structure_json:
            try:
                self.structure = ResumeStructure.model_validate_json(self.structure_json)
            except ValidationError:
                # 存档里的 JSON 坏了 → 不让整个响应失败，降级成「没有结构化结果」
                # （structure_status 仍是事实来源，页面据此提示重抽）
                self.structure = None
        return self


class ResumeQueryParam(BaseQueryParam, UserByQueryParam):
    """简历查询参数"""

    case_id: int | None = Field(None, description="所属案件", json_schema_extra={"q": "eq"})
    file_name: str | None = Field(None, description="原始文件名", json_schema_extra={"q": "like"})
    status: int | None = Field(None, description="解析状态", json_schema_extra={"q": "eq"})
