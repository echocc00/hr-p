from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseQueryParam, BaseSchema, UserByQueryParam, UserBySchema

# 案件阶段取值（与 coach_case.stage 注释一致）
STAGE_TODO_SCREEN = 0  # 待筛
STAGE_TODO_CONTACT = 1  # 待沟通
STAGE_COACHING = 2  # 辅导中
STAGE_INTERVIEWED = 3  # 已面试
STAGE_DEALED = 4  # 已成交
STAGE_LOST = 5  # 已流失


class CaseCreateSchema(BaseModel):
    """新增模型"""

    name: str = Field(..., min_length=1, max_length=64, description="候选人姓名")
    job_title: str | None = Field(default=None, max_length=128, description="目标岗位")
    job_company: str | None = Field(default=None, max_length=128, description="目标公司")
    jd_text: str | None = Field(default=None, description="岗位JD原文")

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


class CaseStageUpdateSchema(BaseModel):
    """阶段流转模型"""

    stage: int = Field(..., ge=0, le=5, description="阶段(0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失)")


class CaseOutSchema(CaseCreateSchema, BaseSchema, UserBySchema):
    """响应模型"""

    model_config = ConfigDict(from_attributes=True)

    stage: int = Field(default=0, description="阶段")
    owner_id: int | None = Field(default=None, description="当前归属顾问ID")


class CaseQueryParam(BaseQueryParam, UserByQueryParam):
    """案件查询参数"""

    name: str | None = Field(None, description="候选人姓名", json_schema_extra={"q": "like"})
    job_title: str | None = Field(None, description="目标岗位", json_schema_extra={"q": "like"})
    job_company: str | None = Field(None, description="目标公司", json_schema_extra={"q": "like"})
    stage: int | None = Field(None, description="阶段", json_schema_extra={"q": "eq"})
    owner_id: int | None = Field(None, description="当前归属顾问", json_schema_extra={"q": "eq"})
