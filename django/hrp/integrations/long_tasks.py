# ruff: noqa: RUF001, RUF002
"""长耗时外部任务并发闸：用共享缓存槽限制同时运行的长任务数。

每个长任务占用一个带 TTL 的缓存槽（生产 Redis / 本地 LocMem）；槽满时抛
``LongTaskBusyError``（HTTP 429）。槽在 ``finally`` 释放，进程异常退出由 TTL 兜底。
"""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from typing import TYPE_CHECKING

from django.core.cache import cache

if TYPE_CHECKING:
    from collections.abc import Iterator

DEFAULT_MAX_CONCURRENCY = 2
DEFAULT_SLOT_TTL_SECONDS = 600
SLOT_KEY_PREFIX = "hrp:long_task:slot:"


class LongTaskBusyError(Exception):
    """并发槽已满（可读中文消息，对应 HTTP 429）。"""

    def __init__(self, message: str, *, status: int = 429) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def max_concurrency() -> int:
    raw = os.environ.get("HRP_LONG_TASK_MAX_CONCURRENCY", "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_CONCURRENCY
    return value if value > 0 else DEFAULT_MAX_CONCURRENCY


def slot_ttl_seconds() -> int:
    raw = os.environ.get("HRP_LONG_TASK_SLOT_TTL", "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_SLOT_TTL_SECONDS
    return value if value > 0 else DEFAULT_SLOT_TTL_SECONDS


def _acquire(token: str) -> str | None:
    ttl = slot_ttl_seconds()
    for index in range(max_concurrency()):
        key = f"{SLOT_KEY_PREFIX}{index}"
        if cache.add(key, token, timeout=ttl):
            return key
    return None


def _release(key: str, token: str) -> None:
    try:
        if cache.get(key) == token:
            cache.delete(key)
    except Exception:  # noqa: BLE001, S110 - 释放失败由槽 TTL 兜底
        pass


@contextmanager
def long_task_slot() -> Iterator[None]:
    token = uuid.uuid4().hex
    key = _acquire(token)
    if key is None:
        msg = f"当前长任务并发已满（最多 {max_concurrency()} 个），请稍后再试"
        raise LongTaskBusyError(msg)
    try:
        yield
    finally:
        _release(key, token)
