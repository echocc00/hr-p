"""轮次生命周期 —— **状态跟着事实走**（用户 2026-12-01 决策）。

问题（实测，非推断）：案件 134（验收候选人-179595141925065）已沟通三轮、第 3 轮
「沟通中」，第 1/2 轮却一直挂「准备中」；顾问在档案页点「诊断本轮沟通记录」时
也看到「这个案子聊到第几轮」与轮次列表自相矛盾。全库 198 个轮次里：

- **110 轮**「已被下一轮接替」却还是「准备中 / 沟通中」；
- **82 轮**明明已经录了沟通记录，却还是「准备中」。

根因：轮次状态只有**两个**写入源（顾问手动下拉、判定确认落库），
**没有任何自动推进**：

- 开新一轮时，上一轮没收尾（没人手动改它的状态）；
- 录了沟通记录时，该轮也不从「准备中」推进到「沟通中」。

修法（用户 2026-12-01 决策）：

1. **新增状态 4「已结束」**：开新一轮 → 上一轮**未结束**的自动「已结束」。
   **不用「已复盘」** —— 是否复盘过是顾问的事，系统不能替顾问说「你复盘过了」
   （N2：判定/结论类事实必须顾问确认才落库）。
2. **录沟通 → 该轮自动「沟通中」**（事实驱动：顾问自己录了 = 这一轮已经聊了）。
3. **历史一次性订正**（用户批准）：``reconcile_statuses()`` 幂等修复
   （只更新状态与起止时间，不删数据、不改沟通内容）。

不登录、不起 HTTP —— 门禁 A 是快速门禁，而**任何一次真实登录**都会触发 SQLite 上
``sys_operation_log`` 的写锁挂起（D8，单次约 30s）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.system.user.model import UserModel
from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.case.communication_service import CommunicationService
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel
from app.plugin.module_coach.case.round_schema import (
    ROUND_STATUS_ABANDONED,
    ROUND_STATUS_FINISHED,
    ROUND_STATUS_IN_PROGRESS,
    ROUND_STATUS_PREPARING,
    ROUND_STATUS_REVIEWED,
)
from app.plugin.module_coach.case.round_service import CaseRoundService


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
    """构造超管的认证上下文（超管不受案件 data_scope 限制）。"""
    return AuthSchema(
        user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True)
    )


async def _admin_id() -> int:
    """取库里 admin 的用户 ID（种子已就绪）。"""
    async with _db() as db:
        return int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one())


async def _insert_case() -> int:
    """造一个案件（直接写库，绕开 HTTP 层）。"""
    async with _db() as db:
        case = CoachCaseModel(name="轮次生命周期守护", stage=0, created_id=1, owner_id=1)
        db.add(case)
        await db.commit()
        return int(case.id)


async def _cleanup(case_id: int) -> None:
    """清掉本文件造出来的数据（保持测试库干净）。"""
    async with _db() as db:
        await db.execute(delete(CoachCommunicationModel).where(CoachCommunicationModel.case_id == case_id))
        await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))
        await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case_id))
        await db.commit()


async def _create_round(case_id: int, goal: str | None = None) -> int:
    """走服务层建一轮沟通（走服务层才带上「开新一轮 → 收尾上一轮」的规则）。"""
    admin_id = await _admin_id()
    async with _db() as db:
        service = CaseRoundService(_admin_auth(admin_id), db)
        obj = await service.create(case_id=case_id, goal=goal)
        await db.commit()
        return int(obj.id)


async def _create_communication(case_id: int, round_id: int | None) -> None:
    """走服务层录入一条沟通记录（自己提交，事务边界在 HTTP 层）。"""
    admin_id = await _admin_id()
    async with _db() as db:
        service = CommunicationService(_admin_auth(admin_id), db)
        await service.create(case_id=case_id, round_id=round_id, kind=0, discussed="轮次生命周期守护内容")
        await db.commit()


async def _round(round_id: int) -> CoachCaseRoundModel:
    """回读一条轮次（读真实落库状态，不读内存里的对象）。"""
    async with _db() as db:
        row = (await db.execute(select(CoachCaseRoundModel).where(CoachCaseRoundModel.id == round_id))).scalar_one()
        return row


async def _set_status(round_id: int, status: int) -> None:
    """直接写库改状态（模拟顾问手动流转，或造历史脏数据）。"""
    async with _db() as db:
        row = (await db.execute(select(CoachCaseRoundModel).where(CoachCaseRoundModel.id == round_id))).scalar_one()
        row.status = status
        await db.commit()


@pytest.fixture
async def case_id() -> AsyncIterator[int]:
    """每个用例一个干净案件。"""
    cid = await _insert_case()
    try:
        yield cid
    finally:
        await _cleanup(cid)


# ============================================================
# 1. 开新一轮 → 上一轮自动「已结束」
# ============================================================


async def test_new_round_closes_the_previous_unfinished_round(case_id: int) -> None:
    """开第 2 轮 → 第 1 轮自动「已结束」（4），且补上 ended_at。"""
    first = await _create_round(case_id, goal="第1轮目标")
    await _create_communication(case_id, first)
    assert (await _round(first)).status == ROUND_STATUS_IN_PROGRESS

    await _create_round(case_id, goal="第2轮目标")

    closed = await _round(first)
    assert closed.status == ROUND_STATUS_FINISHED, (
        f"被下一轮接替的轮次必须自动收尾为「已结束」（{ROUND_STATUS_FINISHED}），实际 {closed.status}"
    )
    assert closed.ended_at is not None, "收尾必须补 ended_at（轮次起止时间由状态机如实记下）"


async def test_new_round_does_not_touch_a_reviewed_round(case_id: int) -> None:
    """上一轮已「已复盘」/「已放弃」→ 开新一轮**不动**它（顾问的判断不能被系统覆盖）。"""
    reviewed = await _create_round(case_id, goal="第1轮目标")
    await _set_status(reviewed, ROUND_STATUS_REVIEWED)
    abandoned = await _create_round(case_id, goal="第2轮目标")
    await _set_status(abandoned, ROUND_STATUS_ABANDONED)

    await _create_round(case_id, goal="第3轮目标")

    assert (await _round(reviewed)).status == ROUND_STATUS_REVIEWED, "已复盘的轮次不能被改回「已结束」"
    assert (await _round(abandoned)).status == ROUND_STATUS_ABANDONED, "已放弃的轮次不能被改成「已结束」"


# ============================================================
# 2. 录沟通记录 → 该轮自动「沟通中」
# ============================================================


async def test_recording_a_communication_moves_the_round_to_in_progress(case_id: int) -> None:
    """录了沟通记录 → 该轮不再是「准备中」，自动「沟通中」（1）并补 started_at。"""
    round_id = await _create_round(case_id, goal="第1轮目标")
    assert (await _round(round_id)).status == ROUND_STATUS_PREPARING

    await _create_communication(case_id, round_id)

    moved = await _round(round_id)
    assert moved.status == ROUND_STATUS_IN_PROGRESS, (
        f"录了沟通记录的轮次必须自动进入「沟通中」（{ROUND_STATUS_IN_PROGRESS}），实际 {moved.status}"
    )
    assert moved.started_at is not None, "进入「沟通中」必须补 started_at"


async def test_recording_a_communication_does_not_reopen_a_reviewed_round(case_id: int) -> None:
    """补录一条旧沟通**不**能把「已复盘」的轮次拽回「沟通中」。"""
    round_id = await _create_round(case_id, goal="第1轮目标")
    await _set_status(round_id, ROUND_STATUS_REVIEWED)

    await _create_communication(case_id, round_id)

    assert (await _round(round_id)).status == ROUND_STATUS_REVIEWED, "已复盘的轮次不能被补录沟通拽回「沟通中」"


async def test_finished_status_stamps_ended_at(case_id: int) -> None:
    """手动把轮次流转成「已结束」→ 补 ended_at（起止时间随状态走）。"""
    round_id = await _create_round(case_id, goal="第1轮目标")

    admin_id = await _admin_id()
    async with _db() as db:
        await CaseRoundService(_admin_auth(admin_id), db).update_status(round_id, ROUND_STATUS_FINISHED)
        await db.commit()

    assert (await _round(round_id)).ended_at is not None, "「已结束」必须补 ended_at"


# ============================================================
# 3. 历史一次性订正（幂等）
# ============================================================


async def test_reconcile_statuses_fixes_history_and_is_idempotent(case_id: int) -> None:
    """历史脏状态被订正成「已结束」/「沟通中」，且**再跑一次不改任何东西**。"""
    superseded = await _create_round(case_id, goal="第1轮目标")
    latest = await _create_round(case_id, goal="第2轮目标")
    # 造历史脏数据：第 1 轮已被接替却还挂「准备中」
    await _set_status(superseded, ROUND_STATUS_PREPARING)
    # 第 2 轮是最后一轮，且已经录了沟通 —— 也还挂「准备中」
    await _create_communication(case_id, latest)
    await _set_status(latest, ROUND_STATUS_PREPARING)

    admin_id = await _admin_id()
    async with _db() as db:
        first = await CaseRoundService(_admin_auth(admin_id), db).reconcile_statuses()
        await db.commit()
    async with _db() as db:
        second = await CaseRoundService(_admin_auth(admin_id), db).reconcile_statuses()
        await db.commit()

    assert (await _round(superseded)).status == ROUND_STATUS_FINISHED, "被接替的轮次应订正为「已结束」"
    assert (await _round(latest)).status == ROUND_STATUS_IN_PROGRESS, "最后一轮且已录沟通的应订正为「沟通中」"
    assert second.changed == 0, f"订正必须幂等：第二次跑不应再改任何行（实际改了 {second.changed} 行）"
    assert first.changed >= 2, f"第一次订正至少改 2 行（实际 {first.changed}）"


async def test_reconcile_statuses_keeps_reviewed_and_abandoned_rounds(case_id: int) -> None:
    """订正**不碰**「已复盘 / 已放弃」的轮次（顾问的判断不能被机器改写）。"""
    reviewed = await _create_round(case_id, goal="第1轮目标")
    await _set_status(reviewed, ROUND_STATUS_REVIEWED)
    await _create_round(case_id, goal="第2轮目标")
    await _create_round(case_id, goal="第3轮目标")

    admin_id = await _admin_id()
    async with _db() as db:
        await CaseRoundService(_admin_auth(admin_id), db).reconcile_statuses()
        await db.commit()

    assert (await _round(reviewed)).status == ROUND_STATUS_REVIEWED, "已复盘的轮次不能被订正改写"
