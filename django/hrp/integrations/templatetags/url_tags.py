# ruff: noqa: RUF002
"""模板过滤器：仅对 http/https 链接输出可点击锚点。"""

from __future__ import annotations

from django import template

from hrp.integrations.urls import is_http_url as _is_http_url

register = template.Library()


@register.filter(name="is_http_url")
def is_http_url(value: object) -> bool:
    return _is_http_url(value)
