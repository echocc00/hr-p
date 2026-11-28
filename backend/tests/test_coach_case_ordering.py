"""案件列表的**默认排序** —— 最新创建在前。

问题（实测）：底座 ``PaginationQueryParam.order_by`` 的校验器把 ``None`` 规整成
``[{"id": "asc"}]``（``app/core/base_schema.py:151-152``），而 coach 案件 controller
把它原样下传 → **覆盖掉**了 ``CaseService.page`` 自己的默认 → 案件列表**永远按 id
升序**，新建的案件全沉到最后一页（与工作台「最近更新在前」的口径也不一致 ——
工作台那条是 T7 修过的）。

修法（**零底座改动**）：

1. 服务层默认改成 ``[{"created_time": "desc"}, {"id": "desc"}]``（最新创建在前）；
2. coach 侧改用 ``CasePaginationQueryParam``（继承底座，**只**把「``None``」的含义
   改成「保持 None」）→ 客户端**没传**排序 → 走服务层默认；**显式传了** → 照它的来。

守护四条：

1. 默认排序 = **最新创建在前**（``created_time`` 降序，``id`` 降序兜底同刻）；
2. 客户端**显式**传了 ``order_by`` → **照它的来**（默认不得覆盖显式意图）；
3. 「没传」与「显式传」的**分界**本身（分界错了，上面两条会一起失效）；
4. **底座行为不变**（别的端点仍吃 ``[{"id": "asc"}]`` 默认 —— 本轮不碰底座）。

不登录、不起 HTTP —— 门禁 A 是快速门禁，而**任何一次真实登录**都会触发 SQLite 上
``sys_operation_log`` 的写锁挂起（D8，单次约 30s）。
HTTP 层的同一份契约在 ``test_coach_case_api.py``（PG 集成）里守着。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema, PaginationQueryParam
from app.modules.system.user.model import UserModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.schema import CasePaginationQueryParam
from app.plugin.module_coach.case.service import CaseService

# 页大小给足：库里可能有上百个案件（PG 集成库），要保证造出来的两条都在这一页里
PAGE_SIZE = 500


@asynccontextmanager
async def _db() -> AsyncIterator[AsyncSession]:
    """自开一个数据库会话（与应用引擎的连接池隔离）。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()


def _admin_auth(admin_id: int) -> AuthSchema:
    """构造超管的认证上下文（超管不受案件 data_scope 限制）。

    参数:
    - admin_id (int): 管理员用户 ID。

    返回:
    - AuthSchema: 认证上下文。
    """
    return AuthSchema(
        user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True)
    )


async def _admin_id() -> int:
    """取库里 admin 的用户 ID（种子已就绪）。

    返回:
    - int: admin 的用户 ID。
    """
    async with _db() as db:
        return int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one())


async def _insert_case(name: str, created_time: datetime) -> int:
    """插入一个案件（**显式指定创建时间**，用来固定排序口径），返回它的 ID。

    参数:
    - name (str): 案件名。
    - created_time (datetime): 创建时间。

    返回:
    - int: 新建案件的 ID。
    """
    async with _db() as db:
        case = CoachCaseModel(
            name=name,
            stage=0,
            created_time=created_time,
            updated_time=created_time,
            created_id=1,
            owner_id=1,
        )
        db.add(case)
        await db.commit()
        return int(case.id)


async def _delete_cases(case_ids: list[int]) -> None:
    """删除本文件造出来的案件（保持测试库干净）。

    参数:
    - case_ids (list[int]): 待删除的案件 ID 列表。
    """
    if not case_ids:
        return
    async with _db() as db:
        await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id.in_(case_ids)))
        await db.commit()


async def _page_ids(admin_id: int, order_by: list[dict[str, str]] | None = None) -> list[int]:
    """调服务层取案件列表，返回案件 ID 列表。

    参数:
    - admin_id (int): 管理员用户 ID。
    - order_by (list[dict[str, str]] | None): 排序；None = **用服务层默认**。

    返回:
    - list[int]: 案件 ID 列表（按返回顺序）。
    """
    async with _db() as db:
        service = CaseService(_admin_auth(admin_id), db)
        result = await service.page(page_no=1, page_size=PAGE_SIZE, order_by=order_by)
        return [int(item.id) for item in result.items]


