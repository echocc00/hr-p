from __future__ import annotations

from typing import Any

from .models import AuditLog

SENSITIVE_KEY_MARKERS = ("password", "token", "secret", "api_key")
MASK = "***"
REQUEST_ID_MAX_LENGTH = 64


def _mask_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (MASK if _is_sensitive_key(key) else _mask_sensitive(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_mask_sensitive(item) for item in value]
    return value


def _is_sensitive_key(key: Any) -> bool:
    lower = str(key).lower()
    return any(marker in lower for marker in SENSITIVE_KEY_MARKERS)


def log_event(  # noqa: PLR0913
    *,
    actor: Any,
    action: str,
    obj: Any = None,
    before: Any = None,
    after: Any = None,
    request_id: str = "",
    ip_address: str | None = None,
) -> AuditLog:
    """Append an audit row; sensitive keys in before/after are masked."""
    is_authenticated = actor is not None and getattr(actor, "is_authenticated", False)
    return AuditLog.objects.create(
        actor=actor if is_authenticated else None,
        action=action,
        object_type=obj._meta.label if obj is not None else "",  # noqa: SLF001
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        before=_mask_sensitive(before),
        after=_mask_sensitive(after),
        request_id=(request_id or "")[:REQUEST_ID_MAX_LENGTH],
        ip_address=ip_address,
    )
