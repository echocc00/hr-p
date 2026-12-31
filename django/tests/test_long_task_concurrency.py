from __future__ import annotations

from http import HTTPStatus
from types import SimpleNamespace

import pytest
from django.core.cache import cache

from hrp.integrations import long_tasks
from hrp.integrations.long_tasks import LongTaskBusyError
from hrp.integrations.long_tasks import long_task_slot

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def test_long_task_slot_rejects_when_limit_reached(monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")

    def _nested() -> None:
        with long_task_slot():
            pass

    with long_task_slot(), pytest.raises(LongTaskBusyError) as exc_info:
        _nested()
    assert exc_info.value.status == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in exc_info.value.message


def test_long_task_slot_releases_after_failure(monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")

    def _boom() -> None:
        with long_task_slot():
            msg = "boom"
            raise RuntimeError(msg)

    with pytest.raises(RuntimeError):
        _boom()
    with long_task_slot():
        pass


class _FakeCache:
    def __init__(self, add_result):
        self._add_result = add_result
        self.store: dict[str, object] = {}

    def add(self, key, value, timeout=None):
        if isinstance(self._add_result, Exception):
            raise self._add_result
        return self._add_result

    def get(self, key, default=None):
        return self.store.get(key, default)

    def delete(self, key):
        self.store.pop(key, None)


@pytest.mark.parametrize("add_result", [None, RuntimeError("redis down")])
def test_long_task_slot_fails_open_when_cache_unavailable(monkeypatch, add_result):
    monkeypatch.setattr(long_tasks, "cache", _FakeCache(add_result))
    yielded = {"value": False}
    with long_task_slot():
        yielded["value"] = True
    assert yielded["value"] is True


def test_long_task_slot_per_user_quota(monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "2")
    monkeypatch.setenv("HRP_LONG_TASK_MAX_PER_USER", "1")
    user_a = SimpleNamespace(pk=1, is_authenticated=True)
    user_b = SimpleNamespace(pk=2, is_authenticated=True)
    with long_task_slot(user=user_a):
        with pytest.raises(LongTaskBusyError) as exc_info, long_task_slot(user=user_a):
            pass
        assert "单账号" in exc_info.value.message
        # 另一个用户仍可占用全局第二个槽
        with long_task_slot(user=user_b):
            pass


def test_long_task_slot_release_is_token_safe(monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    ctx_old = long_task_slot()
    ctx_old.__enter__()
    try:
        # 模拟旧槽过期后另一个请求拿到同一个 key
        cache.delete("hrp:long_task:slot:0")
        ctx_new = long_task_slot()
        ctx_new.__enter__()
        try:
            ctx_old.__exit__(None, None, None)
            # 旧 token 的释放不得删掉新持有者的槽
            with pytest.raises(LongTaskBusyError), long_task_slot():
                pass
        finally:
            ctx_new.__exit__(None, None, None)
    finally:
        cache.clear()


def test_long_task_slot_default_ttl_is_shortened(monkeypatch):
    expected_default_ttl = 300
    custom_ttl = 45
    monkeypatch.delenv("HRP_LONG_TASK_SLOT_TTL", raising=False)
    assert long_tasks.slot_ttl_seconds() == expected_default_ttl
    monkeypatch.setenv("HRP_LONG_TASK_SLOT_TTL", str(custom_ttl))
    assert long_tasks.slot_ttl_seconds() == custom_ttl
