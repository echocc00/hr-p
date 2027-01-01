from http import HTTPStatus
from unittest.mock import MagicMock

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from hrp.workbench.management.commands import migrate_safe

pytestmark = pytest.mark.django_db


def _mock_postgres(monkeypatch, fetchone_results=None, migrate=None):
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    fake_connection = MagicMock()
    fake_connection.vendor = "postgresql"
    fake_connection.cursor.return_value = cursor
    if fetchone_results is None:
        cursor.fetchone.return_value = (True,)
    else:
        cursor.fetchone.side_effect = fetchone_results

    events = []

    def record_call(*args, **kwargs):
        events.append(("migrate", kwargs))

    monkeypatch.setattr(migrate_safe, "connection", fake_connection)
    monkeypatch.setattr(migrate_safe, "call_command", migrate or record_call)
    return cursor, events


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


@pytest.mark.parametrize("flag", ["--noinput", "--no-input"])
def test_migrate_safe_uses_advisory_lock_on_postgresql(monkeypatch, flag):
    cursor, events = _mock_postgres(monkeypatch, [(True,), (True,)])
    call_command("migrate_safe", flag, verbosity=0)
    executed = [call.args[0] for call in cursor.execute.call_args_list]
    assert executed == [
        "SELECT pg_try_advisory_lock(%s)",
        "SELECT pg_advisory_unlock(%s)",
    ]
    assert events == [("migrate", {"interactive": False, "verbosity": 0})]


def test_migrate_safe_waits_for_advisory_lock(monkeypatch, capsys):
    cursor, events = _mock_postgres(monkeypatch, [(False,), (True,), (True,)])
    now = [0.0]
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(migrate_safe.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(migrate_safe.time, "sleep", fake_sleep)
    monkeypatch.setenv("HRP_MIGRATE_LOCK_TIMEOUT", "10")
    call_command("migrate_safe", "--noinput", verbosity=0)
    assert "等待其他实例完成数据库迁移" in capsys.readouterr().out
    assert sleeps == [migrate_safe.LOCK_POLL_INTERVAL_SECONDS]
    executed = [call.args[0] for call in cursor.execute.call_args_list]
    assert executed.count("SELECT pg_try_advisory_lock(%s)") == 2  # noqa: PLR2004
    assert executed[-1] == "SELECT pg_advisory_unlock(%s)"
    assert events == [("migrate", {"interactive": False, "verbosity": 0})]


def test_migrate_safe_times_out_waiting_for_advisory_lock(monkeypatch):
    cursor, events = _mock_postgres(monkeypatch, [(False,)])
    monkeypatch.setattr(migrate_safe.time, "monotonic", lambda: 0.0)
    monkeypatch.setenv("HRP_MIGRATE_LOCK_TIMEOUT", "0")
    with pytest.raises(CommandError, match="等待数据库迁移锁超时"):
        call_command("migrate_safe", "--noinput", verbosity=0)
    executed = [call.args[0] for call in cursor.execute.call_args_list]
    assert executed == ["SELECT pg_try_advisory_lock(%s)"]
    assert events == []


def test_migrate_safe_unlocks_when_migration_fails(monkeypatch):
    def boom(*args, **kwargs):
        msg = "migration failed"
        raise RuntimeError(msg)

    cursor, _ = _mock_postgres(monkeypatch, [(True,), (True,)], migrate=boom)
    with pytest.raises(RuntimeError, match="migration failed"):
        call_command("migrate_safe", "--noinput", verbosity=0)
    executed = [call.args[0] for call in cursor.execute.call_args_list]
    assert executed == [
        "SELECT pg_try_advisory_lock(%s)",
        "SELECT pg_advisory_unlock(%s)",
    ]


def test_migrate_safe_unlock_failure_does_not_mask_migration_error(monkeypatch, caplog):
    def boom(*args, **kwargs):
        msg = "migration failed"
        raise ValueError(msg)

    cursor, _ = _mock_postgres(monkeypatch, migrate=boom)
    executed = []

    def execute(*args):
        sql = args[0]
        executed.append(sql)
        if "pg_advisory_unlock" in sql:
            msg = "unlock failed"
            raise RuntimeError(msg)

    cursor.execute.side_effect = execute
    with (
        caplog.at_level("WARNING", logger=migrate_safe.logger.name),
        pytest.raises(ValueError, match="migration failed"),
    ):
        call_command("migrate_safe", "--noinput", verbosity=0)
    assert executed == [
        "SELECT pg_try_advisory_lock(%s)",
        "SELECT pg_advisory_unlock(%s)",
    ]
    assert "释放数据库迁移锁失败" in caplog.text


def test_migrate_safe_logs_when_unlock_returns_false(monkeypatch, caplog):
    _, events = _mock_postgres(monkeypatch, [(True,), (False,)])
    with caplog.at_level("WARNING", logger=migrate_safe.logger.name):
        call_command("migrate_safe", "--noinput", verbosity=0)
    assert events == [("migrate", {"interactive": False, "verbosity": 0})]
    assert "释放数据库迁移锁返回 false" in caplog.text
