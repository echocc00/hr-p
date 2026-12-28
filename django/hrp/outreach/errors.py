# ruff: noqa: RUF002
"""触达模块可读错误类型。"""

from __future__ import annotations


class OutreachError(Exception):
    """服务层可读错误（携带建议 HTTP 状态码）。"""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class SendError(OutreachError):
    """发送适配器失败（默认关闭 400；SMTP 传输失败 502）。"""


class LookupSourceError(OutreachError):
    """自动查找来源适配器失败（默认可读错误，HTTP 502）。"""

    def __init__(self, message: str, *, status: int = 502) -> None:
        super().__init__(message, status=status)
