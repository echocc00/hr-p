"""案件下游表的数据可见范围（data_scope）—— 统一经**案件维度**推导。

诊断报告、诊断漏洞、诊断反馈都是**案件的下游数据**：它们自己没有「归属人」
维度，可见性只能由**所属案件**推导（裁决 K）。

与 ``resume/scope.py`` 同款形状：
- 底座判定「不受限」（超管 / data_scope=全部）→ 不过滤（fail-open，与底座逐字一致）；
- 否则 → ``case_id ∈ 可见案件``（可见案件 = 底座条件 OR 归属人是本人）。

三张表共用本模块的 ``build_case_scoped_condition`` —— 一份实现、一处正确。
"""

from sqlalchemy import false, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.permission import Permission

from ..case.model import CoachCaseModel
from ..case.scope import build_case_scope_condition


async def build_case_scoped_condition(
    model: type,
    auth: AuthSchema,
    db: AsyncSession,
) -> ColumnElement | None:
    """构造「案件下游表」的可见性条件：``case_id ∈ 可见案件``。

    参数:
    - model (type): 模型类（需含 ``case_id`` 列）。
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
