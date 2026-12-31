# ruff: noqa: RUF002
"""URL 安全校验公共辅助：仅允许 http/https 且必须带主机名。

用于所有会进入 `href` / 抓取入口的用户或外部输入，避免 `javascript:` /
`data:` 等危险 scheme 被存储或渲染为可点击链接。
"""

from __future__ import annotations

from urllib.parse import urlsplit

MAX_URL_LENGTH = 500
CONTROL_CHAR_LIMIT = 32


def is_http_url(value: object, *, max_length: int = MAX_URL_LENGTH) -> bool:
    """判断是否为合法的 http/https URL（带主机名、无账号密码、无控制字符）。"""
    if not isinstance(value, str):
        return False
    text = value.strip()
    if (
        not text
        or len(text) > max_length
        or any(ord(ch) < CONTROL_CHAR_LIMIT or ch.isspace() for ch in text)
    ):
        return False
    try:
        parsed = urlsplit(text)
        _ = parsed.port
    except ValueError:
        return False
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return False
    return not (parsed.username or parsed.password)


def validate_http_url(value: object, *, max_length: int = MAX_URL_LENGTH) -> str | None:
    """校验通过返回规范化（去首尾空白）的 URL，否则返回 None。"""
    if not is_http_url(value, max_length=max_length):
        return None
    text = value.strip() if isinstance(value, str) else ""
    return text or None
