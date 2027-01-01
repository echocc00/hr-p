# ruff: noqa: RUF003
"""登录失败限速回归测试。"""

from __future__ import annotations

from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory
from django.test import override_settings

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


def test_login_paths_derives_admin_login_path_from_settings():
    assert "/admin/login/" in login_throttle.login_paths()
    with override_settings(ADMIN_URL="secret-admin/"):
        paths = login_throttle.login_paths()
    assert "/secret-admin/login/" in paths
    assert "/admin/login/" not in paths
    assert "/login/" in paths
    assert "/accounts/login/" in paths


@override_settings(ADMIN_URL="secret-admin/")
def test_middleware_throttles_custom_admin_login_path(monkeypatch):
    monkeypatch.setenv("HRP_LOGIN_MAX_ATTEMPTS", "1")
    middleware = login_throttle.LoginRateLimitMiddleware(
        lambda request: HttpResponse("ok")
    )
    request = RequestFactory().post(
        "/secret-admin/login/",
        {"username": "root", "password": "bad"},
        REMOTE_ADDR="203.0.113.10",
    )
    login_throttle.record_failure(request, "root")
    locked = middleware(request)
    assert locked.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "登录失败次数过多" in locked.content.decode()

    default_admin = RequestFactory().post(
        "/admin/login/",
        {"username": "root", "password": "bad"},
        REMOTE_ADDR="203.0.113.10",
    )
    assert middleware(default_admin).status_code == HTTPStatus.OK


def _request_from(remote: str, forwarded: str | None = None):
    extra = {"REMOTE_ADDR": remote}
    if forwarded is not None:
        extra["HTTP_X_FORWARDED_FOR"] = forwarded
    return RequestFactory().get("/login/", **extra)


def test_client_ip_ignores_forwarded_for_from_untrusted_peer():
    request = _request_from("203.0.113.9", "198.51.100.7")
    assert login_throttle.client_ip(request) == "203.0.113.9"


def test_client_ip_uses_forwarded_for_behind_trusted_proxy():
    client = login_throttle.client_ip(_request_from("127.0.0.1", "198.51.100.7"))
    assert client == "198.51.100.7"
    assert (
        login_throttle.client_ip(_request_from("::1", "198.51.100.8")) == "198.51.100.8"
    )


def test_client_ip_skips_trusted_proxy_hops_from_right():
    request = _request_from("127.0.0.1", "198.51.100.7, 203.0.113.5, 127.0.0.1")
    assert login_throttle.client_ip(request) == "203.0.113.5"


@override_settings(TRUSTED_PROXY_IPS="10.0.0.0/8, 192.168.0.0/16")
def test_client_ip_accepts_cidr_trusted_proxy_config():
    trusted = _request_from("10.1.2.3", "198.51.100.7")
    assert login_throttle.client_ip(trusted) == "198.51.100.7"
    untrusted = _request_from("172.16.0.5", "198.51.100.7")
    assert login_throttle.client_ip(untrusted) == "172.16.0.5"


def test_client_ip_falls_back_when_forwarded_for_is_malformed():
    request = _request_from("127.0.0.1", "unknown, , not-an-ip")
    assert login_throttle.client_ip(request) == "127.0.0.1"


def test_login_ip_limit_buckets_by_forwarded_client_ip(client, monkeypatch):
    monkeypatch.setenv("HRP_LOGIN_IP_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("HRP_LOGIN_MAX_ATTEMPTS", "99")

    def _fail(forwarded: str):
        return client.post(
            "/login/",
            {"username": "nobody", "password": "wrong-password"},
            REMOTE_ADDR="127.0.0.1",
            HTTP_X_FORWARDED_FOR=forwarded,
        )

    assert _fail("198.51.100.1").status_code == HTTPStatus.OK
    assert _fail("198.51.100.2").status_code == HTTPStatus.OK
    assert _fail("198.51.100.1").status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_untrusted_peer_cannot_spoof_forwarded_for_to_bypass_ip_limit(
    client, monkeypatch
):
    monkeypatch.setenv("HRP_LOGIN_IP_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("HRP_LOGIN_MAX_ATTEMPTS", "99")

    def _fail(forwarded: str):
        return client.post(
            "/login/",
            {"username": "nobody", "password": "wrong-password"},
            REMOTE_ADDR="203.0.113.30",
            HTTP_X_FORWARDED_FOR=forwarded,
        )

    assert _fail("1.1.1.1").status_code == HTTPStatus.OK
    assert _fail("2.2.2.2").status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_ipv4_mapped_ipv6_peer_is_recognized_as_trusted_proxy():
    assert login_throttle.is_trusted_proxy("::ffff:127.0.0.1") is True
    assert login_throttle.is_trusted_proxy("::ffff:198.51.100.9") is False
    request = _request_from("::ffff:127.0.0.1", "198.51.100.7")
    assert login_throttle.client_ip(request) == "198.51.100.7"


def test_ipv4_mapped_forwarded_hop_is_canonicalized():
    request = _request_from("127.0.0.1", "::ffff:198.51.100.7")
    assert login_throttle.client_ip(request) == "198.51.100.7"


@override_settings(TRUSTED_PROXY_IPS="::ffff:127.0.0.0/104")
def test_ipv4_mapped_ipv6_trusted_network_matches_mapped_peer():
    assert login_throttle.is_trusted_proxy("::ffff:127.0.0.1") is True
    request = _request_from("::ffff:127.0.0.1", "198.51.100.7")
    assert login_throttle.client_ip(request) == "198.51.100.7"


@override_settings(TRUSTED_PROXY_IPS="::/0")
def test_ipv6_all_network_matches_mapped_peer():
    assert login_throttle.is_trusted_proxy("::ffff:127.0.0.1") is True


def test_client_ip_canonicalizes_remote_without_trusted_forwarding():
    untrusted = _request_from("::ffff:203.0.113.9", "198.51.100.7")
    assert login_throttle.client_ip(untrusted) == "203.0.113.9"
    trusted = _request_from("::ffff:127.0.0.1")
    assert login_throttle.client_ip(trusted) == "127.0.0.1"
