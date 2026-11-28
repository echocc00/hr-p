"""沟通记录**归属哪一轮** —— 兜底自动归到最新一轮。

问题（实测，非推断）：沟通记录**不落轮次**时，候选人档案页就**看不到「哪一轮聊了
什么」** —— 每轮下面都是空的，所有对话堆在页面最底部的「未归轮次的沟通」里，
还分不清哪条属于第几轮。

根因：UI 的**三条链路**都不传 ``round_id`` ——

- 「录入沟通记录」``submitCommunication()`` → 只传 case_id + 内容；
- 「上传聊天记录材料」``submitRecording()`` → FormData 里没有轮次；
- 「确认草稿落沟通记录」``confirmRecording()`` → 只传 case_id。

而后端 ``CommunicationService.create`` 对 ``round_id=None`` **原样存空**
（``communication_schema.py`` 明确写着「可空」）→ **兜底缺失**。

修法（用户 2026-11-29 决策）：**前端可选轮次 + 后端兜底归最新轮**。
本文件守的就是**后端兜底**这一半：

1. 不传 ``round_id`` + 案件有轮次 → 落到**最新一轮**（``round_no`` 最大那轮）；
2. 不传 ``round_id`` + 案件**没有**轮次 → 保持 ``None``（没轮次可归，不硬造一个）；
3. 显式传了 ``round_id`` → **照它的来**（兜底不得覆盖显式意图，包括显式传第 1 轮）；
4. 传了**别的案件**的轮次 → 仍然拒（既有闸门不被兜底绕过，且不留下任何行）；
5. 兜底**只作用于新记录** —— 已有的「未归轮次」沟通**原样保留**（不删、不改、不补归）。

不登录、不起 HTTP —— 门禁 A 是快速门禁，而**任何一次真实登录**都会触发 SQLite 上
``sys_operation_log`` 的写锁挂起（D8，单次约 30s）。
HTTP 层的同一份契约在 ``test_coach_case_api.py``（PG 集成）里守着。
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
from app.core.exceptions import CustomException
from app.modules.system.user.model import UserModel
from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.case.communication_service import CommunicationService
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel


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


async def _insert_case_with_rounds(round_count: int) -> tuple[int, list[int]]:
    """造一个案件 + 若干轮次（直接写库，绕开建轮次的并发取号逻辑）。

    参数:
    - round_count (int): 建几个轮次。

    返回:
    - tuple[int, list[int]]: (案件 ID, 轮次 ID 列表，按 round_no 升序)。
    """
    async with _db() as db:
        case = CoachCaseModel(name="归轮次守护", stage=0, created_id=1, owner_id=1)
        db.add(case)
        await db.commit()
        case_id = int(case.id)
        round_ids: list[int] = []
        for round_no in range(1, round_count + 1):
            round_row = CoachCaseRoundModel(
                case_id=case_id,
                round_no=round_no,
                status=1,
                goal=f"第{round_no}轮目标",
                created_id=1,
            )
            db.add(round_row)
            await db.commit()
            round_ids.append(int(round_row.id))
        return case_id, round_ids


async def _cleanup(case_id: int) -> None:
    """清掉本文件造出来的数据（保持测试库干净）。"""
    async with _db() as db:
        await db.execute(delete(CoachCommunicationModel).where(CoachCommunicationModel.case_id == case_id))
        await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))
        await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case_id))
        await db.commit()


async def _create_communication(case_id: int, round_id: int | None) -> CoachCommunicationModel:
    """走服务层录入一条沟通记录。

    ⚠️ **自己提交**：服务层只 ``flush``（事务边界在 HTTP 层），这里不提交的话
    会话一关就回滚 → 「被拒的请求不留行」那种断言就验不到真实落库情况。
    """
    admin_id = await _admin_id()
    async with _db() as db:
        service = CommunicationService(_admin_auth(admin_id), db)
        obj = await service.create(case_id=case_id, round_id=round_id, kind=0, discussed="归轮次守护内容")
        await db.commit()
        return obj


async def _count_communications(case_id: int) -> int:
    """数一数该案件落了多少条沟通记录（**已落库**的才算）。"""
    async with _db() as db:
        rows = (
            await db.execute(select(CoachCommunicationModel.id).where(CoachCommunicationModel.case_id == case_id))
        ).all()
        return len(rows)


async def _insert_loose_communication(case_id: int, discussed: str = "历史未归轮次的沟通") -> int:
    """直接写库造一条「未归轮次」的历史沟通记录（模拟**修复前**留下的数据）。"""
    async with _db() as db:
        comm = CoachCommunicationModel(
            case_id=case_id,
            round_id=None,
            kind=0,
            discussed=discussed,
            created_id=1,
        )
        db.add(comm)
        await db.commit()
        return int(comm.id)


async def _read_communication(comm_id: int) -> tuple[int | None, bool, str | None]:
    """读回一条沟通记录的（轮次 ID / 是否被删 / 内容）—— 用来看它**有没有被动过**。"""
    async with _db() as db:
        row = (
            await db.execute(select(CoachCommunicationModel).where(CoachCommunicationModel.id == comm_id))
        ).scalar_one()
        return int(row.round_id) if row.round_id is not None else None, bool(row.is_deleted), row.discussed


def test_communication_without_round_falls_back_to_latest_round() -> None:
    """不传 ``round_id`` → 落到该案件的**最新一轮**（否则档案页看不到「哪一轮聊了什么」）。"""
    admin_id = asyncio.run(_admin_id())
    case_id, round_ids = asyncio.run(_insert_case_with_rounds(2))
    try:
        comm = asyncio.run(_create_communication(case_id, None))
        assert comm.round_id == round_ids[1], (
            "不传轮次时必须兜底到**最新一轮**（第 2 轮）—— 否则这条沟通只出现在"
            "「未归轮次的沟通」区，候选人档案页按轮次看是空的"
        )
    finally:
        asyncio.run(_cleanup(case_id))
        assert admin_id > 0


def test_communication_without_round_stays_loose_when_case_has_no_round() -> None:
    """案件**还没有轮次** → 保持 ``None``（没轮次可归，不硬造一个）。"""
    case_id, _ = asyncio.run(_insert_case_with_rounds(0))
    try:
        comm = asyncio.run(_create_communication(case_id, None))
        assert comm.round_id is None, "没有轮次时不得凭空挂一个轮次"
    finally:
        asyncio.run(_cleanup(case_id))


def test_communication_honours_explicit_round() -> None:
    """显式传了 ``round_id`` → **照它的来**（兜底不得覆盖显式意图，包括第 1 轮）。"""
    case_id, round_ids = asyncio.run(_insert_case_with_rounds(2))
    try:
        comm = asyncio.run(_create_communication(case_id, round_ids[0]))
        assert comm.round_id == round_ids[0], "显式指定第 1 轮必须被尊重（不能被「兜底到最新轮」覆盖）"
    finally:
        asyncio.run(_cleanup(case_id))


def test_communication_rejects_round_from_other_case() -> None:
    """传了**别的案件**的轮次 → 仍然拒，且**不留下任何行**（既有闸门不被兜底绕过）。"""
    case_id, _ = asyncio.run(_insert_case_with_rounds(1))
    other_case_id, other_round_ids = asyncio.run(_insert_case_with_rounds(1))
    try:
        with pytest.raises(CustomException):
            asyncio.run(_create_communication(case_id, other_round_ids[0]))

        assert asyncio.run(_count_communications(case_id)) == 0, "被拒的请求不得留下任何沟通记录行"
    finally:
        asyncio.run(_cleanup(case_id))
        asyncio.run(_cleanup(other_case_id))


def test_fallback_does_not_touch_existing_loose_communications() -> None:
    """兜底**只作用于新记录** —— 已有的「未归轮次」沟通**原样保留**（不删、不改、不补归）。

    **为什么这条必须钉死**：兜底是**写入时**的行为，绝不能顺手做成
    「批量把历史未归轮次的记录归到某一轮」或「把它们清理掉」——
    那是**改历史数据**。用户 2026-11-29 明确：**上线后不要删数据**。

    历史上那批「未归轮次」记录被清掉，是**一次性的数据清理动作**
    （且是**软删**，内容仍可恢复），**不是机制**。
    """
    case_id, round_ids = asyncio.run(_insert_case_with_rounds(1))
    try:
        # 先造一条「未归轮次」的历史记录（模拟修复前留下的数据）
        loose_id = asyncio.run(_insert_loose_communication(case_id))
        # 再走服务层录入一条**新的**（走兜底）
        new_comm = asyncio.run(_create_communication(case_id, None))
        assert new_comm.round_id == round_ids[0], "新记录应兜底到最新一轮"

        # 历史那条：还在、没被软删、round_id 仍是 None、内容一字未改
        round_id, is_deleted, discussed = asyncio.run(_read_communication(loose_id))
        assert not is_deleted, "兜底不得把历史记录删掉"
        assert round_id is None, "兜底不得顺手把历史的「未归轮次」记录归轮 —— 那是改历史数据"
        assert discussed == "历史未归轮次的沟通", "历史记录的内容一字未改"
        assert asyncio.run(_count_communications(case_id)) == 2, "历史记录不得被删除（两条都得在）"
    finally:
        asyncio.run(_cleanup(case_id))
