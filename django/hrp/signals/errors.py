# ruff: noqa: RUF002
from __future__ import annotations


class SignalError(Exception):
    """市场信号领域可读错误（默认 HTTP 400）。"""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
