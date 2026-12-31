from __future__ import annotations

from http import HTTPStatus

import pytest

from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.audit.services import log_event
from hrp.cases.models import Case

pytestmark = pytest.mark.django_db


def _make_user(username: str, password: str) -> User:
    user = User.objects.create_user(username=username)
    user.set_password(password)
    user.save()
    return user


def test_audit_log_is_append_only():
    actor = _make_user("actor1", "pw-1")
    case = Case.objects.create(owner=actor, code="A-1", title="案件")
    log = log_event(
        actor=actor, action="case_created", obj=case, after={"title": "案件"}
    )

    log.action = "tampered"
    with pytest.raises(PermissionError):
        log.save()
    with pytest.raises(PermissionError):
        AuditLog.objects.filter(pk=log.pk).update(action="tampered")
    with pytest.raises(PermissionError):
        log.delete()
    with pytest.raises(PermissionError):
        AuditLog.objects.filter(pk=log.pk).delete()

    fresh = AuditLog.objects.get(pk=log.pk)
    assert fresh.action == "case_created"


def test_log_event_masks_sensitive_fields():
    actor = _make_user("actor2", "pw-2")
    log = log_event(
        actor=actor,
        action="case_updated",
        before={"title": "旧", "password": "s3cret-value"},
        after={
            "title": "新",
            "nested": {
                "api_key": "sk-abc",
                "token": "t-123",
                "secret": "zz",
                "kept": "ok",
            },
            "items": [{"secret": "nested-secret"}],
        },
    )
    log.refresh_from_db()
    assert log.before == {"title": "旧", "password": "***"}
    assert log.after == {
        "title": "新",
        "nested": {"api_key": "***", "token": "***", "secret": "***", "kept": "ok"},
        "items": [{"secret": "***"}],
    }


def test_login_failed_writes_audit_without_password(client):
    _make_user("u1", "correct-horse")
    r = client.post("/login/", {"username": "u1", "password": "wrong-plain-password"})
    assert r.status_code == HTTPStatus.OK

    logs = AuditLog.objects.filter(action="login_failed")
    assert logs.count() == 1
    log = logs.get()
    assert log.after == {"username": "u1"}
    assert "wrong-plain-password" not in str(log.before)
    assert "wrong-plain-password" not in str(log.after)


def test_login_success_writes_audit(client):
    user = _make_user("u2", "correct-horse")
    r = client.post("/login/", {"username": "u2", "password": "correct-horse"})
    assert r.status_code == HTTPStatus.FOUND

    log = AuditLog.objects.get(action="login_success")
    assert log.actor_id == user.pk
    assert log.after == {"username": "u2"}


def test_log_event_truncates_request_id_to_column_limit():
    actor = _make_user("actor3", "pw-3")
    log = log_event(actor=actor, action="case_created", request_id="r" * 200)
    log.refresh_from_db()
    assert log.request_id == "r" * 64


def test_login_with_oversized_request_id_header_is_truncated(client):
    _make_user("u3", "correct-horse")
    r = client.post(
        "/login/",
        {"username": "u3", "password": "correct-horse"},
        HTTP_X_REQUEST_ID="x" * 200,
    )
    assert r.status_code == HTTPStatus.FOUND
    log = AuditLog.objects.get(action="login_success")
    assert log.request_id == "x" * 64


def test_login_failed_audit_records_forwarded_client_ip_behind_trusted_proxy(client):
    _make_user("u4", "correct-horse")
    r = client.post(
        "/login/",
        {"username": "u4", "password": "wrong-password"},
        REMOTE_ADDR="127.0.0.1",
        HTTP_X_FORWARDED_FOR="198.51.100.7, 127.0.0.1",
    )
    assert r.status_code == HTTPStatus.OK
    log = AuditLog.objects.get(action="login_failed")
    assert log.ip_address == "198.51.100.7"


def test_login_failed_audit_ignores_forwarded_for_from_untrusted_peer(client):
    _make_user("u5", "correct-horse")
    r = client.post(
        "/login/",
        {"username": "u5", "password": "wrong-password"},
        REMOTE_ADDR="203.0.113.50",
        HTTP_X_FORWARDED_FOR="198.51.100.7",
    )
    assert r.status_code == HTTPStatus.OK
    log = AuditLog.objects.get(action="login_failed")
    assert log.ip_address == "203.0.113.50"
