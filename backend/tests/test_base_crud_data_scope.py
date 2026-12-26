"""CRUDBase 批量写操作必须应用 data_scope（CVE-2026-160027 / 上游 #584）。

背景：FastapiAdmin 读路径 ``_build_conditions`` 应用了 Permission 数据范围条件，
写路径 ``delete / clear / set`` 未应用 —— 即 < 3.5.3 的授权绕过
（GHSA-9cxh-jfxq-pc39，CVSS 4.0 7.1）。本文件在 SQLite 上实测行为：

- self 范围用户：不能删除/批量更新/清空他人记录；本人记录仍可操作；
- 超管：不受数据范围限制；
- data_scope=全部（非超管）：不受限制。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.base_schema import AuthSchema
from app.core.permission import Permission
from app.modules.system.ticket.crud import TicketCRUD
from app.modules.system.ticket.model import TicketModel


def _auth(user_id: int, *, superuser: bool = False) -> AuthSchema:
    return AuthSchema.model_validate(
        {"user": {"id": user_id, "username": f"u{user_id}", "is_superuser": superuser}}
    )


@pytest.fixture
async def db(tmp_path) -> AsyncIterator[AsyncSession]:
    """独立 SQLite 库，只建工单表（无需完整 app 布局）。"""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'data_scope.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(TicketModel.__table__.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def _scope(monkeypatch: pytest.MonkeyPatch, scope: int) -> None:
    """把角色数据范围固定为 scope（跳过角色表查询）。"""

    async def _load(self) -> set[int]:
        return {scope}

    monkeypatch.setattr(Permission, "_load_user_data_scopes", _load)


async def _seed(session: AsyncSession, owner_id: int, *, deleted: bool = False) -> int:
    row = TicketModel(title=f"t-{owner_id}-{deleted}", created_id=owner_id)
    if deleted:
        row.is_deleted = True
    session.add(row)
    await session.commit()
    return row.id


async def _rows(session: AsyncSession, ids: list[int]) -> dict[int, tuple]:
    result = await session.execute(
        select(TicketModel.id, TicketModel.is_deleted, TicketModel.status, TicketModel.deleted_id).where(
            TicketModel.id.in_(ids)
        )
    )
    return {row[0]: tuple(row) for row in result.all()}


async def test_delete_only_touches_own_rows_for_self_scope(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _scope(monkeypatch, Permission.DATA_SCOPE_SELF)
    mine = await _seed(db, 1)
    other = await _seed(db, 2)

    await TicketCRUD(_auth(1), db).delete(ids=[mine, other])
    await db.commit()

    rows = await _rows(db, [mine, other])
    assert rows[mine][1] is True, "本人记录应被软删"
    assert rows[other][1] is False, "self 范围用户不应能删除他人记录"


async def test_set_only_touches_own_rows_for_self_scope(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _scope(monkeypatch, Permission.DATA_SCOPE_SELF)
    mine = await _seed(db, 1)
    other = await _seed(db, 2)

    await TicketCRUD(_auth(1), db).set(ids=[mine, other], status=2)
    await db.commit()

    rows = await _rows(db, [mine, other])
    assert rows[mine][2] == 2, "本人记录应被批量更新"
    assert rows[other][2] == 0, "批量更新不能越过数据范围"


async def test_clear_only_touches_own_deleted_rows_for_self_scope(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _scope(monkeypatch, Permission.DATA_SCOPE_SELF)
    mine = await _seed(db, 1, deleted=True)
    other = await _seed(db, 2, deleted=True)

    await TicketCRUD(_auth(1), db).clear()
    await db.commit()

    rows = await _rows(db, [mine, other])
    assert rows[mine][3] == 1, "本人已删记录应被回收站清空（记录 deleted_id）"
    assert rows[other][3] is None, "回收站清空不能越过数据范围"


async def test_superuser_delete_crosses_owner_boundary(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    _scope(monkeypatch, Permission.DATA_SCOPE_SELF)
    other = await _seed(db, 2)

    await TicketCRUD(_auth(99, superuser=True), db).delete(ids=[other])
    await db.commit()

    rows = await _rows(db, [other])
    assert rows[other][1] is True, "超管应能跨归属删除"


async def test_all_scope_user_delete_crosses_owner_boundary(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _scope(monkeypatch, Permission.DATA_SCOPE_ALL)
    other = await _seed(db, 2)

    await TicketCRUD(_auth(99), db).delete(ids=[other])
    await db.commit()

    rows = await _rows(db, [other])
    assert rows[other][1] is True, "data_scope=全部 的用户不受归属限制"
