from sqlalchemy import false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema
from app.core.permission import Permission

from .model import CoachCaseModel
from .schema import CaseCreateSchema, CaseUpdateSchema


class CoachCaseCRUD(CRUDBase[CoachCaseModel, CaseCreateSchema, CaseUpdateSchema]):
    """辅导案件数据层。

    底座 ``CRUDBase._build_conditions`` 内建了「创建人维度」的 data_scope 条件，
    而辅导案件的可见性还要看「当前归属顾问」（案件可转交）。

    **可见性条件由 Service 层显式注入**（G8，见 ``CaseService.scoped_crud``），
    注入的是「底座条件 OR 归属人是本人」（规则见 ``case/scope.py``）。

    未注入时的兜底刻意**退回底座权限条件**（``created_id == 我``）而不是自行重算
    owner-aware 口径 —— fail closed：底座口径恒为 Service 口径（底座 OR 归属人 == 我）的
    **子集**，绕过 Service 只会看到**更少或相等**的数据，绝不会更多。
    这样「数据权限由 Service 层负责」就成了一条结构性约束，而不是一句约定。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化CRUD数据层

        参数:
        - auth (AuthSchema): 认证信息模型
        - db (AsyncSession): 数据库会话
        - scope_condition (ColumnElement | None): 数据权限条件；None 时退回底座权限条件（fail closed）。
        """
        super().__init__(model=CoachCaseModel, auth=auth, db=db)
        self.scope_condition = scope_condition

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 数据权限（归属维度）+ 查询条件。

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
            # 兜底：退回底座权限条件（fail closed）。
            # 底座只按「创建人」维度过滤，比 Service 的 owner-aware 口径更严格；
            # 超管 / data_scope=全部时底座返回 None（不加条件），与底座语义一致。
            scope_condition = await Permission(self.model, self.auth, self.db)._permission_condition()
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
