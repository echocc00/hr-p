"""候选清单的状态过滤（A1 余项：**已驳回的候选要从清单里消解**）—— 服务层语义。

背景（A1 关了一半的那一半）：
审批端点（Task 7）落地后，候选会流转到「已采纳 / 已驳回」，
但**候选清单仍把它们全列出来** → 同一维度被否得越多、清单越长，
待审的候选被处理过的旧行淹没 —— 清单**永远不消解**。

本文件钉死过滤契约（三条，服务层）：

1. **默认清单不含已驳回** —— A1 收口的那一条；
2. **默认清单仍含已采纳** —— 既有契约（可追溯）：
   ``test_coach_candidate_approval.py::test_approved_candidate_leaves_pending_pool``
   明写「候选清单里应当看得到这条候选（可追溯）」；
   已采纳 ≠ 已否决，它仍是方法论治理的凭据，**不吞**；
3. **过滤可显式切换**（pending / adopted / rejected / all）—— 不吞信息：
   已驳回的候选**查得到**，只是不再占默认清单。

**为什么放在服务层而不是 HTTP 层**：
HTTP 层的同一份契约在 ``test_coach_candidate_approval.py``（PG 集成）里守着 ——
门禁 A 是**快速门禁**，而在本项目里**任何一次真实登录**都会触发 SQLite 上的
``sys_operation_log`` 写锁挂起（D8：单次约 30s）→ 服务层用例不登录，门禁 A 才快。

需要真实数据库（门禁 A = SQLite、门禁 B = PostgreSQL）。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.system.user.model import UserModel
from app.plugin.module_coach.feedback.model import CoachRubricCandidateModel
from app.plugin.module_coach.feedback.schema import (
    CANDIDATE_FILTER_ADOPTED,
    CANDIDATE_FILTER_ALL,
    CANDIDATE_FILTER_OPEN,
    CANDIDATE_FILTER_PENDING,
    CANDIDATE_FILTER_REJECTED,
    CANDIDATE_STATUS_ADOPTED,
    CANDIDATE_STATUS_PENDING,
    CANDIDATE_STATUS_REJECTED,
)
from app.plugin.module_coach.feedback.service import FeedbackService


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
    """构造超管的认证上下文（候选表不套 data_scope → 超管看到全部候选）。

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
        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        return int(admin_id)


async def _insert_candidate(status: int, dimension_key: str) -> int:
    """插入一条指定状态的候选，返回它的 ID。

    参数:
    - status (int): 候选状态（0 待审 / 1 已采纳 / 2 已驳回）。
    - dimension_key (str): 方法论维度 key（每条用例用不同 key，避免互相干扰）。

    返回:
    - int: 新建候选的 ID。
    """
    async with _db() as db:
        candidate = CoachRubricCandidateModel(
            scene="resume",
            dimension_key=dimension_key,
            source_ref="测试用方法论出处",
            suggestion=f"测试用修订候选（{dimension_key}）",
            evidence_count=1,
            status=status,
        )
        db.add(candidate)
        await db.commit()
        return int(candidate.id)


async def _delete_candidates(candidate_ids: list[int]) -> None:
    """删除本文件造出来的候选行（保持测试库干净）。

    参数:
    - candidate_ids (list[int]): 待删除的候选 ID 列表。
    """
    if not candidate_ids:
        return
    async with _db() as db:
        await db.execute(delete(CoachRubricCandidateModel).where(CoachRubricCandidateModel.id.in_(candidate_ids)))
        await db.commit()


async def _list_candidates(admin_id: int, status_filter: str | None = None) -> list[int]:
    """调服务层取候选清单，返回候选 ID 列表。

    参数:
    - admin_id (int): 管理员用户 ID。
    - status_filter (str | None): 状态过滤；None 表示用**服务层默认值**。

    返回:
    - list[int]: 候选 ID 列表。
    """
    async with _db() as db:
        service = FeedbackService(_admin_auth(admin_id), db)
        if status_filter is None:
            rows = await service.rubric_candidates(scene="resume")
        else:
            rows = await service.rubric_candidates(scene="resume", status_filter=status_filter)
        return [int(row.id) for row in rows]


