from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.plugin.module_coach.common.core_adapter import (
    BaseQueryParam,
    BaseSchema,
    PaginationQueryParam,
    UserByQueryParam,
    UserBySchema,
)

from .origin import DATA_ORIGIN_ACCEPTANCE, DATA_ORIGIN_BUSINESS, DATA_ORIGINS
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
    data_origin: str = Field(
        default=DATA_ORIGIN_BUSINESS,
        max_length=16,
        description=f"数据来源({DATA_ORIGIN_BUSINESS}业务 {DATA_ORIGIN_ACCEPTANCE}验收脚本)；标 acceptance 仅管理员可用",
    )

    @field_validator("data_origin")
    @classmethod
    def validate_data_origin(cls, v: str) -> str:
        """只放行已知的两种来源标记。

        参数:
        - v (str): 原始来源标记。

        返回:
        - str: 去除首尾空格后的来源标记。

        异常:
        - ValueError: 取值不在白名单内时抛出。
        """
        v = (v or "").strip()
        if v not in DATA_ORIGINS:
            raise ValueError(f"data_origin 只能是 {'/'.join(sorted(DATA_ORIGINS))}")
        return v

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


class CasePaginationQueryParam(PaginationQueryParam):
    """案件列表分页参数 —— **客户端没传 ``order_by`` 时保持 ``None``**。

    底座 ``PaginationQueryParam`` 的校验器把 ``None`` 规整成 ``[{"id": "asc"}]``
    （全站统一默认），而 coach 案件 controller 把它**原样下传** → **盖掉**了
    ``CaseService.page`` 自己的默认 → 案件列表**永远按 id 升序**，新建的案件
    全沉到最后一页（实测缺陷，见 ``docs/遗留债清单.md`` §8-15）。

    这里**只**改「``None`` 的含义」：客户端**没传** → 保持 ``None`` → 服务层用
    业务默认「**最新创建在前**」；客户端**显式传了** → 照它的来（默认不覆盖显式意图）。
    其余校验（字符串→JSON 数组、非法→报错）**完全沿用底座**。
    """

    @field_validator("order_by")
    @classmethod
    def validate_order_by(cls, v: Any) -> Any:
        """``None``（客户端没传）→ 保持 ``None``；其余**原样交给底座**校验。

        参数:
        - v (Any): 客户端传入的 ``order_by`` 原值。

        返回:
        - Any: ``None``（未传）或底座解析好的排序规则。
        """
        if v is None:
            return None
        return PaginationQueryParam.validate_order_by(v)
