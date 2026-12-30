# ruff: noqa: RUF001, RUF002
"""邮件发送适配器：默认关闭（DisabledEmailSender）+ 可选 SMTP（stdlib smtplib）。

边界：
- 默认不发送任何邮件，``HRP_OUTREACH_SEND_ENABLED=1`` 且 SMTP 配置完整时才启用；
- SMTP 密码只从环境变量读取，不落库、不打印、不写审计/错误消息；
- 社交轮次不走发送器（服务层拒绝）；
- 发送失败抛 ``SendError``（不产生发送事件、不改 touch 状态）。
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from .constants import SEND_DISABLED_MESSAGE
from .errors import SendError

SMTP_PORT_MIN = 1
SMTP_PORT_MAX = 65535


class EmailSender(Protocol):
    """发送器协议：``send`` 失败抛 ``SendError``。"""

    name: str

    def send(self, *, to: str, subject: str, body: str) -> None: ...


class DisabledEmailSender:
    """默认发送器：恒拒绝并给出可读中文提示，不产生任何副作用。"""

    name = "disabled"

    def __init__(self, reason: str = "") -> None:
        self.reason = reason.strip()

    def send(self, *, to: str, subject: str, body: str) -> None:
        if self.reason:
            msg = (
                f"邮件发送默认关闭（{self.reason}）。请人工外发后点击「标记已发送」，"
                "或补全 SMTP 配置后重试。"
            )
            raise SendError(msg, status=400)
        raise SendError(SEND_DISABLED_MESSAGE, status=400)


class SmtpEmailSender:
    """显式配置后启用的 SMTP 发送器（stdlib smtplib，密码仅驻留内存）。"""

    name = "smtp"

    def __init__(  # noqa: PLR0913
        self,
        *,
        host: str,
        port: int,
        username: str = "",
        password: str = "",
        use_tls: bool = True,
        from_addr: str = "",
        timeout: float = 10.0,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self._password = password
        self.use_tls = use_tls
        self.from_addr = from_addr
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"SmtpEmailSender(host={self.host!r}, port={self.port!r})"

    def send(self, *, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.from_addr
        message["To"] = to
        message.set_content(body)
        try:
            client = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
            try:
                if self.use_tls:
                    client.starttls(context=ssl.create_default_context())
                if self.username:
                    client.login(self.username, self._password)
                client.send_message(message)
            finally:
                try:
                    client.quit()
                except OSError, smtplib.SMTPException:
                    client.close()
        except (OSError, smtplib.SMTPException) as exc:
            msg = "SMTP 发送失败，请检查配置或稍后重试"
            raise SendError(msg, status=502) from exc


def _env_enabled() -> bool:
    raw = os.environ.get("HRP_OUTREACH_SEND_ENABLED", "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    return default


def _env_timeout() -> float:
    raw = os.environ.get("HRP_SMTP_TIMEOUT", "10").strip()
    try:
        value = float(raw)
    except ValueError:
        return 10.0
    return value if value > 0 else 10.0


def get_email_sender() -> EmailSender:
    """默认返回关闭发送器；仅显式开启且配置完整时返回 SMTP 发送器。"""
    if not _env_enabled():
        return DisabledEmailSender()
    host = os.environ.get("HRP_SMTP_HOST", "").strip()
    from_addr = os.environ.get("HRP_SMTP_FROM", "").strip()
    port_raw = os.environ.get("HRP_SMTP_PORT", "587").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 0
    port_ok = SMTP_PORT_MIN <= port <= SMTP_PORT_MAX
    if not host or not from_addr or not port_ok:
        return DisabledEmailSender(
            reason="配置不完整（需 HRP_SMTP_HOST、HRP_SMTP_PORT、HRP_SMTP_FROM）"
        )
    return SmtpEmailSender(
        host=host,
        port=port,
        username=os.environ.get("HRP_SMTP_USER", "").strip(),
        password=os.environ.get("HRP_SMTP_PASSWORD", ""),
        use_tls=_env_bool("HRP_SMTP_USE_TLS", default=True),
        from_addr=from_addr,
        timeout=_env_timeout(),
    )
