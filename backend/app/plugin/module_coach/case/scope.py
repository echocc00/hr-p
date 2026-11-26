"""辅导案件的数据可见范围（data_scope）规则。

底座 ``app/core/permission.py`` 已实现三级数据权限（1 仅本人 / 2 本部门及以下 / 3 全部），
但它的过滤维度是「创建人」：仅本人 → ``created_id == 当前用户``。

辅导案件多一个「当前归属顾问」维度 —— 案件可以转交给另一位顾问，转交后新顾问并不是创建人，
只用创建人维度过滤会把他挡在自己的案子外面。因此在底座条件之上叠加 ``owner_id == 当前用户``：

- 底座判定「不受限」（超管 / data_scope=全部）→ 不过滤；
- 否则 → ``底座条件 OR owner_id == 当前用户``。

本模块是 Service 层显式处理 data_scope 的唯一入口（G8：数据权限由 Service 层负责）。
"""

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.permission import Permission

from .crud import CoachCaseCRUD
from .model import CoachCaseModel


async def build_case_scope_condition(
    model: type,
    auth: AuthSchema,
    db: AsyncSession,
) -> ColumnElement | None:
    """构造辅导案件的可见性条件。

    参数:
    - model (type): 案件模型类（需含 ``owner_id`` 列）。
    - auth (AuthSchema): 当前登录上下文。
    - db (AsyncSession): 数据库会话。

    返回:
    - ColumnElement | None: 可见性条件；None 表示不受限（超管 / data_scope=全部）。
    """
    # 底座判定：是否需要按 data_scope 过滤，以及「创建人维度」的过滤条件
    base_condition = await Permission(model, auth, db)._permission_condition()
    if base_condition is None:
        return None

    user_id = auth.user.id if auth.user else None
    if not user_id:
        return None

    return or_(base_condition, model.owner_id == user_id)


async def ensure_case_visible(
    case_id: int,
    auth: AuthSchema,
    db: AsyncSession,
    *,
    action: str | None = None,
) -> None:
    """校验案件存在且在当前用户可见范围内。

    **写操作的前置闸门**：不允许给「看不见的案件」写任何下游数据 ——
    那等于往别人的案子里塞东西（轮次 / 沟通记录 / 事件都走这道闸门）。

    **``action`` 是给闸门「指名」的**：同一道闸门被多个服务复用时，
    错误信息要能指出**是哪条业务动作**被拦下的（否则用例分不清是哪道闸门拦的，
    真出问题时定位不了）。例如沟通服务传 ``action="无法录入沟通记录"`` →
    消息为「案件不存在或无权查看，无法录入沟通记录」；不传则沿用通用文案。

    参数:
    - case_id (int): 案件 ID。
    - auth (AuthSchema): 认证上下文。
    - db (AsyncSession): 数据库会话。
    - action (str | None): 业务动作描述（用于指名被拦下的动作）。

    异常:
    - CustomException: 案件不存在或无权查看时抛出（4xx）。
    """
    condition = await build_case_scope_condition(CoachCaseModel, auth, db)
    case_row = await CoachCaseCRUD(auth, db, scope_condition=condition).get(id=case_id)
    if not case_row:
        msg = "案件不存在或无权查看"
        if action:
            msg = f"{msg}，{action}"
        raise CustomException(msg=msg)