def test_default_candidate_list_excludes_rejected() -> None:
    """默认清单**不含已驳回**的候选（A1 收口的那一条）。"""
    admin_id = asyncio.run(_admin_id())
    pending_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_PENDING, "filter_pending_key"))
    rejected_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_REJECTED, "filter_rejected_key"))
    try:
        ids = set(asyncio.run(_list_candidates(admin_id)))
        assert pending_id in ids, "待审候选必须在清单里（清单是管理员的待办）"
        assert rejected_id not in ids, "已驳回的候选不得再占默认清单（A1：清单要能消解）"
    finally:
        asyncio.run(_delete_candidates([pending_id, rejected_id]))


def test_default_candidate_list_keeps_adopted_for_traceability() -> None:
    """默认清单**仍含已采纳**的候选 —— 它是方法论治理的凭据，不得吞掉。"""
    admin_id = asyncio.run(_admin_id())
    adopted_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_ADOPTED, "filter_adopted_key"))
    try:
        ids = set(asyncio.run(_list_candidates(admin_id)))
        assert adopted_id in ids, "已采纳的候选必须仍可追溯（既有契约）"
    finally:
        asyncio.run(_delete_candidates([adopted_id]))


@pytest.mark.parametrize(
    ("status_filter", "expected_status"),
    [
        (CANDIDATE_FILTER_PENDING, CANDIDATE_STATUS_PENDING),
        (CANDIDATE_FILTER_ADOPTED, CANDIDATE_STATUS_ADOPTED),
        (CANDIDATE_FILTER_REJECTED, CANDIDATE_STATUS_REJECTED),
    ],
)
def test_candidate_list_filters_by_explicit_status(status_filter, expected_status) -> None:
    """显式过滤只回对应状态的候选（**已驳回的不是查不到，只是要显式查**）。"""
    admin_id = asyncio.run(_admin_id())
    pending_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_PENDING, f"explicit_{status_filter}_pending"))
    adopted_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_ADOPTED, f"explicit_{status_filter}_adopted"))
    rejected_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_REJECTED, f"explicit_{status_filter}_rejected"))
    by_status = {
        CANDIDATE_STATUS_PENDING: pending_id,
        CANDIDATE_STATUS_ADOPTED: adopted_id,
        CANDIDATE_STATUS_REJECTED: rejected_id,
    }
    try:
        ids = set(asyncio.run(_list_candidates(admin_id, status_filter)))
        assert by_status[expected_status] in ids, f"过滤 {status_filter} 必须列出状态 {expected_status} 的那条候选"
        for status, candidate_id in by_status.items():
            if status != expected_status:
                assert candidate_id not in ids, f"过滤 {status_filter} 不得混进状态 {status} 的候选"
    finally:
        asyncio.run(_delete_candidates([pending_id, adopted_id, rejected_id]))


def test_candidate_list_all_filter_returns_every_state() -> None:
    """``status=all`` 三个状态都看得到（默认过滤**不吞信息**）。"""
    admin_id = asyncio.run(_admin_id())
    pending_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_PENDING, "all_pending_key"))
    adopted_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_ADOPTED, "all_adopted_key"))
    rejected_id = asyncio.run(_insert_candidate(CANDIDATE_STATUS_REJECTED, "all_rejected_key"))
    try:
        ids = set(asyncio.run(_list_candidates(admin_id, CANDIDATE_FILTER_ALL)))
        assert {pending_id, adopted_id, rejected_id} <= ids, "all 必须把三种状态都列出来"
    finally:
        asyncio.run(_delete_candidates([pending_id, adopted_id, rejected_id]))
