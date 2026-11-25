from sqlalchemy import false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema

from .model import CoachResumeModel
from .schema import ResumeCreateSchema, ResumeUpdateSchema
from .scope import build_resume_scope_condition


class CoachResumeCRUD(CRUDBase[CoachResumeModel, ResumeCreateSchema, ResumeUpdateSchema]):
    """简历数据层。

    底座 ``CRUDBase._build_conditions`` 的权限条件是「上传人维度」（``created_id == 我``），
    而简历的可见性应以**所属案件**为准（案件可转交，简历随之转移）。
    这里重写条件拼装：把底座的权限条件换成「所属案件在可见范围内」
    （规则见 ``resume/scope.py``），由 Service 层经 ``ResumeService.scoped_crud`` 显式给出。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化CRUD数据层

        参数:
        - auth (AuthSchema): 认证信息模型
        - db (AsyncSession): 数据库会话
        - scope_condition (ColumnElement | None): 数据权限条件；None 时按同一规则兜底重算。
        """
        super().__init__(model=CoachResumeModel, auth=auth, db=db)
        self.scope_condition = scope_condition

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 数据权限（随案件）+ 查询条件。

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
            scope_condition = await build_resume_scope_condition(self.model, self.auth, self.db)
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
