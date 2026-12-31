from __future__ import annotations

from typing import Any

from django.contrib.auth.signals import user_logged_in
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

from hrp.accounts import login_throttle

from .services import REQUEST_ID_MAX_LENGTH
from .services import log_event


def _meta_from_request(request: Any) -> tuple[str, str | None]:
    if request is None:
        return "", None
    raw_request_id = getattr(request, "headers", {}).get("X-Request-ID", "") or ""
    request_id = str(raw_request_id)[:REQUEST_ID_MAX_LENGTH]
    raw_ip = login_throttle.client_ip(request)
    ip_address: str | None = None if raw_ip == "unknown" else raw_ip
    return request_id, ip_address


@receiver(user_login_failed)
def handle_user_login_failed(
    sender: Any,
    credentials: dict[str, Any] | None = None,
    request: Any = None,
    **kwargs: Any,
) -> None:
    """Audit failed logins; only the username is recorded, never the password."""
    credentials = credentials or {}
    username = credentials.get("username") or credentials.get("email") or ""
    login_throttle.record_failure(request, str(username))
    request_id, ip_address = _meta_from_request(request)
    log_event(
        actor=None,
        action="login_failed",
        after={"username": str(username)},
        request_id=request_id,
        ip_address=ip_address,
    )


@receiver(user_logged_in)
def handle_user_logged_in(
    sender: Any, request: Any = None, user: Any = None, **kwargs: Any
) -> None:
    login_throttle.clear_pair_failures(
        request, user.get_username() if user is not None else ""
    )
    request_id, ip_address = _meta_from_request(request)
    log_event(
        actor=user,
        action="login_success",
        after={"username": user.get_username() if user is not None else ""},
        request_id=request_id,
        ip_address=ip_address,
    )
