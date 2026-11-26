"""coach 模块菜单注入回归测试（修复轮 1 · C-1 / I-3；Task 6 修订）。

守护三件事：

1. **注入的 coach 目录节点必须能被底座菜单树消化** —— 底座校验器
   （``app/core/validator.py``）硬要求 type=1（目录）必须填 ``redirect``，
   缺失时 ``MenuService.tree()`` 会抛「目录类型必须填写重定向地址」，
   底座菜单树接口 500（修复轮 1 的 C-1 回归）。
2. **该目录节点 hidden=False** —— Task 6 交付了 4 个 type=2 子页面后（Task 3 又加了
   「我的工作台」，共 6 个），目录必须可见，否则整个子树在侧边栏不可见（页面永远点不出来）。
   hidden 只影响前端渲染，后端 ``_load_menus`` 不过滤 hidden，type=3 的权限串照常下发。
3. **coach 的权限串齐备且已授权给管理员角色**，且 6 个 type=2 页面菜单也已授权
   （非超管顾问只看得见被授予角色的菜单）。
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

# coach 的 type=2 页面菜单（route_name 全局唯一，判重键用它）。
# component_path 必须与前端 src/views/{component_path}.vue 严格对应 ——
# 前端 route-loader 就是靠它匹配组件，路径对不上侧边栏点开是「找不到组件」。
# Task 1 · 修复轮 1 · D-2：加了「案件详情」—— 动态路由完全由后端菜单驱动，
# 没有这条菜单 → 视图文件存在也挂不上路由 → 页面在真实应用里打不开。
COACH_PAGE_ROUTE_NAMES: tuple[str, ...] = (
    "CoachCase",
    "CoachDiagnosis",
    "CoachCandidate",
    "CoachRubric",
    "CoachCaseDetail",
    # Task 3：「我的工作台」—— 员工（普通顾问）的落地页。
    # order=0 → 排在「案件列表」前 → 它是 coach 目录的**第一个子页面**，
    # 目录的 redirect 因此指向它（见下方 redirect 断言）。
    "CoachWorkbench",
)

COACH_PAGE_COMPONENT_PATHS: dict[str, str] = {
    "CoachCase": "module_coach/case/index",
    "CoachDiagnosis": "module_coach/diagnosis/index",
    "CoachCandidate": "module_coach/candidate/index",
    "CoachRubric": "module_coach/rubric/index",
    "CoachCaseDetail": "module_coach/case/detail",
    "CoachWorkbench": "module_coach/workbench/index",
}

# 页面菜单的可见性：详情页 hidden=True（不该占侧边栏的位置，靠案件列表页跳转进入；
# hidden 只影响前端渲染，不影响路由注册，也不影响后端权限下发）。
COACH_PAGE_HIDDEN: dict[str, bool] = {
    "CoachCase": False,
    "CoachDiagnosis": False,
    "CoachCandidate": False,
    "CoachRubric": False,
    "CoachCaseDetail": True,
    "CoachWorkbench": False,
}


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
        # Task 6：前端页面已交付（Task 3 起共 6 个 type=2 子页面）→ 目录必须可见，
        # 否则整个子树在侧边栏不可见，页面永远点不出来。
        assert coach.get("hidden") is False, "coach 目录节点必须可见（前端页面已交付）"
        assert coach.get("type") == 1
        # 目录自身不是可渲染页面（component_path=None），redirect 必须指向第一个子页面
        # Task 3：「我的工作台」order=0 → 成为第一个子页面 → redirect 随之指向它
        assert str(coach.get("redirect")).strip() == "/coach/workbench", "coach 目录的 redirect 应指向第一个子页面"

        # 6 个 type=2 子节点必须真的出现在菜单树里（页面出不出来全看这一步）
        children = [c for c in (coach.get("children") or []) if c.get("type") == 2]
        by_route_name = {c.get("route_name"): c for c in children}
        for route_name, component_path in COACH_PAGE_COMPONENT_PATHS.items():
            node = by_route_name.get(route_name)
            assert node is not None, f"coach 目录下应存在 type=2 页面菜单 {route_name}"
            assert str(node.get("component_path") or "").strip() == component_path, (
                f"{route_name} 的 component_path 应为 {component_path}（前端 route-loader 按它匹配组件）"
            )
            assert str(node.get("route_path") or "").strip(), f"{route_name} 应有相对 route_path"
            assert node.get("hidden") is COACH_PAGE_HIDDEN[route_name], (
                f"{route_name} 页面菜单的 hidden 应为 {COACH_PAGE_HIDDEN[route_name]}"
            )


async def test_coach_permissions_granted_to_admin_roles(test_client) -> None:
    """coach 的 type=3 权限串齐备，并授权给管理员角色（hidden 不影响下发）。

    Task 6 补充：type=2 页面行沿用与 type=3 按钮**同名**的 permission 串
    （底座范式，底座种子有 17 组同名）→ 按 permission 查会把页面行一起捞出来，
    故按 permission 的查询必须加 ``type == 3`` 过滤；页面行的授权另起一条断言。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成 init_db 与菜单注入）。
    """
    async with _db() as db:
        menus = (
            await db.execute(
                select(MenuModel).where(
                    MenuModel.permission.in_(list(COACH_PERMISSIONS)),
                    MenuModel.type == 3,
                )
            )
        ).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(COACH_PERMISSIONS), f"coach 权限串缺失: {sorted(set(COACH_PERMISSIONS) - found)}"
        assert all(menu.type == 3 for menu in menus), "coach 权限串应注册为 type=3 按钮节点"
        assert all(menu.parent_id is not None for menu in menus), "coach 权限串应挂在 coach 目录下"

        # 6 个 type=2 页面菜单也要存在，且 component_path 与前端视图文件对应
        pages = (
            await db.execute(select(MenuModel).where(MenuModel.route_name.in_(list(COACH_PAGE_ROUTE_NAMES))))
        ).scalars().all()
        pages_by_route_name = {page.route_name: page for page in pages}
        assert set(pages_by_route_name) == set(COACH_PAGE_ROUTE_NAMES), (
            f"coach 页面菜单缺失: {sorted(set(COACH_PAGE_ROUTE_NAMES) - set(pages_by_route_name))}"
        )
        for route_name, component_path in COACH_PAGE_COMPONENT_PATHS.items():
            page = pages_by_route_name[route_name]
            assert page.type == 2, f"{route_name} 应注册为 type=2 页面菜单"
            assert page.component_path == component_path, f"{route_name} 的 component_path 应为 {component_path}"
            assert page.parent_id is not None, f"{route_name} 应挂在 coach 目录下"
            assert bool(page.hidden) is COACH_PAGE_HIDDEN[route_name], (
                f"{route_name} 页面菜单的 hidden 应为 {COACH_PAGE_HIDDEN[route_name]}"
            )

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
            # 页面菜单没授权 → 非超管顾问看不到页面（这是测试发现不了的，必须钉住）
            missing_pages = {page.id for page in pages} - owned
            assert not missing_pages, f"角色 {role.code} 缺少 coach 页面菜单: {sorted(missing_pages)}"
