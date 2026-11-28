from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.base_schema import BaseQueryParam, BaseSchema, UserByQueryParam, UserBySchema

from .stage import allowed_next_stages


class CaseCreateSchema(BaseModel):
    """新增模型"""

    name: str = Field(..., min_length=1, max_length=64, description="候选人姓名")
    job_title: str | None = Field(default=None, max_length=128, description="目标岗位")
    job_company: str | None = Field(default=None, max_length=128, description="目标公司")
    jd_text: str | None = Field(default=None, description="岗位JD原文")
    phone: str | None = Field(default=None, max_length=32, description="手机号")
    wechat: str | None = Field(default=None, max_length=64, description="微信")
    email: str | None = Field(default=None, max_length=128, description="邮箱")
    source: str | None = Field(default=None, max_length=64, description="来源渠道")
    current_company: str | None = Field(default=None, max_length=128, description="当前公司")
    current_title: str | None = Field(default=None, max_length=128, description="当前职位")
    expected_salary: str | None = Field(default=None, max_length=64, description="期望薪资(自由文本)")
    intention: int | None = Field(default=None, ge=0, le=5, description="意向强度(0未知 1很低 2较低 3一般 4较高 5很高)")
    tags: str | None = Field(default=None, max_length=256, description="标签(逗号分隔)")
    notes: str | None = Field(default=None, description="备注")

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """去除姓名首尾空格；去掉后为空则拒绝。

        参数:
        - v (str): 原始姓名。

        返回:
        - str: 去空白后的姓名。

        异常:
        - ValueError: 姓名去空白后为空时抛出。
        """
        v = v.strip()
        if not v:
            raise ValueError("候选人姓名不能为空")
        return v


class CaseUpdateSchema(BaseModel):
    """更新模型"""

    name: str | None = Field(default=None, min_length=1, max_length=64, description="候选人姓名")
    job_title: str | None = Field(default=None, max_length=128, description="目标岗位")
    job_company: str | None = Field(default=None, max_length=128, description="目标公司")
    jd_text: str | None = Field(default=None, description="岗位JD原文")
    phone: str | None = Field(default=None, max_length=32, description="手机号")
    wechat: str | None = Field(default=None, max_length=64, description="微信")
    email: str | None = Field(default=None, max_length=128, description="邮箱")
    source: str | None = Field(default=None, max_length=64, description="来源渠道")
    current_company: str | None = Field(default=None, max_length=128, description="当前公司")
    current_title: str | None = Field(default=None, max_length=128, description="当前职位")
    expected_salary: str | None = Field(default=None, max_length=64, description="期望薪资(自由文本)")
    intention: int | None = Field(default=None, ge=0, le=5, description="意向强度(0未知 1很低 2较低 3一般 4较高 5很高)")
    tags: str | None = Field(default=None, max_length=256, description="标签(逗号分隔)")
    notes: str | None = Field(default=None, description="备注")


class CaseStageUpdateSchema(BaseModel):
    """阶段流转模型"""

    stage: int = Field(..., ge=0, le=5, description="阶段(0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失)")


class CaseProfileApplySchema(BaseModel):
    """把简历的 AI 抽取结果应用到档案的入参。

    **必须同时给档案与简历**：简历 ID 决定「取哪份抽取结果」，
    案件 ID 决定「写到哪个档案」—— 后端会校验两者确实相关。
    """

    case_id: int = Field(..., ge=1, description="档案(案件)ID")
    resume_id: int = Field(..., ge=1, description="简历ID")


class CaseOutSchema(CaseCreateSchema, BaseSchema, UserBySchema):
    """响应模型"""

    model_config = ConfigDict(from_attributes=True)

    stage: int = Field(default=0, description="阶段")
    owner_id: int | None = Field(default=None, description="当前归属顾问ID")
    allowed_next_stages: list[int] = Field(default_factory=list, description="允许流转到的下一阶段(阶段机口径)")
    round_count: int = Field(default=0, description="已沟通轮次数(0=还没聊过)")

    @model_validator(mode="after")
    def _fill_allowed_next_stages(self) -> "CaseOutSchema":
        """按阶段机补齐「允许的下一阶段」。

        **为什么由后端给**：合法去向是后端阶段机的口径（``case/stage.py``），
        前端若自己猜下一步（早先的 ``(stage + 1) % 6``）就会在「已流失」这种
        终态上发出必然被拒的请求 —— 后端给了，前端只展示，不猜。

        参数:
        - 无（校验器入参为模型自身）。

        返回:
        - CaseOutSchema: 自身。
        """
        if not self.allowed_next_stages:
            self.allowed_next_stages = allowed_next_stages(self.stage)
        return self


class CaseQueryParam(BaseQueryParam, UserByQueryParam):
    """案件查询参数"""

    name: str | None = Field(None, description="候选人姓名", json_schema_extra={"q": "like"})
    job_title: str | None = Field(None, description="目标岗位", json_schema_extra={"q": "like"})
    job_company: str | None = Field(None, description="目标公司", json_schema_extra={"q": "like"})
    stage: int | None = Field(None, description="阶段", json_schema_extra={"q": "eq"})
    owner_id: int | None = Field(None, description="当前归属顾问", json_schema_extra={"q": "eq"})
    phone: str | None = Field(None, description="手机号", json_schema_extra={"q": "eq"})
    source: str | None = Field(None, description="来源渠道", json_schema_extra={"q": "eq"})
    intention: int | None = Field(None, ge=0, le=5, description="意向强度", json_schema_extra={"q": "eq"})
    ids: list[int] | None = Field(
        None,
        description="案件ID集合（待办卡下钻用；重复传 ids=1&ids=2）",
        json_schema_extra={"q": "in"},
    )
