from http import HTTPStatus
from unittest.mock import MagicMock

import pytest
from django.core.management import call_command

from hrp.workbench.management.commands import migrate_safe

pytestmark = pytest.mark.django_db


def test_login_page_ok(client):
    r = client.get("/login/")
    assert r.status_code == HTTPStatus.OK
    assert "登录" in r.content.decode()


def test_home_requires_login(client):
    r = client.get("/")
    assert r.status_code == HTTPStatus.FOUND
    assert "/login/" in r["Location"]


def test_home_ok_after_login(client, django_user_model):
    user = django_user_model.objects.create_user(username="u1")
    user.set_password("pass12345")
    user.save()
    client.force_login(user)
    r = client.get("/")
    assert r.status_code == HTTPStatus.OK
    assert "u1" in r.content.decode()


def test_migrate_safe_command_runs_on_sqlite():
    call_command("migrate_safe", "--noinput", verbosity=0)


def test_migrate_safe_uses_advisory_lock_on_postgresql(monkeypatch):
    events = []
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    fake_connection = MagicMock()
    fake_connection.vendor = "postgresql"
    fake_connection.cursor.return_value = cursor

    def record_call(*args, **kwargs):
        events.append(("migrate", kwargs))

    monkeypatch.setattr(migrate_safe, "connection", fake_connection)
    monkeypatch.setattr(migrate_safe, "call_command", record_call)
    call_command("migrate_safe", "--noinput", verbosity=0)
    executed = [call.args[0] for call in cursor.execute.call_args_list]
    assert executed == [
        "SELECT pg_advisory_lock(%s)",
        "SELECT pg_advisory_unlock(%s)",
    ]
    assert events == [("migrate", {"interactive": False, "verbosity": 0})]
