# ruff: noqa: RUF003
"""登录失败限速回归测试。"""

from __future__ import annotations

from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from hrp.accounts import login_throttle

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def user():
    return get_user_model().objects.create_user(
        username="throttle-user",
        password="correct-password-123",  # noqa: S106
    )


def _post_login(client, username: str, password: str, **extra_env):
    data = {"username": username, "password": password}
    return client.post("/login/", data, **extra_env)


def test_login_locks_after_repeated_failures(client, user):
    for _ in range(login_throttle.DEFAULT_MAX_ATTEMPTS):
        response = _post_login(client, "throttle-user", "wrong-password")
        assert response.status_code == HTTPStatus.OK

    locked = _post_login(client, "throttle-user", "correct-password-123")
    assert locked.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "登录失败次数过多" in locked.content.decode()
    assert locked["Retry-After"]
    assert "_auth_user_id" not in client.session


def test_successful_login_resets_pair_failures(client, user):
    for _ in range(2):
        assert (
            _post_login(client, "throttle-user", "wrong-password").status_code
            == HTTPStatus.OK
        )
    ok = _post_login(client, "throttle-user", "correct-password-123")
    assert ok.status_code == HTTPStatus.FOUND
    client.logout()

    # 成功登录后「IP + 用户名」失败计数被清零；1 次失败不应立即 429
    assert (
        _post_login(client, "throttle-user", "wrong-password").status_code
        == HTTPStatus.OK
    )


def test_login_ip_limit_blocks_username_rotation(client, user, monkeypatch):
    monkeypatch.setenv("HRP_LOGIN_IP_MAX_ATTEMPTS", "3")
    for name in ("user-a", "user-b", "user-c"):
        response = _post_login(client, name, "wrong-password")
        assert response.status_code == HTTPStatus.OK
    locked = _post_login(client, "user-d", "wrong-password")
    assert locked.status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_login_lock_is_per_ip_and_username(client, user, monkeypatch):
    monkeypatch.setenv("HRP_LOGIN_MAX_ATTEMPTS", "2")
    for _ in range(2):
        _post_login(client, "throttle-user", "wrong-password")
    assert (
        _post_login(client, "throttle-user", "wrong-password").status_code
        == HTTPStatus.TOO_MANY_REQUESTS
    )
    # 另一个 IP 仍可尝试（未被同一用户名计数波及）
    other = _post_login(
        client, "throttle-user", "wrong-password", REMOTE_ADDR="10.0.0.9"
    )
    assert other.status_code == HTTPStatus.OK


def test_admin_login_is_rate_limited(client, monkeypatch):
    monkeypatch.setenv("HRP_LOGIN_MAX_ATTEMPTS", "2")
    for _ in range(2):
        response = client.post(
            "/admin/login/", {"username": "admin", "password": "wrong-password"}
        )
        assert response.status_code == HTTPStatus.OK
    locked = client.post(
        "/admin/login/", {"username": "admin", "password": "wrong-password"}
    )
    assert locked.status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_login_throttle_fails_open_when_cache_unavailable(client):
    class _BrokenCache:
        def get(self, key, default=None):
            msg = "cache down"
            raise RuntimeError(msg)

        def add(self, key, value, timeout=None):
            msg = "cache down"
            raise RuntimeError(msg)

        def incr(self, key):
            msg = "cache down"
            raise RuntimeError(msg)

        def set(self, key, value, timeout=None):
            msg = "cache down"
            raise RuntimeError(msg)

        def delete(self, key):
            msg = "cache down"
            raise RuntimeError(msg)

    original = login_throttle.cache
    login_throttle.cache = _BrokenCache()
    try:
        response = client.post(
            "/login/", {"username": "nobody", "password": "wrong-password"}
        )
        assert response.status_code == HTTPStatus.OK
    finally:
        login_throttle.cache = original
