#!/usr/bin/env python
"""**一次性**清理案件 132 的「[部署态自检]」自检残留（用户 2026-12-01 批准）。

只删**自检这一次操作**产生的数据：

- 轮次 205 / 206（goal 以 ``[部署态自检]`` 开头）→ **软删**（表有 ``is_deleted``）
- 沟通记录 191（discussed 以 ``[部署态自检]`` 开头）→ **软删**

**案件事件 581 保留（不删）**：``coach_case_event`` 是**只追加**的事件流，
``CaseEventService.delete()`` / ``.clear()`` **恒定抛错**（``event_service.py``）——
「事件不可删」是**代码强制的契约**，不是我的取舍。事件记的是「这条沟通曾在
2026-12-01 18:46 被创建过」（事实陈述），沟通本体被软删后，事件作为审计痕迹留存
（本就是只追加表该有的样子）。

**每一步都带逐行校验**：任何一行对不上预期（案件号 / 前缀 / 归属 / 是否已删）→ 整个脚本中止、不写库。
删除走**服务层**（``scoped_crud().delete()``），审计字段（``deleted_time`` / ``deleted_id``）由基类自动填。
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.config.setting import settings  # noqa: E402
from app.core.base_schema import AuthSchema, CoreUserSchema  # noqa: E402
from app.modules.system.user.model import UserModel  # noqa: E402
from app.plugin.module_coach.case.communication_model import CoachCommunicationModel  # noqa: E402
from app.plugin.module_coach.case.communication_service import CommunicationService  # noqa: E402
from app.plugin.module_coach.case.event_model import CoachCaseEventModel  # noqa: E402
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel  # noqa: E402
from app.plugin.module_coach.case.round_service import CaseRoundService  # noqa: E402
from app.scripts.initialize import InitializeData  # noqa: E402,F401 —— 注册全部 ORM mapper

CASE_ID = 132
PREFIX = "[部署态自检]"
ROUND_IDS = [205, 206]
COMMUNICATION_IDS = [191]


async def _run() -> int:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = int(
                (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
            )
            auth = AuthSchema(
                user=CoreUserSchema(
                    id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True
                )
            )

            # ── 1. 逐行校验（先读后删；任何一条对不上 → 中止，不写库） ──
            rounds = (
                (
                    await db.execute(
                        select(CoachCaseRoundModel).where(
                            CoachCaseRoundModel.id.in_(ROUND_IDS),
                            CoachCaseRoundModel.is_deleted == False,  # noqa: E712
                        )
                    )
                )
                .scalars()
                .all()
            )
            if len(rounds) != len(ROUND_IDS):
                print(f"[中止] 轮次只查到 {len(rounds)} 行（预期 {len(ROUND_IDS)}）")
                return 1
            for row in rounds:
                if row.case_id != CASE_ID or not (row.goal or "").startswith(PREFIX):
                    print(f"[中止] 轮次 {row.id} 不符合预期：case_id={row.case_id} goal={row.goal!r}")
                    return 1
            print(f"[校验通过] 轮次 {sorted(r.id for r in rounds)} 均为案件 {CASE_ID} 的 {PREFIX} 记录")

            comms = (
                (
                    await db.execute(
                        select(CoachCommunicationModel).where(
                            CoachCommunicationModel.id.in_(COMMUNICATION_IDS),
                            CoachCommunicationModel.is_deleted == False,  # noqa: E712
                        )
                    )
                )
                .scalars()
                .all()
            )
            if len(comms) != len(COMMUNICATION_IDS):
                print(f"[中止] 沟通记录只查到 {len(comms)} 行（预期 {len(COMMUNICATION_IDS)}）")
                return 1
            for row in comms:
                if (
                    row.case_id != CASE_ID
                    or not (row.discussed or "").startswith(PREFIX)
                    or row.round_id not in ROUND_IDS
                ):
                    print(
                        f"[中止] 沟通 {row.id} 不符合预期：case_id={row.case_id} "
                        f"round_id={row.round_id} discussed={row.discussed!r}"
                    )
                    return 1
            print(f"[校验通过] 沟通 {sorted(r.id for r in comms)} 均为案件 {CASE_ID} 的 {PREFIX} 记录")

            events = (
                (
                    await db.execute(
                        select(CoachCaseEventModel).where(
                            CoachCaseEventModel.case_id == CASE_ID,
                            CoachCaseEventModel.event_type == "communication.created",
                        )
                    )
                )
                .scalars()
                .all()
            )
            event_ids = [
                e.id
                for e in events
                if (e.payload or {}).get("round_id") in ROUND_IDS
            ]
            if not event_ids:
                print("[提示] 没找到指向被删轮次的事件行")
            else:
                print(
                    f"[保留] 事件 {sorted(event_ids)} **不删** —— 事件表只追加"
                    f"（CaseEventService.delete 恒抛错）"
                )

            # ── 2. 删除（服务层；软删/物理删由基类按表语义自动选） ──
            await (await CaseRoundService(auth, db).scoped_crud()).delete(ROUND_IDS)
            await (await CommunicationService(auth, db).scoped_crud()).delete(COMMUNICATION_IDS)
            await db.commit()
            print(f"已清理：软删轮次 {ROUND_IDS}、软删沟通 {COMMUNICATION_IDS}")
    finally:
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run()))
