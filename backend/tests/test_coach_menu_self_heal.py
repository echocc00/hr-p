"""coach 目录节点「自愈」回归守护（修复轮 2 · 新增项）。

``initialize.py`` 的 ``__init_coach_menus`` 对**已存在**的 coach 目录节点做自愈补正：
补齐 ``redirect``、纠正 ``hidden``。这条分支的价值恰恰是「已经跑过旧版本注入的库
能被自动补正」—— 而它最容易被后续改动无意删掉（变异 H：摘掉 else 分支 → 全绿）。

本测试直接污染 ``sys_menu`` 里的 coach 目录节点（模拟旧版本注入过的库），
再触发一次幂等的 coach 菜单注入，断言节点被自动补正回合规状态。

说明：这里直接调用 ``InitializeData._InitializeData__init_coach_menus``（与底座
``tests/test_initialize_data_unit.py`` 同一惯例），而不是走完整的 ``init_db()`` ——
后者会跑 alembic 并复用 app 引擎的连接池，而该连接池绑在 TestClient lifespan 的
事件循环上，在 pytest-asyncio 的循环里调用会抛「attached to a different loop」。
被守护的自愈分支完整落在 ``__init_coach_menus`` 内，触发点选在它本身不影响守护效力。
"""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.scripts.initialize import InitializeData

CATALOG_ROUTE_NAME = "Coach"
EXPECTED_REDIRECT = "/coach"


async def test_coach_catalog_node_is_self_healed(test_client) -> None:
    """被污染的 coach 目录节点在一次幂等注入后被自动补正。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            # ① 污染：模拟「跑过旧版本注入」的库 —— 目录节点缺 redirect 且未隐藏
            await db.execute(
                update(MenuModel)
                .where(MenuModel.route_name == CATALOG_ROUTE_NAME)
                .values(redirect=None, hidden=False)
            )
            await db.commit()

            polluted = await db.scalar(select(MenuModel).where(MenuModel.route_name == CATALOG_ROUTE_NAME))
            assert polluted is not None, "coach 目录节点应存在"
            assert not (polluted.redirect and str(polluted.redirect).strip()), "前置条件：节点应处于缺 redirect 的污染态"
            assert bool(polluted.hidden) is False, "前置条件：节点应处于未隐藏的污染态"

            # ② 触发一次幂等的 coach 菜单注入（含自愈补正）
            await InitializeData()._InitializeData__init_coach_menus(db)
            await db.commit()

            # ③ 断言被自动补正
            healed = await db.scalar(select(MenuModel).where(MenuModel.route_name == CATALOG_ROUTE_NAME))
            assert healed is not None, "coach 目录节点应存在"
            assert healed.redirect == EXPECTED_REDIRECT, "自愈应补齐 redirect（底座校验器对 type=1 硬要求）"
            assert bool(healed.hidden) is True, "自愈应纠正 hidden（前端页面未交付，避免白屏路由）"
    finally:
        # 兜底复原：不让本用例的污染态泄漏给后续用例（不依赖被测代码）
        async with session_factory() as db:
            await db.execute(
                update(MenuModel)
                .where(MenuModel.route_name == CATALOG_ROUTE_NAME)
                .values(redirect=EXPECTED_REDIRECT, hidden=True)
            )
            await db.commit()
        await engine.dispose()
