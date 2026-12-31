# ruff: noqa: RUF001, RUF002
"""带 PostgreSQL advisory lock 的迁移入口：多副本启动时串行执行 migrate。"""

from __future__ import annotations

from typing import Any

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection

MIGRATION_ADVISORY_LOCK_KEY = 20261231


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

    def handle(self, *args: Any, **options: Any) -> None:
        if connection.vendor != "postgresql":
            self._run_migrate(options)
            return
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [MIGRATION_ADVISORY_LOCK_KEY])
        try:
            self._run_migrate(options)
        finally:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_unlock(%s)", [MIGRATION_ADVISORY_LOCK_KEY]
                )
