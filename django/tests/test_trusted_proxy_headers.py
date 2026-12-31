"""可信反向代理头清洗回归: 直连对端不可信时不得采信 X-Forwarded-*."""

from __future__ import annotations

from http import HTTPStatus

import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from django.test import override_settings

from hrp.integrations.proxy_headers import FORWARDED_HEADERS
from hrp.integrations.proxy_headers import TrustedProxyHeadersMiddleware

pytestmark = pytest.mark.django_db


def _capture_meta(remote: str, **headers: str) -> dict[str, object]:
    seen: dict[str, dict[str, object]] = {}

    def get_response(request):
        seen["meta"] = dict(request.META)
        return HttpResponse("ok")

    middleware = TrustedProxyHeadersMiddleware(get_response)
    request = RequestFactory().get(
        "/login/",
        REMOTE_ADDR=remote,
        HTTP_X_FORWARDED_PROTO="https",
        HTTP_X_FORWARDED_FOR="198.51.100.7",
        HTTP_X_FORWARDED_HOST="evil.example.com",
        HTTP_X_FORWARDED_PORT="443",
        **headers,
    )
    middleware(request)
    return seen["meta"]


def test_middleware_strips_forwarded_headers_from_untrusted_peer():
    meta = _capture_meta("203.0.113.9")
    for header in FORWARDED_HEADERS:
        assert header not in meta


def test_middleware_keeps_forwarded_headers_from_trusted_proxy():
    meta = _capture_meta("127.0.0.1")
    assert meta["HTTP_X_FORWARDED_PROTO"] == "https"
    assert meta["HTTP_X_FORWARDED_FOR"] == "198.51.100.7"


@override_settings(
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    SECURE_SSL_REDIRECT=True,
    ALLOWED_HOSTS=["testserver", "127.0.0.1", "localhost"],
)
def test_direct_peer_cannot_spoof_forwarded_proto_to_bypass_ssl_redirect(client):
    spoofed = client.get(
        "/login/",
        REMOTE_ADDR="203.0.113.9",
        HTTP_X_FORWARDED_PROTO="https",
    )
    assert spoofed.status_code == HTTPStatus.MOVED_PERMANENTLY
    assert spoofed["Location"].startswith("https://")

    trusted = client.get(
        "/login/",
        REMOTE_ADDR="127.0.0.1",
        HTTP_X_FORWARDED_PROTO="https",
    )
    assert trusted.status_code == HTTPStatus.OK

    no_header = client.get("/login/", REMOTE_ADDR="127.0.0.1")
    assert no_header.status_code == HTTPStatus.MOVED_PERMANENTLY
