"""顾问角色的 coach 授权守护（Task 6）。

**背景（实测踩过的坑）**：顾问登录后「我的工作台」打得开，但：

- 只授**页面**菜单 → 侧边栏只有「我的工作台」一个页面，
  案件列表/诊断工作台/案件详情都看不见 → **能看不能干**；
- 只授**按钮**权限串 → 页面进去了，但建案件/传简历/跑诊断/记反馈全 403
  （``code=10403``「无权限操作」）。

⇒ 顾问必须**同时**拿到：工作页菜单 + 非管理员按钮权限。

本文件把这条钉死：

1. 顾问角色必须能打开**工作页**（案件列表 / 诊断工作台 / 案件详情 / 我的工作台）；
2. 顾问角色必须持有**写操作**按钮权限（建档 / 传简历 / 跑诊断 / 审漏洞 / 录反馈 /
   录沟通 / 改档案 / 流转阶段）；
3. 顾问角色**不得**拿到管理员专属权限（删案件 / 方法论发布 / 版本对比 / 候选查询）。
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleModel, RoleMenusModel

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

# 顾问必须能打开的**工作页**（菜单 title）
CONSULTANT_PAGES: tuple[str, ...] = ("案件列表", "诊断工作台", "案件详情", "我的工作台")

# 顾问必须持有的**写操作**权限串
CONSULTANT_WRITE_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:query",
    "module_coach:case:detail",
    "module_coach:case:create",
    "module_coach:case:update",
    "module_coach:case:patch",
    "module_coach:resume:query",
    "module_coach:resume:detail",
    "module_coach:resume:create",
    "module_coach:diagnosis:run",
    "module_coach:diagnosis:detail",
    "module_coach:diagnosis:patch",
    "module_coach:feedback:create",
)

# 顾问**不得**持有的管理员专属权限串
ADMIN_ONLY_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:delete",
    "module_coach:rubric:publish",
    "module_coach:rubric:diff",
    "module_coach:feedback:query",
)


async def _consultant_menus() -> tuple[set[str], set[str]]:
    """读顾问角色的 coach 授权现状。

    返回:
    - tuple[set[str], set[str]]: ``(页面 title 集合, 权限串集合)``。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            role = await db.scalar(select(RoleModel).where(RoleModel.code == "USER"))
            assert role is not None, "测试前提：USER 角色应存在"
            rows = (
                await db.execute(
                    select(MenuModel)
                    .join(RoleMenusModel, RoleMenusModel.menu_id == MenuModel.id)
                    .where(RoleMenusModel.role_id == role.id)
                )
            ).scalars().all()
            titles = {str(row.title or "") for row in rows}
            permissions = {str(row.permission) for row in rows if row.permission}
            return titles, permissions
    finally:
        await engine.dispose()


async def test_consultant_role_has_the_working_pages(test_client) -> None:
    """顾问角色必须能打开工作页（否则侧边栏只有一个页面 → 能看不能干）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    titles, _ = await _consultant_menus()
    for page in CONSULTANT_PAGES:
        assert page in titles, f"顾问角色缺页面菜单「{page}」→ 顾问进不去这个页面"


async def test_consultant_role_has_write_permissions(test_client) -> None:
    """顾问角色必须持有写操作权限串（否则点任何写操作都是 403）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    _, permissions = await _consultant_menus()
    for permission in CONSULTANT_WRITE_PERMISSIONS:
        assert permission in permissions, f"顾问角色缺权限串「{permission}」→ 对应写操作会 403"


async def test_consultant_role_has_no_admin_only_permissions(test_client) -> None:
    """顾问角色**不得**持有管理员专属权限（删案件 / 发布方法论 / 候选查询）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    _, permissions = await _consultant_menus()
    for permission in ADMIN_ONLY_PERMISSIONS:
        assert permission not in permissions, f"顾问角色不该持有管理员权限「{permission}」"
