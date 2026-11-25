"""简历的数据可见范围（data_scope）—— 随所属案件。

简历本身没有「归属人」字段，它的可见性就是**所属案件的可见性**：
- 底座判定「不受限」（超管 / data_scope=全部）→ 不过滤；
- 否则 → 所属案件在当前用户可见范围内（复用 ``case/scope.py`` 的归属规则）。
"""

from sqlalchemy import false, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.permission import Permission

from ..case.model import CoachCaseModel
from ..case.scope import build_case_scope_condition


async def build_resume_scope_condition(
    model: type,
    auth: AuthSchema,
    db: AsyncSession,
) -> ColumnElement | None:
    """构造简历的可见性条件。

    参数:
    - model (type): 简历模型类（需含 ``case_id`` 列）。
    - auth (AuthSchema): 当前登录上下文。
    - db (AsyncSession): 数据库会话。

    返回:
    - ColumnElement | None: 可见性条件；None 表示不受限（超管 / data_scope=全部）。
    """
    # 底座判定：当前用户在本模型上是否受 data_scope 限制
    if await Permission(model, auth, db)._permission_condition() is None:
        return None

    case_condition = await build_case_scope_condition(CoachCaseModel, auth, db)
    if case_condition is None:
        return None

    visible_case_ids = select(CoachCaseModel.id).where(case_condition, CoachCaseModel.is_deleted == false())
    return model.case_id.in_(visible_case_ids)
