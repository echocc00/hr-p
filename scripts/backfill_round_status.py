#!/usr/bin/env python
"""**一次性**订正历史沟通轮次的状态（用户 2026-12-01 批准）。

⚠️ **这是修复工具，不是运行时机制**。新数据靠两条规则天然自洽
（``CaseRoundService.create`` 收尾上一轮 + ``mark_started_if_preparing``
把录了沟通的轮次推进到「沟通中」）；本脚本只负责把**存量**里状态不对的行修一次。

订正规则（只按事实推导，**不删数据、不改沟通内容**）：

1. **被下一轮接替**（存在 ``round_no`` 更大的轮次）却还挂「准备中 / 沟通中」
   → 「**已结束**」（4），``ended_at`` 补成**下一轮的创建时间**；
2. **自己是最后一轮**、还挂「准备中」、且**已经录过沟通记录**
   → 「**沟通中**」（1），``started_at`` 补成**第一条沟通记录的创建时间**。

「已复盘 / 已放弃 / 已结束」的轮次**一律不动**（那是顾问的判断，N2）。
**幂等**：再跑一次不改任何行。

用法（在**仓库根目录**执行；脚本自己把 ``backend/`` 加进 ``sys.path``）：

    # 先看会改多少行（不落库）
    cd backend && set -a && . env/.env.dev && set +a && \
        python ../scripts/backfill_round_status.py --dry-run

    # 真改（只提交状态与起止时间）
    python ../scripts/backfill_round_status.py --apply

    # 只订正某个案件
    python ../scripts/backfill_round_status.py --apply --case-id 134
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# 脚本在仓库根的 scripts/ 下 → backend/ 是它的兄弟目录
_BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.config.setting import settings  # noqa: E402
from app.core.base_schema import AuthSchema, CoreUserSchema  # noqa: E402
from app.modules.system.user.model import UserModel  # noqa: E402
from app.plugin.module_coach.case.round_service import CaseRoundService  # noqa: E402
from app.scripts.initialize import InitializeData  # noqa: E402,F401 —— 导入全部系统模型（ORM mapper 需要它们都注册过）


async def _run(apply: bool, case_id: int | None) -> int:
    """跑一次订正。

    参数:
    - apply (bool): True → 提交；False → 回滚（只报数）。
    - case_id (int | None): 只订正某个案件；None → 全库。

    返回:
    - int: 进程退出码。
    """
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
            result = await CaseRoundService(auth, db).reconcile_statuses(case_id=case_id)
            if apply:
                await db.commit()
                print(
                    f"已订正 {result.changed} 行"
                    f"（→已结束 {result.finished} 个轮次，→沟通中 {result.started} 个轮次）"
                )
            else:
                await db.rollback()
                print(
                    f"[dry-run] 将订正 {result.changed} 行"
                    f"（→已结束 {result.finished} 个轮次，→沟通中 {result.started} 个轮次）—— 未提交"
                )
    finally:
        await engine.dispose()
    return 0


def main() -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="一次性订正历史沟通轮次的状态")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="真改（默认只 dry-run 报数，不落库）",
    )
    parser.add_argument("--case-id", type=int, default=None, help="只订正某个案件（默认全库）")
    args = parser.parse_args()
    return asyncio.run(_run(apply=args.apply, case_id=args.case_id))


if __name__ == "__main__":
    raise SystemExit(main())
