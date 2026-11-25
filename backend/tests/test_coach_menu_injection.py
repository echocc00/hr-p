"""coach 模块菜单注入回归测试（修复轮 1 · C-1 / I-3）。

守护两件事：

1. **注入的 coach 目录节点必须能被底座菜单树消化** —— 底座校验器
   （``app/core/validator.py``）硬要求 type=1（目录）必须填 ``redirect``，
   缺失时 ``MenuService.tree()`` 会抛「目录类型必须填写重定向地址」，
   底座菜单树接口 500（修复轮 1 的 C-1 回归）。
2. **该目录节点 hidden=True** —— 前端页面要到后续 Task 才交付；不隐藏的话
   它会在侧边栏渲染成指向空组件的可点击叶子项（白屏）。hidden 只影响前端渲染，
   后端 ``_load_menus`` 不过滤 hidden，type=3 的权限串照常下发。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.menu.service import MenuService
from app.modules.system.role.model import RoleMenusModel, RoleModel

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

COACH_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:query",
    "module_coach:case:detail",
    "module_coach:case:create",
    "module_coach:case:update",
    "module_coach:case:delete",
    "module_coach:case:patch",
    "module_coach:resume:query",
    "module_coach:resume:detail",
    "module_coach:resume:create",
    "module_coach:diagnosis:run",
    "module_coach:diagnosis:detail",
    "module_coach:diagnosis:patch",
    "module_coach:feedback:create",
    "module_coach:feedback:query",
)


@asynccontextmanager
async def _db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()


def _find_node(nodes: list[dict[str, Any]], route_name: str) -> dict[str, Any] | None:
    """在菜单树里按 route_name 递归查找节点。

    参数:
    - nodes (list[dict[str, Any]]): 菜单树节点列表。
    - route_name (str): 目标路由名称。

    返回:
    - dict[str, Any] | None: 命中的节点；未命中返回 None。
    """
    for node in nodes:
        if node.get("route_name") == route_name:
            return node
        found = _find_node(node.get("children") or [], route_name)
        if found is not None:
            return found
    return None


async def test_menu_tree_survives_coach_injection(test_client) -> None:
    """init_db 之后菜单树不抛异常，且 coach 目录节点字段合规。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成 init_db 与菜单注入）。
    """
    auth = SimpleNamespace(user=SimpleNamespace(id=0))
    async with _db() as db:
        service = MenuService(auth, db)
        # 回归轮 1 C-1：此处曾抛 CustomException("目录类型必须填写重定向地址")
        tree = await service.tree()

        coach = _find_node(tree, "Coach")
        assert coach is not None, "菜单树里应能找到 coach 目录节点"
        assert str(coach.get("redirect") or "").strip(), "coach 目录节点必须有 redirect（底座校验器硬要求）"
        assert coach.get("hidden") is True, "coach 目录节点必须 hidden（前端页面未交付，避免白屏路由）"
        assert coach.get("type") == 1


async def test_coach_permissions_granted_to_admin_roles(test_client) -> None:
    """coach 的 type=3 权限串齐备，并授权给管理员角色（hidden 不影响下发）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成 init_db 与菜单注入）。
    """
    async with _db() as db:
        menus = (
            await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(COACH_PERMISSIONS))))
        ).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(COACH_PERMISSIONS), f"coach 权限串缺失: {sorted(set(COACH_PERMISSIONS) - found)}"
        assert all(menu.type == 3 for menu in menus), "coach 权限串应注册为 type=3 按钮节点"
        assert all(menu.parent_id is not None for menu in menus), "coach 权限串应挂在 coach 目录下"

        admin_roles = (
            await db.execute(select(RoleModel).where(RoleModel.code.in_(["SUPER_ADMIN", "ADMIN"])))
        ).scalars().all()
        assert admin_roles, "应存在管理员角色"
        for role in admin_roles:
            owned = set(
                (
                    await db.execute(select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id == role.id))
                ).scalars().all()
            )
            missing = {menu.id for menu in menus} - owned
            assert not missing, f"角色 {role.code} 缺少 coach 权限菜单: {sorted(missing)}"
