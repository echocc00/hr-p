"""A14 集成：真实 PostgreSQL + 真实 Redis —— 权限变更后旧会话必须立刻失效。

口径（端到端，不靠 mock 调用次数）：
1. 用户登录 → Redis 里落一份会话（快照里带着当时的权限串）；
2. 管理员改这个角色的权限 → **该用户的会话键必须被删掉**；
3. 拿旧 access token 再来请求 → 认证层直接 401（不是「权限还在但没生效」）；
4. 重新登录 → 新快照里是**新权限**（收回的串不再出现）。
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from redis.asyncio import Redis
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool
from starlette.requests import Request

from app.common.enums import RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.dependencies import _authenticate
from app.core.exceptions import CustomException
from app.core.security import decode_access_token
from app.modules.system.auth.service import LoginService
from app.modules.system.menu.model import MenuModel
from app.modules.system.menu.schema import MenuUpdateSchema
from app.modules.system.menu.service import MenuService
from app.modules.system.role.crud import RoleCRUD
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.role.schema import RolePermissionSettingSchema, RoleUpdateSchema
from app.modules.system.role.service import RoleService
from app.modules.system.user.model import UserModel, UserRolesModel

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL/Redis：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

IT_PERMISSION = "it_a14:perm"


@asynccontextmanager
async def _db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()


def _request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [(b"user-agent", b"pytest")], "client": ("127.0.0.1", 1)})


@asynccontextmanager
async def _fixture_user_role_menu() -> AsyncIterator[tuple[int, int, int]]:
    """造一个「角色 + 菜单权限 + 属于该角色的用户」，退出时清理干净。"""
    suffix = uuid.uuid4().hex[:8]
    async with _db() as db:
        menu = MenuModel(name=f"IT_A14按钮_{suffix}", type=3, order=999, permission=IT_PERMISSION)
        db.add(menu)
        await db.flush()
        role = RoleModel(name=f"IT_A14角色_{suffix}", code=f"IT_A14_{suffix}", order=999)
        db.add(role)
        await db.flush()
        db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        user = UserModel(username=f"it_a14_{suffix}", password="hash", name="IT A14", status=0)
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        menu_id, role_id, user_id = menu.id, role.id, user.id
    try:
        yield user_id, role_id, menu_id
    finally:
        async with _db() as db:
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user_id))
            await db.execute(delete(RoleMenusModel).where(RoleMenusModel.role_id == role_id))
            await db.execute(delete(UserModel).where(UserModel.id == user_id))
            await db.execute(delete(RoleModel).where(RoleModel.id == role_id))
            await db.execute(delete(MenuModel).where(MenuModel.id == menu_id))
            await db.commit()


@asynccontextmanager
async def _login(redis: Redis, user_id: int) -> AsyncIterator[tuple[str, str, str]]:
    """给指定用户签发一套会话，返回 (access_token, refresh_token, session_id)。"""
    async with _db() as db:
        user = (
            (
                await db.execute(
                    select(UserModel)
                    .options(selectinload(UserModel.roles), selectinload(UserModel.roles).selectinload(RoleModel.menus))
                    .where(UserModel.id == user_id)
                )
            )
            .scalar_one()
        )
        token = await LoginService.create_token(
            request=_request(),
            redis=redis,
            user=user,
            login_type="password",
            login_location="test",
        )
    session_id = decode_access_token(token=token.access_token).sub
    yield token.access_token, token.refresh_token, session_id


async def test_permission_change_invalidates_live_session(test_client) -> None:
    """改角色权限 → 该用户的在线会话立刻作废，旧 token 直接 401。"""
    redis = Redis(host="localhost", port=6379, db=1, decode_responses=True)
    try:
        async with _fixture_user_role_menu() as (user_id, role_id, menu_id):
            async with _login(redis, user_id) as (access_token, _refresh_token, session_id):
                session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
                assert await redis.exists(session_key) == 1, "登录后会话应当存在"

                # 管理员改这个角色的权限（收回该菜单）
                async with _db() as db:
                    await RoleService(AuthSchema(), db).set_permission(
                        RolePermissionSettingSchema(role_ids=[role_id], menu_ids=[], data_scope=1),
                        redis=redis,
                    )
                    # 请求级会话在请求结束时才提交；这里手动提交，好让重新登录看到新授权
                    await db.commit()

                # ① 会话键被删了
                assert await redis.exists(session_key) == 0, "权限变更后旧会话必须被主动失效"
                # ② 刷新令牌也没了（否则前端会拿它续期复活）
                assert await redis.exists(f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}") == 0

                # ③ 旧 token 再来请求 → 认证层直接拒绝
                async with _db() as db:
                    with pytest.raises(CustomException) as exc:
                        await _authenticate(access_token, db, redis)
                assert "失效" in str(exc.value) or "认证" in str(exc.value)
    finally:
        await redis.aclose()


async def test_relogin_after_permission_change_gets_new_snapshot(test_client) -> None:
    """重新登录 → 新快照里是被收回的权限串（旧快照不再作数）。"""
    redis = Redis(host="localhost", port=6379, db=1, decode_responses=True)
    try:
        async with _fixture_user_role_menu() as (user_id, role_id, _menu_id):
            async with _login(redis, user_id) as (_old_token, _old_refresh, old_session_id):
                async with _db() as db:
                    await RoleService(AuthSchema(), db).set_permission(
                        RolePermissionSettingSchema(role_ids=[role_id], menu_ids=[], data_scope=1),
                        redis=redis,
                    )
                    await db.commit()
                assert await redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:{old_session_id}") == 0

            # 重新登录：拿到的快照里不该再有那个被收回的权限串
            async with _login(redis, user_id) as (_new_token, _new_refresh, new_session_id):
                raw = await redis.get(f"{RedisInitKeyConfig.USER_SESSION.key}:{new_session_id}")
                assert raw is not None
                assert IT_PERMISSION not in raw, "收回后的权限串不该再出现在新快照里"
                await redis.delete(f"{RedisInitKeyConfig.USER_SESSION.key}:{new_session_id}")
    finally:
        await redis.aclose()


async def test_refresh_with_dead_session_returns_401(test_client) -> None:
    """会话被主动失效后，刷新接口必须回 **401**（不是 400）。

    理由：前端只在 401 时才走「静默续期失败 → 跳登录」；回 400 会让用户卡在
    一个坏会话里（每次请求都报错，页面却停在已登录的样子）。
    """
    redis = Redis(host="localhost", port=6379, db=1, decode_responses=True)
    try:
        async with _fixture_user_role_menu() as (user_id, _role_id, _menu_id):
            async with _login(redis, user_id) as (_access_token, refresh_token, session_id):
                # 模拟「被主动失效」：会话键没了
                await redis.delete(f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}")
                async with _db() as db:
                    with pytest.raises(CustomException) as exc:
                        await LoginService.refresh_token(db=db, redis=redis, refresh_token=refresh_token)
                assert exc.value.code == 401, f"会话失效应回 401，实际 {exc.value.code}"
    finally:
        await redis.aclose()


async def test_menu_permission_change_invalidates_live_session(test_client) -> None:
    """改菜单权限串 → 持有该菜单（经角色）的用户会话必须立刻作废。

    这条路径踩过一个真实的坑：service 先 `get_or_404` 取出菜单对象，紧接着
    CRUD.update 在**同一个 session** 里改它 —— SQLAlchemy identity map 返回的是
    同一个实例，于是「旧权限串」在比较之前就被改掉了 → 失效分支永远不触发。
    修法是先把旧值取出来存住，再改。
    """
    redis = Redis(host="localhost", port=6379, db=1, decode_responses=True)
    try:
        async with _fixture_user_role_menu() as (user_id, _role_id, menu_id):
            async with _login(redis, user_id) as (_access_token, _refresh_token, session_id):
                session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
                assert await redis.exists(session_key) == 1, "登录后会话应当存在"

                async with _db() as db:
                    await MenuService(AuthSchema(), db).update(
                        id=menu_id,
                        data=MenuUpdateSchema(permission="it_a14:perm_changed"),
                        redis=redis,
                    )
                    await db.commit()

                assert await redis.exists(session_key) == 0, "菜单权限串变更后旧会话必须被主动失效"
                assert await redis.exists(f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}") == 0
    finally:
        await redis.aclose()


async def test_role_status_change_invalidates_live_session(test_client) -> None:
    """停用角色 → 持有该角色的用户会话必须立刻作废。

    同上：``current`` 与 update 后的对象是 identity map 里的同一个实例，
    「旧状态」必须提前取出来存住。
    """
    redis = Redis(host="localhost", port=6379, db=1, decode_responses=True)
    try:
        async with _fixture_user_role_menu() as (user_id, role_id, _menu_id):
            async with _login(redis, user_id) as (_access_token, _refresh_token, session_id):
                session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
                assert await redis.exists(session_key) == 1, "登录后会话应当存在"

                async with _db() as db:
                    role = await RoleCRUD(AuthSchema(), db).get(id=role_id)
                    assert role is not None
                    await RoleService(AuthSchema(), db).update(
                        id=role_id,
                        data=RoleUpdateSchema(name=role.name, code=role.code, status=1),
                        redis=redis,
                    )
                    await db.commit()

                assert await redis.exists(session_key) == 0, "角色停用后旧会话必须被主动失效"
    finally:
        await redis.aclose()
