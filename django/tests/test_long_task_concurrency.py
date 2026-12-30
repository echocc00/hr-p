from __future__ import annotations

from http import HTTPStatus

import pytest
from django.core.cache import cache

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
