# ruff: noqa: RUF001, RUF002
"""外部 HTTP 响应读取上限：防止网关/搜索服务返回超大响应耗尽进程内存。"""

from __future__ import annotations

from typing import Any

DEFAULT_MAX_RESPONSE_BYTES = 5 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024


class ResponseTooLargeError(Exception):
    """响应体超过允许的最大字节数。"""


def read_limited(response: Any, *, max_bytes: int | None = None) -> bytes:
    """分块读取响应体；累计超过上限（或忽略 size 的响应返回超量数据）立即抛错。"""
    limit = DEFAULT_MAX_RESPONSE_BYTES if max_bytes is None else max_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = limit + 1 - total
        chunk = response.read(min(READ_CHUNK_SIZE, remaining))
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            msg = f"响应体超过大小上限（{limit} 字节）"
            raise ResponseTooLargeError(msg)
        chunks.append(chunk)
    return b"".join(chunks)
