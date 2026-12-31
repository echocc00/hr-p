# ruff: noqa: RUF002
"""可信反向代理头清洗：直连对端不可信时移除 X-Forwarded-* 头。"""

from __future__ import annotations

from typing import Any

from hrp.accounts.login_throttle import is_trusted_proxy

FORWARDED_HEADERS = (
    "HTTP_X_FORWARDED_FOR",
    "HTTP_X_FORWARDED_HOST",
    "HTTP_X_FORWARDED_PORT",
    "HTTP_X_FORWARDED_PROTO",
)


class TrustedProxyHeadersMiddleware:
    """防止直连 8000 伪造 X-Forwarded-Proto 绕过 SSL 跳转或伪造客户端 IP。

    Django 的 ``SECURE_PROXY_SSL_HEADER`` 会直接采信请求头；仅当直连对端
    (``REMOTE_ADDR``) 在 ``settings.TRUSTED_PROXY_IPS`` 内时才保留
    ``X-Forwarded-*`` 头，否则在 SecurityMiddleware 之前删除。本中间件必须排在
    ``MIDDLEWARE`` 第一位。
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: Any):
        remote = str(request.META.get("REMOTE_ADDR") or "")
        if not is_trusted_proxy(remote):
            for header in FORWARDED_HEADERS:
                request.META.pop(header, None)
        return self.get_response(request)
