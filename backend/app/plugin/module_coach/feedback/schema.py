"""诊断反馈与「方法论修订候选」的 Pydantic 模型。

**G9 的结构化落点**：``RubricCandidateCreateSchema.status`` 带校验器 ——
只有 ``0``（待审）能通过构造。AI 想把候选直接变成「已采纳」在**类型层**就做不到，
不靠调用方自觉。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.plugin.module_coach.common.core_adapter import BaseSchema

# 反馈目标类型
FEEDBACK_TARGET_DIAGNOSIS: int = 1  # 诊断漏洞
FEEDBACK_TARGET_COMMUNICATION: int = 2  # 沟通记录（本骨架范围内尚无对应实体）

# 审核 / 反馈决策
DECISION_ADOPTED: int = 1  # 采纳
DECISION_REJECTED: int = 2  # 不采纳
DECISION_REWRITTEN: int = 3  # 改写

# 候选状态（G9：AI 只能写 0 待审）
CANDIDATE_STATUS_PENDING: int = 0  # 待审
CANDIDATE_STATUS_ADOPTED: int = 1  # 已采纳
CANDIDATE_STATUS_REJECTED: int = 2  # 已驳回

# 候选审批动作（管理员填）
APPROVAL_ACTION_ACCEPT: str = "accept"  # 采纳 → 产出方法论草案
APPROVAL_ACTION_REJECT: str = "reject"  # 驳回 → 必须填理由

# 候选清单的状态过滤（query 参数 status=）
CANDIDATE_FILTER_OPEN: str = "open"  # 默认：待审 + 已采纳（**不含已驳回**）
CANDIDATE_FILTER_PENDING: str = "pending"  # 只看待审
CANDIDATE_FILTER_ADOPTED: str = "adopted"  # 只看已采纳
CANDIDATE_FILTER_REJECTED: str = "rejected"  # 只看已驳回
CANDIDATE_FILTER_ALL: str = "all"  # 全部

# 候选清单的合法过滤取值 —— 用它做入参校验，非法值直接 422（**不静默当成「全部」**）
CandidateStatusFilter = Literal["open", "pending", "adopted", "rejected", "all"]


class FeedbackCreateSchema(BaseModel):
    """反馈入库模型。"""

    case_id: int | None = Field(default=None, ge=1, description="所属案件ID(可空：沟通类反馈无案件)")
    target_type: int = Field(..., ge=1, le=2, description="目标类型(1诊断 2沟通)")
    target_id: int = Field(..., ge=1, description="目标记录ID")
    decision: int = Field(..., ge=1, le=3, description="决策(1采纳 2不采纳 3改写)")
    reason: str | None = Field(default=None, description="反馈理由")
    rubric_dim: str | None = Field(default=None, max_length=64, description="归因的方法论维度key")


class FeedbackUpdateSchema(BaseModel):
    """反馈更新模型。"""

    decision: int | None = Field(default=None, ge=1, le=3, description="决策(1采纳 2不采纳 3改写)")
    reason: str | None = Field(default=None, description="反馈理由")
    rubric_dim: str | None = Field(default=None, max_length=64, description="归因的方法论维度key")


class FeedbackRecordSchema(BaseModel):
    """反馈请求模型（对外接口）。"""

    target_type: int = Field(default=FEEDBACK_TARGET_DIAGNOSIS, ge=1, le=2, description="目标类型(1诊断 2沟通)")
    target_id: int = Field(..., ge=1, description="目标记录ID")
    decision: int = Field(..., ge=1, le=3, description="决策(1采纳 2不采纳 3改写)")
    reason: str | None = Field(default=None, max_length=2000, description="反馈理由")
    rubric_dim: str | None = Field(default=None, max_length=64, description="归因的方法论维度key（留空则取目标记录自身的维度）")


class FeedbackOutSchema(BaseSchema):
    """反馈响应模型。"""

    model_config = ConfigDict(from_attributes=True)

    case_id: int | None = Field(default=None, description="所属案件ID")
    target_type: int = Field(description="目标类型(1诊断 2沟通)")
    target_id: int = Field(description="目标记录ID")
    decision: int = Field(description="决策(1采纳 2不采纳 3改写)")
    reason: str | None = Field(default=None, description="反馈理由")
    rubric_dim: str | None = Field(default=None, description="归因的方法论维度key")


class CandidateEvidenceOutSchema(BaseSchema):
    """候选的**猎头原话**证据（管理员只读，A2）。

    **这是裁决 P 的另一半**：候选表不套 data_scope → 绝不载用户自由文本；
    但原话只留在 ``coach_feedback.reason``（案件维度）→ 管理员判断
    「这条候选该不该进方法论」时需要证据。故另开一个**按需、只读**的口子，
    端点级挂管理员权限串、服务层再过 ``ensure_admin()``。
    """

    model_config = ConfigDict(from_attributes=True)

    case_id: int | None = Field(default=None, description="所属案件ID(可空：沟通类反馈无案件)")
    target_id: int = Field(description="被否的诊断漏洞ID")
    reason: str | None = Field(default=None, description="猎头写下的原话")


class RubricCandidateCreateSchema(BaseModel):
    """候选入库模型。

    ``status`` **恒为 0**（待审）：G9 规定 AI 只能提候选，不能让候选生效。

    ``suggestion`` 只装**系统派生**的说明（维度标识 + 维度名 + 被否次数），
    **零用户输入**（裁决 P）—— 候选表不套 data_scope，用户原话放进来即跨用户泄露。
    """

    scene: str = Field(..., min_length=1, max_length=32, description="场景(resume|call)")
    dimension_key: str = Field(..., min_length=1, max_length=64, description="方法论维度key")
    source_ref: str = Field(default="", max_length=512, description="方法论出处")
    suggestion: str = Field(default="", description="系统派生的修订建议（零用户输入）")
    evidence_count: int = Field(default=1, ge=0, description="证据计数(该维度被否过的不同漏洞数)")
    status: int = Field(default=CANDIDATE_STATUS_PENDING, description="候选状态(恒为0待审)")

    @field_validator("status")
    @classmethod
    def _status_must_be_pending(cls, value: int) -> int:
        """G9：AI 只能提交**待审**候选 —— 状态不是 0 直接拒。

        参数:
        - value (int): 待校验的状态值。

        返回:
        - int: 校验通过的状态值。

        异常:
        - ValueError: 状态不是 0（待审）时抛出。
        """
        if value != CANDIDATE_STATUS_PENDING:
            raise ValueError("G9：AI 只能提交待审候选（status 恒为 0），候选生效须由管理员发布方法论")
        return value


class RubricCandidateUpdateSchema(BaseModel):
    """候选更新模型。"""

    source_ref: str | None = Field(default=None, max_length=512, description="方法论出处")
    suggestion: str | None = Field(default=None, description="系统派生的修订建议（零用户输入）")
    evidence_count: int | None = Field(default=None, ge=0, description="证据计数(该维度被否过的不同漏洞数)")


class RubricCandidateOutSchema(BaseSchema):
    """候选响应模型。"""

    model_config = ConfigDict(from_attributes=True)

    scene: str = Field(description="场景(resume|call)")
    dimension_key: str = Field(description="方法论维度key")
    dimension_name: str = Field(default="", description="方法论维度中文名(解析不到时回落为 key)")
    source_ref: str = Field(description="方法论出处")
    suggestion: str = Field(description="系统派生的修订建议（零用户输入）")
    evidence_count: int = Field(description="证据计数(该维度被否过的不同漏洞数)")
    status: int = Field(description="状态(0待审 1已采纳 2已驳回)")


class RubricCandidateApprovalSchema(BaseModel):
    """候选审批请求模型。

    ``action`` 取值只有两个：
    - ``accept``：采纳 → 在当前方法论快照上产出一份**草案**（**不发布**，G9）；
    - ``reject``：驳回 → **必须**填 ``note``（否则 400），不产出草案。
    """

    action: str = Field(..., min_length=1, max_length=16, description="审批动作(accept采纳|reject驳回)")
    note: str | None = Field(default=None, max_length=2000, description="审批备注（驳回时必填）")


class ApprovalResult(BaseModel):
    """候选审批结果。

    **不含任何「已发布」语义**：``draft_yaml`` 是**草案**文本，
    方法论的生效版本只有管理员显式发布才会变（G9）。
    """

    draft_yaml: str = Field(default="", description="审批产出的方法论草案YAML文本（驳回时为空串）")
    next_version: int = Field(..., ge=1, description="草案对应的下一个方法论版本号")
    candidate_status: int = Field(..., description="候选状态(0待审 1已采纳 2已驳回)")
