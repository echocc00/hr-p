# ruff: noqa: RUF002
"""线索模块可读错误类型。"""

from __future__ import annotations


class LeadError(Exception):
    """服务层可读错误（携带建议 HTTP 状态码）。"""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
