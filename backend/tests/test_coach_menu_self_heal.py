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
# Task 6（裁决 K）：目录的 redirect 指向第一个子页面，且前端页面已交付 → 目录不再隐藏。
# 本用例守护的是「自愈会把目录补正回 catalog 的规范值」，规范值本身在 Task 6 变了，
# 故这里跟着改 —— 断言要表达的是「补正回规范值」，不是「补正回旧值」。
# Task 3：「我的工作台」order=0 → 成为第一个子页面 → 规范值随之改为 /coach/workbench
# （员工往往只被授予这一页 → redirect 若还指着 /coach/case，点目录就是空白页）。
EXPECTED_REDIRECT = "/coach/workbench"
EXPECTED_HIDDEN = False


async def _pollute_catalog_node(session_factory) -> None:
    """把 coach 目录节点改成「旧版本注入过」的污染态（缺 redirect 且 hidden 取值反了）。

    参数:
    - session_factory: 异步会话工厂。
    """
    async with session_factory() as db:
        await db.execute(
            update(MenuModel)
            .where(MenuModel.route_name == CATALOG_ROUTE_NAME)
            .values(redirect=None, hidden=not EXPECTED_HIDDEN)
        )
        await db.commit()


async def _read_catalog_node(session_factory) -> MenuModel | None:
    """读出 coach 目录节点。

    参数:
    - session_factory: 异步会话工厂。

    返回:
    - MenuModel | None: 节点；不存在时返回 None。
    """
    async with session_factory() as db:
        return await db.scalar(select(MenuModel).where(MenuModel.route_name == CATALOG_ROUTE_NAME))


async def test_coach_catalog_node_is_self_healed(test_client) -> None:
    """被污染的 coach 目录节点在一次幂等注入后被自动补正。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            # ① 污染：模拟「跑过旧版本注入」的库 —— 目录节点缺 redirect 且 hidden 取值反了
            await db.execute(
                update(MenuModel)
                .where(MenuModel.route_name == CATALOG_ROUTE_NAME)
                .values(redirect=None, hidden=not EXPECTED_HIDDEN)
            )
            await db.commit()

            polluted = await db.scalar(select(MenuModel).where(MenuModel.route_name == CATALOG_ROUTE_NAME))
            assert polluted is not None, "coach 目录节点应存在"
            assert not (polluted.redirect and str(polluted.redirect).strip()), "前置条件：节点应处于缺 redirect 的污染态"
            assert bool(polluted.hidden) is not EXPECTED_HIDDEN, "前置条件：节点的 hidden 应偏离规范值"

            # ② 触发一次幂等的 coach 菜单注入（含自愈补正）
            await InitializeData()._InitializeData__init_coach_menus(db)
            await db.commit()

            # ③ 断言被自动补正
            healed = await db.scalar(select(MenuModel).where(MenuModel.route_name == CATALOG_ROUTE_NAME))
            assert healed is not None, "coach 目录节点应存在"
            assert healed.redirect == EXPECTED_REDIRECT, "自愈应补齐 redirect（底座校验器对 type=1 硬要求）"
            assert bool(healed.hidden) is EXPECTED_HIDDEN, "自愈应纠正 hidden（前端页面已交付 → 目录可见）"
    finally:
        # 兜底复原：不让本用例的污染态泄漏给后续用例（不依赖被测代码）
        async with session_factory() as db:
            await db.execute(
                update(MenuModel)
                .where(MenuModel.route_name == CATALOG_ROUTE_NAME)
                .values(redirect=EXPECTED_REDIRECT, hidden=EXPECTED_HIDDEN)
            )
            await db.commit()
        await engine.dispose()


async def test_init_db_wires_coach_menu_injection(test_client) -> None:
    """``init_db()`` 的执行路径确实会调用 coach 菜单注入 —— 接线本身被守住。

    上一条用例直接调私有方法 ``__init_coach_menus``，只守住了「自愈分支」；
    ``init_db() → __init_coach_menus`` 这条**接线**此前只被间接暴露
    （靠「全新库里节点是否存在」），接线断了也不报警。本用例直接断言它。

    触发点：``test_client.portal.call(...)`` —— 把真实的 ``init_db()`` 放到
    **TestClient lifespan 的事件循环**里执行。app 引擎的连接池绑在那个循环上，
    在 pytest-asyncio 的循环里直接调 ``init_db()`` 会报
    「attached to a different loop」（PG 口径必现），``portal.call`` 正好绕开。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        portal = getattr(test_client, "portal", None)
        assert portal is not None, "TestClient 应处于 with 块内（portal 可用）"

        # ① 污染
        await _pollute_catalog_node(session_factory)
        polluted = await _read_catalog_node(session_factory)
        assert polluted is not None, "coach 目录节点应存在"
        assert not (polluted.redirect and str(polluted.redirect).strip()), "前置条件：节点应处于缺 redirect 的污染态"

        # ② 走真实的 init_db()（含迁移 + 种子 + coach 菜单注入）
        portal.call(lambda: InitializeData().init_db())

        # ③ 断言：接线通了 → 污染节点被自动补正
        healed = await _read_catalog_node(session_factory)
        assert healed is not None, "coach 目录节点应存在"
        assert healed.redirect == EXPECTED_REDIRECT, "init_db() 应经 coach 菜单注入把污染节点补正回来"
        assert bool(healed.hidden) is EXPECTED_HIDDEN, "init_db() 应经 coach 菜单注入纠正 hidden"
    finally:
        # 兜底复原：不让本用例的污染态泄漏给后续用例（不依赖被测代码）
        async with session_factory() as db:
            await db.execute(
                update(MenuModel)
                .where(MenuModel.route_name == CATALOG_ROUTE_NAME)
                .values(redirect=EXPECTED_REDIRECT, hidden=EXPECTED_HIDDEN)
            )
            await db.commit()
        await engine.dispose()
