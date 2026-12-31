from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from django.core.exceptions import PermissionDenied

from hrp.audit.services import log_event

from .models import DataScope
from .scoping import scope_filter_q

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser
    from django.db.models import Model
    from django.db.models import QuerySet

    from .models import User


class AccessDeniedError(PermissionDenied):
    """``PermissionDenied`` carrying the audit context of a denied access.

    ``assert_can_access`` logs the denial eagerly, but under
    ``ATOMIC_REQUESTS`` the request transaction rolls back when this
    exception escapes the view, discarding that row. The audit middleware
    re-creates it from these fields once the original row is gone.
    """

    def __init__(
        self,
        message: str,
        *,
        actor: Any,
        obj: Model,
        action: str,
        audit_id: int | None,
    ) -> None:
        super().__init__(message)
        self.actor = actor
        self.obj = obj
        self.action = action
        self.audit_id = audit_id


def can_access(user: User | AbstractBaseUser | Any, obj: Model) -> bool:
    """Whether ``user`` may read/write ``obj`` under row-level data scope."""
    if not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    scope = getattr(user, "data_scope", DataScope.SELF)
    if scope >= DataScope.ALL:
        return True
    obj_owner_id = getattr(obj, "owner_id", None)
    if obj_owner_id is not None and obj_owner_id == user.pk:
        return True
    team = getattr(user, "team", None)
    obj_team_id = getattr(obj, "team_id", None)
    if scope == DataScope.TEAM and team is not None and obj_team_id is not None:
        return obj_team_id in team.self_and_descendant_ids()
    return False


def assert_can_access(
    user: User | AbstractBaseUser | Any,
    obj: Model,
    action: str = "view",
) -> bool:
    """Allow access or audit the denial and raise PermissionDenied (HTTP 403)."""
    if can_access(user, obj):
        return True
    actor = user if getattr(user, "is_authenticated", False) else None
    audit = log_event(
        actor=actor,
        action="permission_denied",
        obj=obj,
        after={"action": action},
    )
    label = obj._meta.label  # noqa: SLF001
    msg = f"Permission denied for {label} action={action}"
    raise AccessDeniedError(
        msg,
        actor=actor,
        obj=obj,
        action=action,
        audit_id=audit.pk,
    )


def _scoped_queryset(user: Any, model: type[Model]) -> QuerySet:
    manager: Any = model.objects  # type: ignore[attr-defined]
    for_user = getattr(manager, "for_user", None)
    if callable(for_user):
        return for_user(user)
    return manager.filter(scope_filter_q(user))


def bulk_update_for_user(
    user: User | AbstractBaseUser | Any,
    model: type[Model],
    ids: list[int] | tuple[int, ...],
    **fields: Any,
) -> int:
    """Update only rows visible to ``user``; returns the number updated."""
    if not fields:
        return 0
    return _scoped_queryset(user, model).filter(pk__in=list(ids)).update(**fields)


def bulk_delete_for_user(
    user: User | AbstractBaseUser | Any,
    model: type[Model],
    ids: list[int] | tuple[int, ...],
) -> int:
    """Delete only rows visible to ``user``; returns the number deleted."""
    deleted, _details = _scoped_queryset(user, model).filter(pk__in=list(ids)).delete()
    return deleted
