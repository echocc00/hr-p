from sqlalchemy import and_, false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema
from app.core.permission import Permission

from .model import CoachResumeModel
from .schema import ResumeCreateSchema, ResumeUpdateSchema
from .scope import build_resume_scope_condition


class CoachResumeCRUD(CRUDBase[CoachResumeModel, ResumeCreateSchema, ResumeUpdateSchema]):
    """简历数据层。

    底座 ``CRUDBase._build_conditions`` 的权限条件是「上传人维度」（``created_id == 我``），
    而简历的可见性应以**所属案件**为准（案件可转交，简历随之转移）。

    **可见性条件由 Service 层显式注入**（G8，见 ``ResumeService.scoped_crud``），
    注入的是「所属案件在当前用户可见范围内」（规则见 ``resume/scope.py``）。

    未注入时的兜底 = **底座条件 AND 所属案件可见**，即 Service 口径（随案件维度）
    的**真子集**（该身份不受限时两者相等）—— fail closed：
    绕过 Service 只会看到**更少或相等**的数据，绝不会更多。

    ⚠️ 不能只退回底座条件：底座是「上传人维度」，与 Service 的「随案件维度」
    **不是同一个维度**（案件转交或被软删后，顾问自己上传的简历仍会被单看底座口径捞出来）。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession, scope_condition: ColumnElement | None = None) -> None:
        """初始化CRUD数据层

        参数:
        - auth (AuthSchema): 认证信息模型
        - db (AsyncSession): 数据库会话
        - scope_condition (ColumnElement | None): 数据权限条件；None 时退回「底座条件 AND 所属案件可见」（fail closed）。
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
            # 兜底：底座条件 AND 所属案件可见 → 恒为 Service 口径（随案件）的子集。
            # 所属案件可见 ⟺ Service 口径（见 resume/scope.py）；它为 None 表示该身份不受限
            # （超管 / data_scope=全部）→ Service 同样不加条件 → 两侧相等，⊆ 仍成立。
            case_scope = await build_resume_scope_condition(self.model, self.auth, self.db)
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
