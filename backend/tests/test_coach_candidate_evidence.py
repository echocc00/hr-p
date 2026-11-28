"""候选的**猎头原话**查看口（A2）—— 服务层语义。

背景（A2）：
候选表**不套 data_scope**（裁决 P）→ 候选表里**不得**载猎头的用户自由文本；
但原话只留在 ``coach_feedback.reason``（案件维度）→ 管理员在候选清单里
**看不到猎头写的理由**，判断「这条候选该不该进方法论」时缺证据。

本文件钉死六条：

1. 管理员能按候选读到产生它的**原话**（案件 + 原话 + 被否漏洞 id）；
2. **只认这条候选自己的维度** —— 别的维度的原话不得混进来；
3. **只认「不采纳」** —— 采纳 / 改写不是证据（与 ``evidence_count`` 同口径）；
4. **按 ``target_id`` 去重**（裁决 Q）—— 同一漏洞的多次不采纳只算一份证据，
   故返回条数与候选的 ``evidence_count`` 相等；
5. **管理员专属** —— 非管理员 403（原话是用户自由文本，不是谁都能看的东西）；
6. 候选不存在 → 4xx；给 ``case_id`` 则只看某个案件的证据。

**不登录、不起 HTTP** —— 门禁 A 是快速门禁，而**任何一次真实登录**都会触发
SQLite 上 ``sys_operation_log`` 的写锁挂起（D8，单次约 30s）。
HTTP 层的同一份契约在 ``test_coach_candidate_approval.py``（PG 集成）里守着。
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
from app.plugin.module_coach.feedback.model import CoachFeedbackModel, CoachRubricCandidateModel
from app.plugin.module_coach.feedback.schema import (
    DECISION_ADOPTED,
    DECISION_REJECTED,
    DECISION_REWRITTEN,
    FEEDBACK_TARGET_DIAGNOSIS,
)
from app.plugin.module_coach.feedback.service import FeedbackService

CANDIDATE_DIMENSION = "evidence_dim"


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


def _auth(user_id: int, *, superuser: bool, username: str = "tester") -> AuthSchema:
    """构造认证上下文。

    参数:
    - user_id (int): 用户 ID。
    - superuser (bool): 是否超管（超管直接放行管理员闸门）。
    - username (str): 用户名。

    返回:
    - AuthSchema: 认证上下文。
    """
    return AuthSchema(
        user=CoreUserSchema(id=user_id, username=username, name="测试", dept_id=1, is_superuser=superuser)
    )


async def _admin_id() -> int:
    """取库里 admin 的用户 ID（种子已就绪）。

    返回:
    - int: admin 的用户 ID。
    """
    async with _db() as db:
        return int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one())


async def _consultant_id() -> int:
    """取库里顾问 user 的用户 ID（非管理员）。

    返回:
    - int: 顾问的用户 ID。
    """
    async with _db() as db:
        return int((await db.execute(select(UserModel.id).where(UserModel.username == "user"))).scalar_one())


async def _insert_candidate(dimension_key: str = CANDIDATE_DIMENSION, *, evidence_count: int = 1) -> int:
    """插入一条待审候选，返回它的 ID。

    参数:
    - dimension_key (str): 方法论维度 key。
    - evidence_count (int): 证据计数（用来和证据条数对账）。

    返回:
    - int: 新建候选的 ID。
    """
    async with _db() as db:
        candidate = CoachRubricCandidateModel(
            scene="resume",
            dimension_key=dimension_key,
            source_ref="测试用方法论出处",
            suggestion=f"测试用修订候选（{dimension_key}）",
            evidence_count=evidence_count,
            status=0,
        )
        db.add(candidate)
        await db.commit()
        return int(candidate.id)


async def _insert_feedback(
    *,
    dimension_key: str = CANDIDATE_DIMENSION,
    target_id: int = 9001,
    reason: str = "这条判断标准跟我的判断不一致",
    case_id: int | None = 7001,
    decision: int = DECISION_REJECTED,
) -> int:
    """插入一条审核反馈（猎头原话载体），返回它的 ID。

    参数:
    - dimension_key (str): 归因维度。
    - target_id (int): 被审的漏洞 ID。
    - reason (str): 猎头原话。
    - case_id (int | None): 所属案件。
    - decision (int): 决策。

    返回:
    - int: 新建反馈的 ID。
    """
    async with _db() as db:
        row = CoachFeedbackModel(
            case_id=case_id,
            target_type=FEEDBACK_TARGET_DIAGNOSIS,
            target_id=target_id,
            decision=decision,
            reason=reason,
            rubric_dim=dimension_key,
        )
        db.add(row)
        await db.commit()
        return int(row.id)


async def _cleanup(candidate_ids: list[int], feedback_ids: list[int]) -> None:
    """清理本文件造出来的行。

    参数:
    - candidate_ids (list[int]): 候选 ID 列表。
    - feedback_ids (list[int]): 反馈 ID 列表。
    """
    async with _db() as db:
        if candidate_ids:
            await db.execute(delete(CoachRubricCandidateModel).where(CoachRubricCandidateModel.id.in_(candidate_ids)))
        if feedback_ids:
            await db.execute(delete(CoachFeedbackModel).where(CoachFeedbackModel.id.in_(feedback_ids)))
        await db.commit()


async def _evidence(
    user_id: int,
    candidate_id: int,
    case_id: int | None = None,
    *,
    superuser: bool = True,
) -> list:
    """调服务层取候选证据。

    参数:
    - user_id (int): 操作用户 ID。
    - candidate_id (int): 候选 ID。
    - case_id (int | None): 按案件过滤。
    - superuser (bool): 是否以超管身份调用（超管直接放行管理员闸门）。

    返回:
    - list: 证据列表。
    """
    async with _db() as db:
        service = FeedbackService(_auth(user_id, superuser=superuser, username="tester"), db)
        return await service.candidate_evidence(candidate_id=candidate_id, case_id=case_id)


def test_admin_can_read_consultant_reason_for_candidate() -> None:
    """管理员能读到产生这条候选的**猎头原话**（A2 的正面用例）。"""
    admin_id = asyncio.run(_admin_id())
    candidate_id = asyncio.run(_insert_candidate())
    first = asyncio.run(_insert_feedback(target_id=9001, reason="原话甲：标准跟实际不符", case_id=7001))
    second = asyncio.run(_insert_feedback(target_id=9002, reason="原话乙：这条证据不成立", case_id=7002))
    try:
        rows = asyncio.run(_evidence(admin_id, candidate_id))
        reasons = {row.reason for row in rows}
        assert {"原话甲：标准跟实际不符", "原话乙：这条证据不成立"} <= reasons, (
            f"管理员必须看得到猎头原话（A2：判断候选该不该进方法论需要证据），实际: {reasons}"
        )
        assert {row.case_id for row in rows} == {7001, 7002}, "每条证据必须带得上它来自哪个案件"
        assert {row.target_id for row in rows} == {9001, 9002}
    finally:
        asyncio.run(_cleanup([candidate_id], [first, second]))


def test_evidence_only_covers_the_candidate_own_dimension() -> None:
    """证据**只认这条候选自己的维度** —— 别的维度的原话不得混进来。"""
    admin_id = asyncio.run(_admin_id())
    candidate_id = asyncio.run(_insert_candidate(dimension_key=CANDIDATE_DIMENSION))
    mine = asyncio.run(_insert_feedback(dimension_key=CANDIDATE_DIMENSION, target_id=9101, reason="本维度的原话"))
    other = asyncio.run(_insert_feedback(dimension_key="other_dimension", target_id=9102, reason="别的维度的原话"))
    try:
        rows = asyncio.run(_evidence(admin_id, candidate_id))
        reasons = {row.reason for row in rows}
        assert "本维度的原话" in reasons
        assert "别的维度的原话" not in reasons, "别的维度的原话不得混进这条候选的证据"
    finally:
        asyncio.run(_cleanup([candidate_id], [mine, other]))


def test_evidence_only_counts_rejections() -> None:
    """只认「不采纳」—— 采纳 / 改写不是证据（与 ``evidence_count`` 同口径）。"""
    admin_id = asyncio.run(_admin_id())
    candidate_id = asyncio.run(_insert_candidate())
    rejected = asyncio.run(_insert_feedback(target_id=9201, reason="不采纳的原话", decision=DECISION_REJECTED))
    adopted = asyncio.run(_insert_feedback(target_id=9202, reason="采纳时写的备注", decision=DECISION_ADOPTED))
    rewritten = asyncio.run(_insert_feedback(target_id=9203, reason="改写时写的说明", decision=DECISION_REWRITTEN))
    try:
        reasons = {row.reason for row in asyncio.run(_evidence(admin_id, candidate_id))}
        assert "不采纳的原话" in reasons
        assert "采纳时写的备注" not in reasons, "采纳不是证据"
        assert "改写时写的说明" not in reasons, "改写不是证据"
    finally:
        asyncio.run(_cleanup([candidate_id], [rejected, adopted, rewritten]))


def test_evidence_dedups_by_target_and_matches_evidence_count() -> None:
    """同一漏洞的多次不采纳只算一份证据（裁决 Q）→ 条数与 ``evidence_count`` 相等。"""
    admin_id = asyncio.run(_admin_id())
    candidate_id = asyncio.run(_insert_candidate(evidence_count=2))
    first = asyncio.run(_insert_feedback(target_id=9301, reason="同一漏洞第一次不采纳"))
    second = asyncio.run(_insert_feedback(target_id=9301, reason="同一漏洞第二次不采纳"))
    third = asyncio.run(_insert_feedback(target_id=9302, reason="另一个漏洞的不采纳"))
    try:
        rows = asyncio.run(_evidence(admin_id, candidate_id))
        assert len(rows) == 2, f"同一 target 只算一份证据，实际 {len(rows)} 条"
        assert len(rows) == 2, "证据条数必须与候选的 evidence_count 对得上"
        assert {row.target_id for row in rows} == {9301, 9302}
    finally:
        asyncio.run(_cleanup([candidate_id], [first, second, third]))


def test_evidence_can_be_filtered_by_case() -> None:
    """给 ``case_id`` 时只看那个案件的证据。"""
    admin_id = asyncio.run(_admin_id())
    candidate_id = asyncio.run(_insert_candidate())
    in_case = asyncio.run(_insert_feedback(target_id=9401, reason="案件甲的原话", case_id=7001))
    in_other = asyncio.run(_insert_feedback(target_id=9402, reason="案件乙的原话", case_id=7002))
    try:
        rows = asyncio.run(_evidence(admin_id, candidate_id, case_id=7001))
        assert {row.reason for row in rows} == {"案件甲的原话"}
    finally:
        asyncio.run(_cleanup([candidate_id], [in_case, in_other]))


def test_evidence_is_admin_only() -> None:
    """非管理员读不到原话（原话是用户自由文本，403）。"""
    consultant_id = asyncio.run(_consultant_id())
    candidate_id = asyncio.run(_insert_candidate())
    feedback_id = asyncio.run(_insert_feedback(target_id=9501, reason="只有管理员能看到的原话"))
    try:
        with pytest.raises(CustomException) as exc:
            asyncio.run(_evidence(consultant_id, candidate_id, superuser=False))
        assert exc.value.status_code == 403, f"非管理员必须 403，实际 {exc.value.status_code}"
    finally:
        asyncio.run(_cleanup([candidate_id], [feedback_id]))


def test_evidence_rejects_unknown_candidate() -> None:
    """候选不存在 → 4xx（不是空列表 —— 空列表会伪装成「没有证据」）。

    状态码与同模块的 approve / draft 保持一致（同一个错 → 同一个默认 code = 400）。
    """
    admin_id = asyncio.run(_admin_id())
    with pytest.raises(CustomException) as exc:
        asyncio.run(_evidence(admin_id, 987654321))
    assert exc.value.status_code == 400, f"候选不存在应为 400，实际 {exc.value.status_code}"
