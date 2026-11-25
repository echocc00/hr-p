"""诊断反馈与候选的数据层。

**关于数据权限（data_scope）的显式说明（G8）—— 两个 CRUD 的口径不同，故分开写**：

① ``CoachFeedbackCRUD``：反馈是**案件的下游数据**（它挂在某条诊断漏洞上），
   可见性经案件维度推导（见 ``diagnosis/scope.py``），与报告/漏洞共用同一 helper。

② ``CoachRubricCandidateCRUD``：**刻意不套用底座的行级过滤** ——
   候选描述的是「**方法论本身**被否了几次」，是**全局方法论资产**，
   与 ``coach_rubric_version`` 同性质。理由与 Task 3 的裁决一致：
   「AI 的判断必须贴着**猎头本人**的方法论跑」—— 若按创建人/部门隔离，
   同一套方法论的修订线索会被切碎成互不可见的小圈子，管理员也拿不到全局证据。
   因此候选表的可见性边界由**功能权限**（``module_coach:feedback:query``）承担，
   而不是行级数据权限。

   **边界（裁决 P，勿越界扩张）**：这条「全局方法论资产」的论证**只覆盖**
   ``dimension_key`` / ``source_ref`` / ``evidence_count``，
   **不覆盖用户自由文本** —— 猎头自己写的审核备注原话**只留在** ``coach_feedback.reason``
   （案件维度、已受 scope 约束），并由 ``GET /coach/feedback/list`` 让猎头看回。
   候选的 ``suggestion`` 因此是**系统派生**文案（维度标识 + 维度名 + 被否次数），零用户输入。

这不是「忘了写过滤」，而是把边界换到了正确的维度上 —— 故在此显式落一段说明，
避免后续维护者按「其它模块都有 scope」的习惯误加过滤。
"""

from sqlalchemy import false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema

from ..diagnosis.crud import CaseScopedCRUD
from .model import CoachFeedbackModel, CoachRubricCandidateModel
from .schema import (
    FeedbackCreateSchema,
    FeedbackUpdateSchema,
    RubricCandidateCreateSchema,
    RubricCandidateUpdateSchema,
)


class CoachFeedbackCRUD(CaseScopedCRUD[CoachFeedbackModel, FeedbackCreateSchema, FeedbackUpdateSchema]):
    """反馈数据层（案件下游表，可见性经案件维度推导）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件（见 ``diagnosis/scope.py``）。
        """
        super().__init__(model=CoachFeedbackModel, auth=auth, db=db, scope_condition=scope_condition)


class CoachRubricCandidateCRUD(CRUDBase[CoachRubricCandidateModel, RubricCandidateCreateSchema, RubricCandidateUpdateSchema]):
    """方法论修订候选数据层。

    与 ``CoachRubricVersionCRUD`` 同款：**不加 data_scope 条件**（理由见本模块 docstring）。
    其余行为（软删除过滤、查询条件拼装）沿用底座约定。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        """
        super().__init__(model=CoachRubricCandidateModel, auth=auth, db=db)

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 查询条件（**不加 data_scope**）。

        参数:
        - include_deleted (bool): 是否包含已删除记录。
        - **kwargs: 字段名=值 的查询条件（值支持 ``(操作符, 值)`` 元组）。

        返回:
        - list[ColumnElement]: WHERE 条件列表。
        """
        conditions: list[ColumnElement] = []

        if hasattr(self.model, "is_deleted") and not include_deleted:
            conditions.append(getattr(self.model, "is_deleted") == false())

        for key, value in kwargs.items():
            if value is None or value == "":
                continue
            attr = getattr(self.model, key)
            if isinstance(value, tuple):
                conditions.extend(self._resolve_condition(attr, value))
            else:
                conditions.append(attr == value)
        return conditions