def test_case_list_defaults_to_newest_created_first() -> None:
    """默认排序 = **最新创建在前**（新建的案件必须一眼看得见）。

    三条案件**故意把「插入顺序」与「创建时间」错开**：

    - ``排序守护-旧``：创建时间 1 月，**id 最小**；
    - ``排序守护-新``：创建时间 6 月，**id 居中**；
    - ``排序守护-补录``：创建时间 3 月（补录进来的旧案件），**id 最大**。

    只按 ``id`` 降序的实现会把「补录」那条顶到第一位 → 本用例对它有区分力。
    """
    admin_id = asyncio.run(_admin_id())
    older_id = asyncio.run(_insert_case("排序守护-旧", datetime(2026, 1, 1, tzinfo=UTC)))
    newer_id = asyncio.run(_insert_case("排序守护-新", datetime(2026, 6, 1, tzinfo=UTC)))
    backdated_id = asyncio.run(_insert_case("排序守护-补录", datetime(2026, 3, 1, tzinfo=UTC)))
    try:
        ids = asyncio.run(_page_ids(admin_id))
        assert {older_id, newer_id, backdated_id} <= set(ids), "造出来的三条必须都在这一页里（否则断言无效）"
        assert ids.index(newer_id) < ids.index(backdated_id) < ids.index(older_id), (
            "默认必须按**创建时间**降序（最新创建在前）—— "
            "只按 id 降序会把补录进来的旧案件顶到第一位"
        )
    finally:
        asyncio.run(_delete_cases([older_id, newer_id, backdated_id]))


def test_case_list_honours_explicit_order_by() -> None:
    """客户端**显式**传了 ``order_by`` → 照它的来（默认不得覆盖显式意图）。"""
    admin_id = asyncio.run(_admin_id())
    older_id = asyncio.run(_insert_case("排序守护-显式旧", datetime(2026, 1, 1, tzinfo=UTC)))
    newer_id = asyncio.run(_insert_case("排序守护-显式新", datetime(2026, 6, 1, tzinfo=UTC)))
    backdated_id = asyncio.run(_insert_case("排序守护-显式补录", datetime(2026, 3, 1, tzinfo=UTC)))
    try:
        ids = asyncio.run(_page_ids(admin_id, [{"id": "asc"}]))
        assert {older_id, newer_id, backdated_id} <= set(ids)
        assert ids.index(older_id) < ids.index(newer_id) < ids.index(backdated_id), (
            "显式指定的 id 升序必须被尊重 —— 默认不得覆盖客户端的显式意图"
        )
    finally:
        asyncio.run(_delete_cases([older_id, newer_id, backdated_id]))


def test_case_pagination_keeps_absent_order_by_as_none() -> None:
    """「客户端没传」与「客户端显式传」的**分界** —— 没传就保持 ``None``。

    底座把 ``None`` 规整成 ``[{"id": "asc"}]``（全站统一默认）；案件列表若照抄，
    那个 asc 就会**盖掉**服务层的业务默认 → 列表永远按 id 升序（实测缺陷）。

    ⚠️ FastAPI 在 ``Depends()`` 下**总是**把 ``order_by`` 显式传进模型（哪怕值是
    None）→ 所以这里**必须显式传 None** 来验，才验得到真实路径。
    """
    assert PaginationQueryParam(order_by=None).order_by == [{"id": "asc"}], (
        "底座行为变了 → 别的端点的默认排序会跟着变（本轮不碰底座）"
    )
    assert CasePaginationQueryParam(order_by=None).order_by is None, (
        "客户端没传 order_by → 必须保持 None，才能走服务层默认「最新创建在前」"
    )


def test_case_pagination_parses_explicit_order_by_like_base() -> None:
    """客户端**显式传了** → 与底座一致地解析；非法值照样报错（行为不打折）。"""
    assert CasePaginationQueryParam(order_by='[{"id":"asc"}]').order_by == [{"id": "asc"}]
    assert CasePaginationQueryParam(order_by=[{"created_time": "desc"}]).order_by == [{"created_time": "desc"}]
    for bad in ("not-json", "{}", 1):
        with pytest.raises(ValidationError):
            CasePaginationQueryParam(order_by=bad)
