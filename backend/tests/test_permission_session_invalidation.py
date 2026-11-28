"""A14：权限变更后主动失效相关用户会话 —— 服务层埋点测试。

这一层守的是「**谁改了权限，谁的会话要断**」：
- 角色权限设置 / 角色启停 → 该角色下的用户会话失效；
- 用户角色变更 / 用户停用 → 该用户的会话失效；
- 菜单权限串变更 → 持有该菜单的角色下的用户会话失效。

用的是真的 ``SessionManager`` + 内存 Redis：断言落在**会话键真被删**上，
不是「某个 mock 被调用过」那种空断言。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from redis.asyncio import Redis

from app.common.enums import RedisInitKeyConfig
from app.core.base_schema import BatchSetAvailable
from app.modules.system.menu.schema import MenuUpdateSchema
from app.modules.system.role.schema import RolePermissionSettingSchema
from app.modules.system.user.schema import UserUpdateSchema


async def _put_session(redis: Redis, *, user_id: int, session_id: str) -> None:
    """写入一份登录会话（与 ``LoginService.create_token`` 同构）。"""
    payload = json.dumps({"session_id": session_id, "user_id": user_id, "permissions": ["a:b"]})
    await redis.set(name=f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}", value=payload)
    await redis.set(name=f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}", value="refresh-token")


async def _session_gone(redis: Redis, session_id: str) -> bool:
    return await redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}") == 0


# ── 角色侧 ────────────────────────────────────────────────────────────────


async def test_role_set_permission_invalidates_that_roles_users(monkeypatch, mock_redis: Redis) -> None:
    """角色权限设置 → 该角色的用户会话失效，别人的不动。"""
    import app.modules.system.role.service as mod

    await _put_session(mock_redis, user_id=7, session_id="s7")
    await _put_session(mock_redis, user_id=9, session_id="s9")

    class FakeRoleCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            # 该角色下有一个顾问（user_id=7），另有一个超管（不该被踢）
            return [
                SimpleNamespace(
                    id=3,
                    menus=[],
                    depts=[],
                    users=[
                        SimpleNamespace(id=7, is_superuser=False),
                        SimpleNamespace(id=8, is_superuser=True),
                    ],
                )
            ]

        async def set(self, **kw):
            return None

        async def set_role_menus_crud(self, **kw):
            return None

        async def set_role_depts_crud(self, **kw):
            return None

    class FakeMenuCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return [SimpleNamespace(id=1)]

    class FakeDeptCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return []

    monkeypatch.setattr(mod, "RoleCRUD", FakeRoleCRUD)
    monkeypatch.setattr(mod, "MenuCRUD", FakeMenuCRUD)
    monkeypatch.setattr(mod, "DeptCRUD", FakeDeptCRUD)

    svc = mod.RoleService.__new__(mod.RoleService)
    svc.auth = object()
    svc.db = object()
    await svc.set_permission(
        RolePermissionSettingSchema(role_ids=[3], menu_ids=[1], data_scope=1),
        redis=mock_redis,
    )

    assert await _session_gone(mock_redis, "s7") is True
    assert await _session_gone(mock_redis, "s9") is False


async def test_role_set_available_invalidates_that_roles_users(monkeypatch, mock_redis: Redis) -> None:
    """角色被停用 → 该角色下的用户会话失效（停用后角色权限不再生效）。"""
    import app.modules.system.role.service as mod

    await _put_session(mock_redis, user_id=7, session_id="s7")

    class FakeRoleCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return [SimpleNamespace(id=3, users=[SimpleNamespace(id=7, is_superuser=False)])]

        async def set(self, **kw):
            return None

    monkeypatch.setattr(mod, "RoleCRUD", FakeRoleCRUD)

    svc = mod.RoleService.__new__(mod.RoleService)
    svc.auth = object()
    svc.db = object()
    await svc.set_available(BatchSetAvailable(ids=[3], status=1), redis=mock_redis)

    assert await _session_gone(mock_redis, "s7") is True


# ── 用户侧 ────────────────────────────────────────────────────────────────


async def test_user_set_available_invalidates_that_user(monkeypatch, mock_redis: Redis) -> None:
    """用户被停用 → 其在线会话失效（停用状态此前只存在于快照里，停用后仍可用）。"""
    import app.modules.system.user.service as mod

    await _put_session(mock_redis, user_id=7, session_id="s7")
    await _put_session(mock_redis, user_id=9, session_id="s9")

    class FakeUserCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return [SimpleNamespace(id=7, is_superuser=False)]

        async def set(self, **kw):
            return None

    monkeypatch.setattr(mod, "UserCRUD", FakeUserCRUD)

    svc = mod.UserService.__new__(mod.UserService)
    svc.auth = object()
    svc.db = object()
    await svc.set_available(BatchSetAvailable(ids=[7], status=1), redis=mock_redis)

    assert await _session_gone(mock_redis, "s7") is True
    assert await _session_gone(mock_redis, "s9") is False


async def test_user_update_with_new_roles_invalidates_session(monkeypatch, mock_redis: Redis) -> None:
    """改用户角色 → 该用户会话失效（权限变了）。"""
    import app.modules.system.user.service as mod

    await _put_session(mock_redis, user_id=7, session_id="s7")

    class FakeUserCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get(self, **kw):
            return None

        async def get_list(self, **kw):
            return [SimpleNamespace(id=7, roles=[SimpleNamespace(id=3)])]

        async def update(self, **kw):
            return None

        async def set_user_roles(self, **kw):
            return None

        async def set_user_positions(self, **kw):
            return None

    class FakeRoleCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return [SimpleNamespace(id=4, status=0)]

    class FakePositionCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return []

    monkeypatch.setattr(mod, "UserCRUD", FakeUserCRUD)
    monkeypatch.setattr(mod, "RoleCRUD", FakeRoleCRUD)
    monkeypatch.setattr(mod, "PositionCRUD", FakePositionCRUD)

    svc = mod.UserService.__new__(mod.UserService)
    svc.auth = object()
    svc.db = object()

    async def detail(id: int):
        return "ok"

    svc.detail = detail
    await svc.update(7, UserUpdateSchema(role_ids=[4]), redis=mock_redis)

    assert await _session_gone(mock_redis, "s7") is True


async def test_user_update_without_role_ids_keeps_roles_and_session(monkeypatch, mock_redis: Redis) -> None:
    """部分更新（没传 role_ids）→ **保留原角色**，且不该把用户踢下线。

    守住两件事：
    ① 既有缺陷：``_set_user_roles(clear_when_empty=True)`` 无条件调用 →
       只改 description 也会把用户角色清空（实测 role_ids 由 [3] 变 []）；
    ② A14 的连带风险：若按「角色被清空」判定权限变更，就会把每次改资料的用户踢下线。
    """
    import app.modules.system.user.service as mod

    await _put_session(mock_redis, user_id=7, session_id="s7")

    cleared: list[object] = []

    class FakeUserCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get(self, **kw):
            return None

        async def get_list(self, **kw):
            return [SimpleNamespace(id=7, roles=[SimpleNamespace(id=3)])]

        async def update(self, **kw):
            return None

        async def set_user_roles(self, user_objs=None, role_objs=None):
            cleared.append(role_objs)

        async def set_user_positions(self, **kw):
            return None

    class FakeRoleCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return [SimpleNamespace(id=3, status=0)]

    class FakePositionCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_list(self, **kw):
            return []

    monkeypatch.setattr(mod, "UserCRUD", FakeUserCRUD)
    monkeypatch.setattr(mod, "RoleCRUD", FakeRoleCRUD)
    monkeypatch.setattr(mod, "PositionCRUD", FakePositionCRUD)

    svc = mod.UserService.__new__(mod.UserService)
    svc.auth = object()
    svc.db = object()

    async def detail(id: int):
        return "ok"

    svc.detail = detail
    await svc.update(7, UserUpdateSchema(description="只改备注"), redis=mock_redis)

    assert cleared == [], "没传 role_ids 时不许动角色关联"
    assert await _session_gone(mock_redis, "s7") is False, "角色没变就不该踢会话"


# ── 菜单侧 ────────────────────────────────────────────────────────────────


async def test_menu_update_permission_change_invalidates_role_users(monkeypatch, mock_redis: Redis) -> None:
    """菜单权限串改了 → 持有该菜单的角色下的用户会话失效（快照里还留着旧串）。"""
    import app.modules.system.menu.service as mod

    await _put_session(mock_redis, user_id=7, session_id="s7")
    await _put_session(mock_redis, user_id=9, session_id="s9")

    class FakeMenuCRUD:
        def __init__(self, *a, **kw) -> None: ...

        async def get_or_404(self, **kw):
            return {"id": 5, "name": "按钮", "type": 3, "order": 1, "permission": "old:perm"}

        async def get(self, **kw):
            return None

        async def update(self, **kw):
            return {"id": 5, "name": "按钮", "type": 3, "order": 1, "permission": "new:perm"}

        async def get_list(self, **kw):
            # 该菜单被一个角色持有，那个角色下有一个顾问（user_id=7）
            return [
                SimpleNamespace(
                    id=5,
                    roles=[SimpleNamespace(users=[SimpleNamespace(id=7, is_superuser=False)])],
                )
            ]

    monkeypatch.setattr(mod, "MenuCRUD", FakeMenuCRUD)

    svc = mod.MenuService.__new__(mod.MenuService)
    svc.auth = object()
    svc.db = object()
    await svc.update(5, MenuUpdateSchema(permission="new:perm"), redis=mock_redis)

    assert await _session_gone(mock_redis, "s7") is True
    assert await _session_gone(mock_redis, "s9") is False
