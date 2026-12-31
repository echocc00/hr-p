# ruff: noqa: RUF001, RUF002
"""长耗时外部任务并发闸：用共享缓存槽限制同时运行的长任务数。

每个长任务占用一个带 TTL 的缓存槽（生产 Redis / 本地 LocMem）；槽满时抛
``LongTaskBusyError``（HTTP 429）。槽在 ``finally`` 释放，进程异常退出由 TTL 兜底。
- 同时限制全局并发与单用户并发（避免单个账号占满全部槽）；
- 释放时优先使用 Redis Lua 原子「比对 token 再删除」，非 Redis 后端回退 get+delete；
- 缓存后端故障（异常或 ``cache.add`` 返回 ``None``，如 IGNORE_EXCEPTIONS）时 fail-open
  放行并记录告警日志，而不是让全站长任务 429。
"""

from __future__ import annotations

import logging
import os
import uuid
from contextlib import contextmanager
from typing import TYPE_CHECKING
from typing import Any

from django.core.cache import cache

if TYPE_CHECKING:
    from collections.abc import Iterator

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONCURRENCY = 2
DEFAULT_MAX_PER_USER = 1
# 槽位 TTL 必须大于 gunicorn worker timeout (默认 330s),
# 否则合法长请求仍在执行时槽位提前过期.
DEFAULT_SLOT_TTL_SECONDS = 360
SLOT_KEY_PREFIX = "hrp:long_task:slot:"
USER_SLOT_KEY_PREFIX = "hrp:long_task:user:"
_RELEASE_SCRIPT = (
    "if redis.call('get', KEYS[1]) == ARGV[1] "
    "then return redis.call('del', KEYS[1]) else return 0 end"
)


class LongTaskBusyError(Exception):
    """并发槽已满（可读中文消息，对应 HTTP 429）。"""

    def __init__(self, message: str, *, status: int = 429) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _env_positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def max_concurrency() -> int:
    return _env_positive_int("HRP_LONG_TASK_MAX_CONCURRENCY", DEFAULT_MAX_CONCURRENCY)


def max_per_user() -> int:
    return _env_positive_int("HRP_LONG_TASK_MAX_PER_USER", DEFAULT_MAX_PER_USER)


def slot_ttl_seconds() -> int:
    return _env_positive_int("HRP_LONG_TASK_SLOT_TTL", DEFAULT_SLOT_TTL_SECONDS)


def _owner_key(user: Any) -> str | None:
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    pk = getattr(user, "pk", None)
    if pk is None:
        return None
    return str(pk)


def _try_add(key: str, token: str, ttl: int) -> bool | None:
    """返回 True=获得槽，False=已被占用，None=缓存故障（调用方按 fail-open 处理）。"""
    try:
        result = cache.add(key, token, timeout=ttl)
    except Exception as exc:  # noqa: BLE001 - 缓存故障时 fail-open
        logger.warning(
            "长任务并发槽缓存不可用（%s），按 fail-open 放行", type(exc).__name__
        )
        return None
    if result is None:
        logger.warning("长任务并发槽缓存未返回结果，按 fail-open 放行")
        return None
    return bool(result)


def _acquire_owner_slot(
    owner_key: str, token: str, ttl: int
) -> tuple[str | None, bool]:
    """返回 (槽位 key 或 None, 是否缓存故障)。"""
    for index in range(max_per_user()):
        key = f"{USER_SLOT_KEY_PREFIX}{owner_key}:{index}"
        state = _try_add(key, token, ttl)
        if state is None:
            return None, True
        if state:
            return key, False
    return None, False


def _release_with_redis(key: str, token: str) -> bool:
    """django-redis 下用 Lua 原子释放；其它缓存后端返回 False 由调用方回退。"""
    client = getattr(cache, "client", None)
    make_key = getattr(cache, "make_key", None)
    if client is None or make_key is None:
        return False
    try:
        raw_client = client.get_client(key)
        full_key = make_key(key)
        raw_client.eval(_RELEASE_SCRIPT, 1, full_key, token)
    except Exception:  # noqa: BLE001 - 回退到通用实现
        return False
    return True


def _release(key: str, token: str) -> None:
    try:
        if _release_with_redis(key, token):
            return
    except Exception as exc:  # noqa: BLE001 - 释放失败由槽 TTL 兜底
        logger.warning("长任务并发槽原子释放失败（%s）", type(exc).__name__)
    try:
        if cache.get(key) == token:
            cache.delete(key)
    except Exception as exc:  # noqa: BLE001 - 释放失败由槽 TTL 兜底
        logger.warning("长任务并发槽释放失败（%s）", type(exc).__name__)


@contextmanager
def long_task_slot(*, user: Any = None) -> Iterator[None]:
    token = uuid.uuid4().hex
    ttl = slot_ttl_seconds()
    owner = _owner_key(user)
    acquired_key: str | None = None
    owner_slot_key: str | None = None
    fail_open = False
    for index in range(max_concurrency()):
        key = f"{SLOT_KEY_PREFIX}{index}"
        state = _try_add(key, token, ttl)
        if state is None:
            fail_open = True
            break
        if not state:
            continue
        acquired_key = key
        if owner is not None:
            owner_slot_key, owner_cache_failed = _acquire_owner_slot(owner, token, ttl)
            if owner_cache_failed:
                _release(acquired_key, token)
                acquired_key = None
                fail_open = True
                break
            if owner_slot_key is None:
                _release(acquired_key, token)
                acquired_key = None
                msg = (
                    f"当前长任务并发已满（全局最多 {max_concurrency()} 个，"
                    f"单账号最多 {max_per_user()} 个），请稍后再试"
                )
                raise LongTaskBusyError(msg)
        break
    if acquired_key is None and not fail_open:
        msg = (
            f"当前长任务并发已满（全局最多 {max_concurrency()} 个，"
            f"单账号最多 {max_per_user()} 个），请稍后再试"
        )
        raise LongTaskBusyError(msg)
    try:
        yield
    finally:
        if owner_slot_key is not None:
            _release(owner_slot_key, token)
        if acquired_key is not None:
            _release(acquired_key, token)
