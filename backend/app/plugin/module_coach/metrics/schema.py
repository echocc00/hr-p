"""采纳率指标的响应模型。

**两个 rate 的语义不同，字段名必须不同**（口径定版）：

- ``by_version[].adoption_rate`` = **采纳率** = ``adopted / total``（AI 提的漏洞被采纳的比例）；
- ``by_dimension[].rejection_rate`` = **拒绝率** = ``rejected / total``（某维度被否的比例）。

两个字段若都叫 ``rate``，消费方极易读反 —— 故在模型层就用不同名字钉死。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class VersionAdoptionMetrics(BaseModel):
    """单个方法论版本的采纳情况。"""

    scene: str = Field(default="resume", description="方法论场景(resume简历/call沟通记录)")
    rubric_version: int = Field(description="方法论版本号（int，升序）")
    total: int = Field(default=0, description="去重后的漏洞数（不是反馈条数）")
    adopted: int = Field(default=0, description="采纳数")
    rejected: int = Field(default=0, description="不采纳数")
    rewritten: int = Field(default=0, description="改写数")
    adoption_rate: float = Field(default=0.0, description="采纳率(采纳数/漏洞数)")


class DimensionRejectionMetrics(BaseModel):
    """单个方法论维度的拒绝情况。"""

    dimension_key: str = Field(description="方法论维度key")
    total: int = Field(default=0, description="去重后的漏洞数（不是反馈条数）")
    rejected: int = Field(default=0, description="不采纳数")
    rejection_rate: float = Field(default=0.0, description="拒绝率(不采纳数/漏洞数)")


class AdoptionMetrics(BaseModel):
    """采纳率指标汇总。

    ``notes`` 与 ``excluded_null_case_rows`` / ``excluded_acceptance_rows`` 是**硬要求**：
    被排除掉的行（「无关联案件的沟通类反馈」「验收脚本数据」「样本不足」）必须**写在返回值里**，
    不能静默丢掉 —— 否则消费方无从判断这批数字能信到什么程度。
    """

    by_version: list[VersionAdoptionMetrics] = Field(default_factory=list, description="按方法论版本分组的采纳情况")
    by_dimension: list[DimensionRejectionMetrics] = Field(default_factory=list, description="按方法论维度分组的拒绝情况")
    sample_size: int = Field(default=0, description="本次聚合实际计入的去重漏洞总数（可复核样本量）")
    sample_sufficient: bool = Field(default=False, description="样本是否足够（样本量不足门槛时为 false）")
    scope: str = Field(default="business", description="聚合口径(business只算业务数据 all含验收数据)")
    excluded_null_case_rows: int = Field(default=0, description="因案件为空被排除的行数")
    excluded_acceptance_rows: int = Field(default=0, description="因属验收脚本数据被排除的行数")
    notes: list[str] = Field(default_factory=list, description="口径说明（被排除的行、样本不足等）")
