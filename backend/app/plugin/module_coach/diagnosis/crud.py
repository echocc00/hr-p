"""诊断的数据层。

**可见性条件由 Service 层显式注入**（G8，见 ``DiagnosisService.scoped_*_crud``），
注入的是「所属案件在当前用户可见范围内」（规则见 ``diagnosis/scope.py``）。

未注入时的兜底 = **底座条件 AND 案件可见**，即 Service 口径（案件维度）的**真子集**
（该身份不受限时两者相等）—— fail closed：绕过 Service 只会看到**更少或相等**的数据，
绝不会更多。

⚠️ 不能只退回底座条件：底座是「创建人维度」，与案件维度**不是同一个维度**
（案件转交或被软删后，顾问自己创建的诊断记录仍会被单看底座口径捞出来）。
"""

from sqlalchemy import and_, false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_model import ModelMixin
from app.core.base_schema import AuthSchema
from app.core.permission import Permission

from .model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from .schema import (
    DiagnosisReportCreateSchema,
    DiagnosisReportUpdateSchema,
    FindingCreateSchema,
    FindingUpdateSchema,
)
from .scope import build_case_scoped_condition


class CaseScopedCRUD[ModelType: ModelMixin, CreateSchemaType, UpdateSchemaType](
    CRUDBase[ModelType, CreateSchemaType, UpdateSchemaType]
):
    """「案件下游表」的通用 CRUD —— 可见性条件 = ``case_id ∈ 可见案件``。

    报告、漏洞、反馈三张表共用本基类：可见性规则只有一份实现。

    与 ``CoachResumeCRUD`` 的差别只有一处：注入的 scope 条件直接就是
    「案件可见性」（简历侧还要多走一层「简历 → 所属案件」），故此处不再叠加底座条件。
    """

    def __init__(self, model: type[ModelType], auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化数据层。

        参数:
        - model (type[ModelType]): SQLAlchemy 模型类。
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回「底座条件 AND 案件可见」（fail closed）。
        """
        super().__init__(model=model, auth=auth, db=db)
        self.scope_condition = scope_condition

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 数据权限（案件维度）+ 查询条件。

        参数:
        - include_deleted (bool): 是否包含已删除记录。
        - **kwargs: 字段名=值 的查询条件（值支持 ``(操作符, 值)`` 元组）。

        返回:
        - list[ColumnElement]: WHERE 条件列表。
        """
        conditions: list[ColumnElement] = []

        if hasattr(self.model, "is_deleted") and not include_deleted:
            conditions.append(getattr(self.model, "is_deleted") == false())

        scope_condition = self.scope_condition
        if scope_condition is None:
            # 兜底：底座条件 AND 案件可见 → 恒为 Service 口径（案件维度）的子集。
            case_scope = await build_case_scoped_condition(self.model, self.auth, self.db)
            if case_scope is not None:
                base = await Permission(self.model, self.auth, self.db)._permission_condition()
                scope_condition = case_scope if base is None else and_(base, case_scope)
        if scope_condition is not None:
            conditions.append(scope_condition)

        for key, value in kwargs.items():
            if value is None or value == "":
                continue
            attr = getattr(self.model, key)
            if isinstance(value, tuple):
                conditions.extend(self._resolve_condition(attr, value))
            else:
                conditions.append(attr == value)
        return conditions


class CoachDiagnosisReportCRUD(CaseScopedCRUD[CoachDiagnosisReportModel, DiagnosisReportCreateSchema, DiagnosisReportUpdateSchema]):
    """诊断报告数据层。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件（见类说明）。
        """
        super().__init__(model=CoachDiagnosisReportModel, auth=auth, db=db, scope_condition=scope_condition)


class CoachDiagnosisFindingCRUD(CaseScopedCRUD[CoachDiagnosisFindingModel, FindingCreateSchema, FindingUpdateSchema]):
    """诊断漏洞条目数据层。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件（见类说明）。
        """
        super().__init__(model=CoachDiagnosisFindingModel, auth=auth, db=db, scope_condition=scope_condition)
