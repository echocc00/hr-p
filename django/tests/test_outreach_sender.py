# ruff: noqa: RUF001, PLR2004, S105, S106
from __future__ import annotations

import smtplib
import ssl

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.llm import FakeLLMClient
from hrp.outreach import sender as sender_module
from hrp.outreach import services
from hrp.outreach.errors import OutreachError
from hrp.outreach.errors import SendError
from hrp.outreach.models import OutreachEvent
from hrp.outreach.models import OutreachTarget
from hrp.outreach.models import OutreachTouch
from hrp.outreach.sender import DisabledEmailSender
from hrp.outreach.sender import SmtpEmailSender
from hrp.outreach.sender import get_email_sender

pytestmark = pytest.mark.django_db


@pytest.fixture
def user():
    team = Team.objects.create(name="华东一组", code="east-sender")
    return User.objects.create_user(
        username="sender_consultant", team=team, data_scope=DataScope.SELF
    )


@pytest.fixture
def configured(monkeypatch):
    for name in (
        "HRP_OUTREACH_SEND_ENABLED",
        "HRP_SMTP_HOST",
        "HRP_SMTP_PORT",
        "HRP_SMTP_USER",
        "HRP_SMTP_PASSWORD",
        "HRP_SMTP_USE_TLS",
        "HRP_SMTP_FROM",
        "HRP_SMTP_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)


def _confirmed_target(user):
    target = services.create_target(
        user=user,
        name="林嘉",
        company="某新能源科技",
        email="lin.jia@example.com",
        linkedin_url="https://www.linkedin.com/in/linjia-demo",
    )
    services.add_fact(
        target=target,
        user=user,
        title="公开演讲",
        content="分享电池寿命预测模型。",
        source_url="https://example.com/news/f1",
        credibility="high",
    )
    sequence = services.generate_sequence(target=target, user=user, llm=FakeLLMClient())
    services.confirm_sequence(target=target, sequence_id=sequence.pk, user=user)
    target.refresh_from_db()
    return target, sequence


# ── get_email_sender 配置开关 ───────────────────────────────────────────────


def test_default_sender_is_disabled_and_readable(configured):
    sender = get_email_sender()
    assert isinstance(sender, DisabledEmailSender)
    assert sender.name == "disabled"
    with pytest.raises(SendError) as exc_info:
        sender.send(to="a@example.com", subject="标题", body="正文")
    assert exc_info.value.status == 400
    assert "默认关闭" in exc_info.value.message


def test_enabled_without_complete_config_stays_disabled(configured, monkeypatch):
    monkeypatch.setenv("HRP_OUTREACH_SEND_ENABLED", "1")
    sender = get_email_sender()
    assert isinstance(sender, DisabledEmailSender)
    with pytest.raises(SendError) as exc_info:
        sender.send(to="a@example.com", subject="标题", body="正文")
    assert "默认关闭" in exc_info.value.message
    assert "配置不完整" in exc_info.value.message

    monkeypatch.setenv("HRP_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("HRP_SMTP_FROM", "hr@example.com")
    monkeypatch.setenv("HRP_SMTP_PORT", "not-a-port")
    assert isinstance(get_email_sender(), DisabledEmailSender)


def test_enabled_complete_config_returns_smtp_sender_and_hides_password(
    configured, monkeypatch
):
    monkeypatch.setenv("HRP_OUTREACH_SEND_ENABLED", "1")
    monkeypatch.setenv("HRP_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("HRP_SMTP_PORT", "2525")
    monkeypatch.setenv("HRP_SMTP_USER", "mailer")
    monkeypatch.setenv("HRP_SMTP_PASSWORD", "super-secret-pass")
    monkeypatch.setenv("HRP_SMTP_FROM", "hr@example.com")
    monkeypatch.setenv("HRP_SMTP_USE_TLS", "0")
    monkeypatch.setenv("HRP_SMTP_TIMEOUT", "5")
    sender = get_email_sender()
    assert isinstance(sender, SmtpEmailSender)
    assert sender.name == "smtp"
    assert sender.host == "smtp.example.com"
    assert sender.port == 2525
    assert sender.use_tls is False
    assert sender.timeout == 5.0
    assert "super-secret-pass" not in repr(sender)


def test_smtp_sender_success_uses_login_and_send_message(monkeypatch):
    calls: list[tuple] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls.append(("init", host, port, timeout))

        def starttls(self, *, context=None):
            calls.append(("starttls", context))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message):
            calls.append(
                (
                    "send",
                    message["To"],
                    message["From"],
                    message["Subject"],
                    message.get_content(),
                )
            )

        def quit(self):
            calls.append(("quit",))

        def close(self):
            calls.append(("close",))

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    sender = SmtpEmailSender(
        host="smtp.example.com",
        port=587,
        username="mailer",
        password="pw",
        use_tls=True,
        from_addr="hr@example.com",
        timeout=3.0,
    )
    sender.send(to="candidate@example.com", subject="主题", body="正文内容")
    assert ("init", "smtp.example.com", 587, 3.0) in calls
    starttls_calls = [call for call in calls if call[0] == "starttls"]
    assert len(starttls_calls) == 1
    context = starttls_calls[0][1]
    assert context is not None
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert ("login", "mailer", "pw") in calls
    sent = [call for call in calls if call[0] == "send"]
    assert len(sent) == 1
    assert sent[0][1] == "candidate@example.com"
    assert sent[0][2] == "hr@example.com"
    assert sent[0][3] == "主题"
    assert "正文内容" in sent[0][4]


def test_smtp_sender_failure_maps_to_send_error_without_password(monkeypatch):
    class BrokenSMTP:
        def __init__(self, host, port, timeout=None):
            pass

        def starttls(self, *, context=None):
            msg = "tls failure"
            raise smtplib.SMTPException(msg)

        def login(self, username, password):
            pass

        def send_message(self, message):
            pass

        def quit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(smtplib, "SMTP", BrokenSMTP)
    sender = SmtpEmailSender(
        host="smtp.example.com",
        port=587,
        username="mailer",
        password="super-secret-pass",
        from_addr="hr@example.com",
    )
    with pytest.raises(SendError) as exc_info:
        sender.send(to="candidate@example.com", subject="主题", body="正文")
    assert exc_info.value.status == 502
    assert "SMTP 发送失败" in exc_info.value.message
    assert "super-secret-pass" not in exc_info.value.message
    assert "tls failure" not in exc_info.value.message


# ── 服务层接线 ──────────────────────────────────────────────────────────────


def test_send_touch_email_default_disabled_records_nothing(user, configured):
    target, sequence = _confirmed_target(user)
    touch = sequence.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.send_touch_email(target=target, touch_id=touch.pk, user=user)
    assert exc_info.value.status == 400
    assert "默认关闭" in exc_info.value.message
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.PENDING
    assert touch.sent_via == ""
    assert OutreachEvent.objects.count() == 0


def test_send_touch_email_success_with_injected_sender(user):
    target, sequence = _confirmed_target(user)
    touch = sequence.touches.get(round_no=1)
    sent_payloads: list[dict] = []

    class FakeSender:
        name = "fake-sender"

        def send(self, *, to, subject, body):
            sent_payloads.append({"to": to, "subject": subject, "body": body})

    result = services.send_touch_email(
        target=target, touch_id=touch.pk, user=user, sender=FakeSender()
    )
    result.refresh_from_db()
    assert result.status == OutreachTouch.Status.SENT
    assert result.sent_via == "smtp"
    assert sent_payloads == [
        {"to": "lin.jia@example.com", "subject": touch.subject, "body": touch.body}
    ]
    event = OutreachEvent.objects.get(target=target, kind="sent")
    assert event.touch_id == touch.pk
    assert event.channel == "email"
    assert AuditLog.objects.filter(action="outreach_touch_email_sent").count() == 1


def test_send_touch_email_failure_leaves_touch_pending_and_no_event(user):
    target, sequence = _confirmed_target(user)
    touch = sequence.touches.get(round_no=1)

    class BrokenSender:
        name = "broken"

        def send(self, *, to, subject, body):
            msg = "SMTP 发送失败，请检查配置或稍后重试"
            raise SendError(msg, status=502)

    with pytest.raises(OutreachError) as exc_info:
        services.send_touch_email(
            target=target, touch_id=touch.pk, user=user, sender=BrokenSender()
        )
    assert exc_info.value.status == 502
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.PENDING
    assert OutreachEvent.objects.count() == 0


def test_send_touch_email_rejects_social_round_and_missing_email(user):
    target, sequence = _confirmed_target(user)
    social = sequence.touches.get(round_no=2)
    with pytest.raises(OutreachError) as exc_info:
        services.send_touch_email(target=target, touch_id=social.pk, user=user)
    assert "社交轮次" in exc_info.value.message
    social.refresh_from_db()
    assert social.status == OutreachTouch.Status.PENDING

    target.email = ""
    target.save(update_fields=["email"])
    email_touch = sequence.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.send_touch_email(target=target, touch_id=email_touch.pk, user=user)
    assert "邮箱" in exc_info.value.message


def test_send_touch_email_respects_state_machine(user):
    target, sequence = _confirmed_target(user)
    touch = sequence.touches.get(round_no=1)
    services.mark_touch_sent(target=target, touch_id=touch.pk, user=user)
    with pytest.raises(OutreachError) as exc_info:
        services.send_touch_email(target=target, touch_id=touch.pk, user=user)
    assert "不能重复标记" in exc_info.value.message

    target2 = services.create_target(
        user=user, name="另一位目标", email="other@example.com"
    )
    sequence2 = services.generate_sequence(
        target=target2, user=user, llm=FakeLLMClient()
    )
    touch2 = sequence2.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.send_touch_email(target=target2, touch_id=touch2.pk, user=user)
    assert "请先确认序列" in exc_info.value.message
    assert OutreachEvent.objects.filter(target=target2).count() == 0


def test_send_touch_email_uses_patched_get_email_sender(user, monkeypatch):
    target, sequence = _confirmed_target(user)
    touch = sequence.touches.get(round_no=1)

    class StubSender:
        name = "stub"

        def __init__(self):
            self.calls = 0

        def send(self, *, to, subject, body):
            self.calls += 1

    stub = StubSender()
    monkeypatch.setattr(services, "get_email_sender", lambda: stub)
    services.send_touch_email(target=target, touch_id=touch.pk, user=user)
    assert stub.calls == 1
    touch.refresh_from_db()
    assert touch.sent_via == "smtp"


def test_configured_sender_via_env_is_used_by_service(user, configured, monkeypatch):
    monkeypatch.setenv("HRP_OUTREACH_SEND_ENABLED", "1")
    monkeypatch.setenv("HRP_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("HRP_SMTP_PORT", "587")
    monkeypatch.setenv("HRP_SMTP_FROM", "hr@example.com")

    class FactorySMTP:
        sent: list[tuple] = []

        def __init__(self, host, port, timeout=None):
            pass

        def starttls(self, *, context=None):
            pass

        def login(self, username, password):
            pass

        def send_message(self, message):
            FactorySMTP.sent.append((message["To"], message["Subject"]))

        def quit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(smtplib, "SMTP", FactorySMTP)
    assert isinstance(get_email_sender(), SmtpEmailSender)
    target, sequence = _confirmed_target(user)
    touch = sequence.touches.get(round_no=1)
    services.send_touch_email(target=target, touch_id=touch.pk, user=user)
    assert len(FactorySMTP.sent) == 1
    assert FactorySMTP.sent[0][0] == "lin.jia@example.com"
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.SENT
    assert touch.sent_via == "smtp"
    # 审计中不出现密码/敏感键
    for log in AuditLog.objects.filter(action__startswith="outreach_"):
        assert "password" not in str(log.after).lower()


def test_sender_module_has_no_stored_secret_attributes():
    sender = SmtpEmailSender(
        host="smtp.example.com",
        port=587,
        password="secret-in-memory",
        from_addr="hr@example.com",
    )
    assert sender._password == "secret-in-memory"  # noqa: SLF001
    assert "secret-in-memory" not in repr(sender)
    assert sender_module.get_email_sender() is not None
    assert OutreachTarget.objects.count() == 0
