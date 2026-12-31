# ruff: noqa: RUF001, RUF002
"""登录失败限速（缓存计数）：按「IP + 用户名」与按 IP 双阈值拦截暴力枚举。

- 失败计数挂在 ``user_login_failed`` 信号（admin / 工作台 / allauth 登录共用）；
- 成功登录只清理「IP + 用户名」计数，不清理 IP 计数（防止撞库/轮换用户名）；
- 缓存后端故障时 fail-open（宁可放行也不把正常用户锁在门外），并记录告警日志。
"""

from __future__ import annotations

import hashlib
import logging
import os
from typing import Any

from django.core.cache import cache
from django.http import HttpResponse

logger = logging.getLogger(__name__)

DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_IP_MAX_ATTEMPTS = 20
DEFAULT_LOCKOUT_SECONDS = 300
PAIR_KEY_PREFIX = "hrp:login:fail:pair:"
IP_KEY_PREFIX = "hrp:login:fail:ip:"
LOCKED_MESSAGE = "登录失败次数过多，请稍后再试"
LOGIN_PATHS: frozenset[str] = frozenset(
    {"/login/", "/admin/login/", "/accounts/login/"}
)
THROTTLE_STATUS = 429


def _env_positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def max_attempts() -> int:
    return _env_positive_int("HRP_LOGIN_MAX_ATTEMPTS", DEFAULT_MAX_ATTEMPTS)


def ip_max_attempts() -> int:
    return _env_positive_int("HRP_LOGIN_IP_MAX_ATTEMPTS", DEFAULT_IP_MAX_ATTEMPTS)


def lockout_seconds() -> int:
    return _env_positive_int("HRP_LOGIN_LOCKOUT_SECONDS", DEFAULT_LOCKOUT_SECONDS)


def client_ip(request: Any) -> str:
    meta = getattr(request, "META", {}) or {}
    return str(meta.get("REMOTE_ADDR") or "unknown")


def _normalize_username(username: Any) -> str:
    return str(username or "").strip().lower()[:150]


def _pair_key(request: Any, username: Any) -> str:
    raw = f"{client_ip(request)}|{_normalize_username(username)}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"{PAIR_KEY_PREFIX}{digest}"


def _ip_key(request: Any) -> str:
    digest = hashlib.sha256(client_ip(request).encode("utf-8")).hexdigest()[:32]
    return f"{IP_KEY_PREFIX}{digest}"


def _read_count(key: str) -> int:
    try:
        value = cache.get(key)
    except Exception as exc:  # noqa: BLE001 - 缓存故障 fail-open
        logger.warning(
            "登录失败计数读取失败（%s），按 fail-open 放行", type(exc).__name__
        )
        return 0
    try:
        return int(value or 0)
    except TypeError, ValueError:
        return 0


def _increment(key: str) -> int:
    window = lockout_seconds()
    try:
        added = cache.add(key, 1, timeout=window)
        if added is None:
            logger.warning("登录失败计数缓存不可用，按 fail-open 放行")
            return 0
        if added:
            return 1
        try:
            return int(cache.incr(key))
        except ValueError:
            cache.set(key, 1, timeout=window)
            return 1
    except Exception as exc:  # noqa: BLE001 - 缓存故障 fail-open
        logger.warning(
            "登录失败计数写入失败（%s），按 fail-open 放行", type(exc).__name__
        )
        return 0


def is_locked(request: Any, username: Any = "") -> bool:
    if _read_count(_pair_key(request, username)) >= max_attempts():
        return True
    return _read_count(_ip_key(request)) >= ip_max_attempts()


def record_failure(request: Any, username: Any = "") -> None:
    if request is None:
        return
    _increment(_pair_key(request, username))
    _increment(_ip_key(request))


def clear_pair_failures(request: Any, username: Any = "") -> None:
    if request is None:
        return
    try:
        cache.delete(_pair_key(request, username))
    except Exception as exc:  # noqa: BLE001 - 清理失败不影响登录
        logger.warning("登录失败计数清理失败（%s）", type(exc).__name__)


def locked_response() -> HttpResponse:
    response = HttpResponse(
        LOCKED_MESSAGE,
        status=THROTTLE_STATUS,
        content_type="text/plain; charset=utf-8",
    )
    response["Retry-After"] = str(lockout_seconds())
    return response


class LoginRateLimitMiddleware:
    """在登录 POST 进入认证前先查限速；超限返回 429。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path_info in LOGIN_PATHS:
            username = (
                request.POST.get("username")
                or request.POST.get("login")
                or request.POST.get("email")
                or ""
            )
            if is_locked(request, username):
                return locked_response()
        return self.get_response(request)
