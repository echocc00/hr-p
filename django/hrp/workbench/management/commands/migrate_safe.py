# ruff: noqa: RUF001, RUF002
"""带 PostgreSQL advisory lock 的迁移入口：多副本启动时串行执行 migrate。"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import connection

logger = logging.getLogger(__name__)

MIGRATION_ADVISORY_LOCK_KEY = 20261231
DEFAULT_LOCK_WAIT_SECONDS = 60.0
LOCK_POLL_INTERVAL_SECONDS = 0.5


def _lock_wait_seconds() -> float:
    raw = os.environ.get("HRP_MIGRATE_LOCK_TIMEOUT", "").strip()
    if not raw:
        return DEFAULT_LOCK_WAIT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_LOCK_WAIT_SECONDS
    return value if value >= 0 else DEFAULT_LOCK_WAIT_SECONDS


class Command(BaseCommand):
    help = "执行数据库迁移；PostgreSQL 下用 advisory lock 避免多副本并发迁移。"

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--noinput",
            "--no-input",
            action="store_false",
            dest="interactive",
            default=True,
            help="不提示确认，直接执行迁移。",
        )

    def _run_migrate(self, options: dict[str, Any]) -> None:
        call_command(
            "migrate",
            interactive=options["interactive"],
            verbosity=options["verbosity"],
        )

    def _try_acquire_lock(self) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_lock(%s)",
                [MIGRATION_ADVISORY_LOCK_KEY],
            )
            row = cursor.fetchone()
        return bool(row and row[0])

    def _acquire_lock(self) -> None:
        timeout = _lock_wait_seconds()
        deadline = time.monotonic() + timeout
        waited = False
        while True:
            if self._try_acquire_lock():
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                msg = (
                    f"等待数据库迁移锁超时（{timeout:g} 秒），"
                    "请检查是否有其他实例正在执行迁移"
                )
                raise CommandError(msg)
            if not waited:
                self.stdout.write("等待其他实例完成数据库迁移…")
                waited = True
            time.sleep(min(LOCK_POLL_INTERVAL_SECONDS, remaining))

    def _release_lock(self) -> None:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_unlock(%s)",
                    [MIGRATION_ADVISORY_LOCK_KEY],
                )
                row = cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - 解锁失败不覆盖迁移异常
            logger.warning("释放数据库迁移锁失败：%s", type(exc).__name__)
            return
        if not (row and row[0]):
            logger.warning("释放数据库迁移锁返回 false")

    def handle(self, *args: Any, **options: Any) -> None:
        if connection.vendor != "postgresql":
            self._run_migrate(options)
            return
        self._acquire_lock()
        try:
            self._run_migrate(options)
        finally:
            self._release_lock()
