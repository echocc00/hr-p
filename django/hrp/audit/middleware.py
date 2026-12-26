from __future__ import annotations

from typing import TYPE_CHECKING

from hrp.accounts.services import AccessDeniedError
from hrp.audit.models import AuditLog
from hrp.audit.services import log_event

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest
    from django.http import HttpResponse


class PermissionDeniedAuditMiddleware:
    """Re-persist ``permission_denied`` audit rows lost to a request rollback.

    ``assert_can_access`` logs the denial inside the view's
    ``ATOMIC_REQUESTS`` block. When the ``PermissionDenied`` escapes the view,
    that transaction rolls back and takes the audit row with it. Django calls
    ``process_exception`` after the rollback, so re-logging here lands outside
    the rolled-back transaction. If the original row survived (exception
    caught inside the view, or no atomic block), the existence check skips
    the duplicate.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        return self.get_response(request)

    def process_exception(self, request: HttpRequest, exception: Exception) -> None:
        if not isinstance(exception, AccessDeniedError):
            return
        audit_id = exception.audit_id
        if audit_id is not None and AuditLog.objects.filter(pk=audit_id).exists():
            return
        log_event(
            actor=exception.actor,
            action="permission_denied",
            obj=exception.obj,
            after={"action": exception.action},
        )
