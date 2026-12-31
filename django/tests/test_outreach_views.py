# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

from http import HTTPStatus

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.long_tasks import long_task_slot
from hrp.outreach import services
from hrp.outreach.models import OutreachEvent
from hrp.outreach.models import OutreachFact
from hrp.outreach.models import OutreachSequence
from hrp.outreach.models import OutreachTarget
from hrp.outreach.models import OutreachTouch

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        "HRP_LLM_BASE_URL",
        "HRP_OUTREACH_SEND_ENABLED",
        "HRP_SMTP_HOST",
        "HRP_SMTP_PORT",
        "HRP_SMTP_USER",
        "HRP_SMTP_PASSWORD",
        "HRP_SMTP_FROM",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east-view")
    team_b = Team.objects.create(name="华北一组", code="north-view")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    return {"team_a": team_a, "team_b": team_b, "user": user, "other": other}


def _target(org, **overrides) -> OutreachTarget:
    fields = {
        "user": org["user"],
        "name": "林嘉",
        "company": "某新能源科技",
        "position": "算法负责人",
        "email": "lin.jia@example.com",
        "linkedin_url": "https://www.linkedin.com/in/linjia-demo",
        "github_url": "https://github.com/linjia-demo",
    }
    fields.update(overrides)
    return services.create_target(**fields)


def _fact(target, user) -> OutreachFact:
    return services.add_fact(
        target=target,
        user=user,
        title="公开演讲：电池寿命预测模型",
        content="在峰会分享电池寿命预测模型，强调工程落地。",
        source_url="https://example.com/news/linjia-talk",
        credibility="high",
    )


def _generated(org, target=None):
    target = target or _target(org)
    sequence = services.generate_sequence(target=target, user=org["user"])
    return target, sequence


def _confirmed(org, target=None):
    target, sequence = _generated(org, target)
    services.confirm_sequence(target=target, sequence_id=sequence.pk, user=org["user"])
    target.refresh_from_db()
    return target, sequence


# ── 权限 ────────────────────────────────────────────────────────────────────


def test_anonymous_redirected_to_login(client, org):
    target, sequence = _confirmed(org)
    fact = _fact(target, org["user"])
    touch = sequence.touches.get(round_no=1)
    for url in [
        reverse("workbench:outreach_list"),
        reverse("workbench:outreach_new"),
        reverse("workbench:outreach_detail", args=[target.pk]),
    ]:
        response = client.get(url)
        assert response.status_code == HTTPStatus.FOUND, url
        assert "/login/" in response["Location"]
    post_urls = [
        reverse("workbench:outreach_new"),
        reverse("workbench:outreach_fact_add", args=[target.pk]),
        reverse("workbench:outreach_fact_delete", args=[target.pk, fact.pk]),
        reverse("workbench:outreach_generate", args=[target.pk]),
        reverse("workbench:outreach_touch_edit", args=[target.pk, touch.pk]),
        reverse("workbench:outreach_sequence_confirm", args=[target.pk, sequence.pk]),
        reverse("workbench:outreach_touch_send", args=[target.pk, touch.pk]),
        reverse("workbench:outreach_touch_email_send", args=[target.pk, touch.pk]),
        reverse("workbench:outreach_reply", args=[target.pk]),
        reverse("workbench:outreach_phone", args=[target.pk]),
        reverse("workbench:outreach_decline", args=[target.pk]),
    ]
    before = (
        OutreachTarget.objects.count(),
        OutreachFact.objects.count(),
        OutreachSequence.objects.count(),
        OutreachTouch.objects.count(),
        OutreachEvent.objects.count(),
    )
    for url in post_urls:
        response = client.post(url, {})
        assert response.status_code == HTTPStatus.FOUND, url
        assert "/login/" in response["Location"]
    after = (
        OutreachTarget.objects.count(),
        OutreachFact.objects.count(),
        OutreachSequence.objects.count(),
        OutreachTouch.objects.count(),
        OutreachEvent.objects.count(),
    )
    assert before == after


def test_cross_scope_gets_403_audit_and_no_write(client, org):
    target, sequence = _confirmed(org)
    touch = sequence.touches.get(round_no=1)
    client.force_login(org["other"])

    response = client.get(reverse("workbench:outreach_list"))
    assert response.status_code == HTTPStatus.OK
    assert "林嘉" not in response.content.decode()

    response = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    assert response.status_code == HTTPStatus.FORBIDDEN

    before_denied = AuditLog.objects.filter(action="permission_denied").count()
    response = client.post(
        reverse("workbench:outreach_touch_send", args=[target.pk, touch.pk]), {}
    )
    assert response.status_code == HTTPStatus.FORBIDDEN
    after_denied = AuditLog.objects.filter(action="permission_denied").count()
    assert after_denied > before_denied
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.PENDING
    assert OutreachEvent.objects.count() == 0


def test_missing_target_returns_404(client, org):
    client.force_login(org["user"])
    for url in [
        reverse("workbench:outreach_detail", args=[999999]),
        reverse("workbench:outreach_generate", args=[999999]),
        reverse("workbench:outreach_phone", args=[999999]),
    ]:
        response = (
            client.post(url) if "generate" in url or "phone" in url else client.get(url)
        )
        assert response.status_code == HTTPStatus.NOT_FOUND, url


# ── 列表 / 新建 ─────────────────────────────────────────────────────────────


def test_list_stats_filters_and_hooks(client, org):
    target = _target(org)
    other_target = _target(org, name="未触达目标", company="星河科技")
    services.record_phone_obtained(target=target, user=org["user"], phone="13800000000")
    client.force_login(org["user"])

    response = client.get(reverse("workbench:outreach_list"))
    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    assert "data-outreach-stats" in html
    assert 'data-total="2"' in html
    assert 'data-phone-obtained="1"' in html
    assert f'data-target-id="{target.pk}"' in html
    assert 'data-target-status="phone_obtained"' in html
    assert "观察性转化 50.0%" in html
    assert "新建目标" in html
    assert f'data-target-id="{other_target.pk}"' in html

    response = client.get(
        reverse("workbench:outreach_list"), {"status": "phone_obtained"}
    )
    html = response.content.decode()
    assert "林嘉" in html
    assert f'data-target-id="{other_target.pk}"' not in html

    response = client.get(reverse("workbench:outreach_list"), {"q": "星河"})
    html = response.content.decode()
    assert "未触达目标" in html
    assert f'data-target-id="{target.pk}"' not in html


def test_new_target_form_validation_and_creation(client, org):
    client.force_login(org["user"])
    response = client.get(reverse("workbench:outreach_new"))
    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    assert "data-target-form" in html
    assert 'action="/outreach/new/"' in html

    response = client.post(
        reverse("workbench:outreach_new"),
        {"name": "林嘉", "email": "not-an-email"},
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    html = response.content.decode()
    assert "邮箱格式不正确" in html
    assert 'value="林嘉"' in html
    assert OutreachTarget.objects.count() == 0

    response = client.post(
        reverse("workbench:outreach_new"),
        {
            "name": "林嘉",
            "company": "某新能源科技",
            "position": "算法负责人",
            "email": "lin.jia@example.com",
            "linkedin_url": "https://www.linkedin.com/in/linjia-demo",
            "github_url": "https://github.com/linjia-demo",
            "notes": "演示目标",
        },
    )
    assert response.status_code == HTTPStatus.FOUND
    target = OutreachTarget.objects.get()
    assert response["Location"] == (
        reverse("workbench:outreach_detail", args=[target.pk])
        + "?notice=target_created"
    )
    assert target.owner == org["user"]
    assert target.team == org["team_a"]


# ── 详情 / 事实 ─────────────────────────────────────────────────────────────


def test_detail_hooks_and_fact_add_delete(client, org):
    target = _target(org)
    client.force_login(org["user"])
    response = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    for hook in (
        'data-target-id="',
        'data-target-status="new"',
        "data-fact-form",
        "data-generate-form",
        "data-reply-form",
        "data-phone-form",
        "data-decline-form",
        "data-phone>",
    ):
        assert hook in html, hook
    assert "固定 4 轮节奏" in html

    response = client.post(
        reverse("workbench:outreach_fact_add", args=[target.pk]),
        {"title": "", "content": "内容", "credibility": "high"},
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "请填写事实标题" in response.content.decode()
    assert OutreachFact.objects.count() == 0

    response = client.post(
        reverse("workbench:outreach_fact_add", args=[target.pk]),
        {
            "title": "公开演讲：电池寿命预测模型",
            "content": "在峰会分享电池寿命预测模型。",
            "source_url": "https://example.com/news/linjia-talk",
            "credibility": "high",
        },
    )
    assert response.status_code == HTTPStatus.FOUND
    fact = OutreachFact.objects.get()
    assert response["Location"].endswith("?notice=fact_add")
    detail = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=fact_add"
    )
    html = detail.content.decode()
    assert "事实素材已添加" in html
    assert "data-fact-id=" in html
    assert "公开演讲：电池寿命预测模型" in html

    response = client.post(
        reverse("workbench:outreach_fact_delete", args=[target.pk, fact.pk]), {}
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=fact_delete")
    assert not OutreachFact.objects.filter(pk=fact.pk).exists()


# ── 生成 / 编辑 / 确认 / 发送 ───────────────────────────────────────────────


def test_generate_renders_rounds_and_basis(client, org):
    target = _target(org)
    fact = _fact(target, org["user"])
    client.force_login(org["user"])

    response = client.post(reverse("workbench:outreach_generate", args=[target.pk]))
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=generate")
    sequence = OutreachSequence.objects.get()
    html = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=generate"
    ).content.decode()
    assert "已生成 4 轮触达序列草稿" in html
    assert f'data-sequence-id="{sequence.pk}"' in html
    assert 'data-sequence-status="draft"' in html
    for round_no in range(1, 5):
        assert f'data-touch-round="{round_no}"' in html
    assert 'data-touch-day="1"' in html
    assert 'data-touch-day="3"' in html
    assert 'data-touch-day="5"' in html
    assert 'data-touch-day="7"' in html
    assert 'data-touch-channel="email"' in html
    assert 'data-touch-channel="linkedin"' in html
    assert html.count("data-touch-edit-form") == 4
    assert "data-touch-basis" in html
    assert fact.title in html
    assert "F999" not in html
    assert "data-sequence-confirm-form" in html
    assert "data-basis-generic" not in html


def test_generate_without_facts_shows_generic_basis(client, org):
    target = _target(org)
    client.force_login(org["user"])
    client.post(reverse("workbench:outreach_generate", args=[target.pk]))
    html = client.get(
        reverse("workbench:outreach_detail", args=[target.pk])
    ).content.decode()
    assert "data-basis-generic" in html
    assert "通用（无事实依据）" in html


def test_edit_touch_persists_and_rejects_invalid(client, org):
    target, sequence = _generated(org)
    touch = sequence.touches.get(round_no=1)
    client.force_login(org["user"])

    response = client.post(
        reverse("workbench:outreach_touch_edit", args=[target.pk, touch.pk]),
        {
            "angle": "新角度",
            "subject": "新标题",
            "subject_alt": "新备选",
            "body": "新正文内容",
            "cta": "新 CTA",
        },
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=touch_edit")
    touch.refresh_from_db()
    assert touch.body == "新正文内容"
    html = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=touch_edit"
    ).content.decode()
    assert "触达轮次已保存" in html
    assert "新正文内容" in html

    response = client.post(
        reverse("workbench:outreach_touch_edit", args=[target.pk, touch.pk]),
        {
            "angle": "角度",
            "subject": "",
            "body": "正文",
            "cta": "CTA",
        },
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "邮件轮次必须填写标题" in response.content.decode()


def test_confirm_and_mark_sent_with_duplicate_guard(client, org):
    target, sequence = _generated(org)
    touch1 = sequence.touches.get(round_no=1)
    touch2 = sequence.touches.get(round_no=2)
    client.force_login(org["user"])

    response = client.post(
        reverse("workbench:outreach_sequence_confirm", args=[target.pk, sequence.pk])
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=confirm")
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.ACTIVE
    html = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=confirm"
    ).content.decode()
    assert 'data-sequence-status="confirmed"' in html
    assert "data-touch-send-form" in html
    assert "data-touch-email-send-form" in html
    assert "data-touch-edit-form" not in html

    response = client.post(
        reverse("workbench:outreach_touch_send", args=[target.pk, touch1.pk])
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=sent")
    touch1.refresh_from_db()
    assert touch1.status == OutreachTouch.Status.SENT
    assert touch1.sent_via == "manual"
    assert OutreachEvent.objects.filter(kind="sent").count() == 1

    response = client.post(
        reverse("workbench:outreach_touch_send", args=[target.pk, touch1.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "不能重复标记" in response.content.decode()
    assert OutreachEvent.objects.filter(kind="sent").count() == 1

    # SMTP 默认关闭：返回 400 可读提示且不写事件、不改 touch
    response = client.post(
        reverse("workbench:outreach_touch_email_send", args=[target.pk, touch1.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    touch1.refresh_from_db()
    assert touch1.status == OutreachTouch.Status.SENT

    response = client.post(
        reverse("workbench:outreach_touch_send", args=[target.pk, touch2.pk])
    )
    assert response.status_code == HTTPStatus.FOUND
    # 社交轮次不可走 SMTP
    response = client.post(
        reverse("workbench:outreach_touch_email_send", args=[target.pk, touch2.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_email_send_default_disabled_shows_banner_and_no_event(client, org):
    target, sequence = _confirmed(org)
    touch = sequence.touches.get(round_no=1)
    client.force_login(org["user"])
    response = client.post(
        reverse("workbench:outreach_touch_email_send", args=[target.pk, touch.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    html = response.content.decode()
    assert "邮件发送默认关闭" in html
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.PENDING
    assert OutreachEvent.objects.count() == 0


def test_unconfirmed_send_rejected(client, org):
    target, sequence = _generated(org)
    touch = sequence.touches.get(round_no=1)
    client.force_login(org["user"])
    response = client.post(
        reverse("workbench:outreach_touch_send", args=[target.pk, touch.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "请先确认序列" in response.content.decode()
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.PENDING


# ── 结果记录 ────────────────────────────────────────────────────────────────


def test_record_phone_obtained_stops_touches_and_updates_stats(client, org):
    target, sequence = _confirmed(org)
    touch1 = sequence.touches.get(round_no=1)
    touch3 = sequence.touches.get(round_no=3)
    client.force_login(org["user"])

    client.post(reverse("workbench:outreach_touch_send", args=[target.pk, touch1.pk]))

    response = client.post(
        reverse("workbench:outreach_phone", args=[target.pk]), {"phone": ""}
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "有效的电话号码" in response.content.decode()
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.ACTIVE

    response = client.post(
        reverse("workbench:outreach_phone", args=[target.pk]),
        {"phone": "138-0000-0000", "note": "约了周五沟通"},
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=phone_obtained")
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.PHONE_OBTAINED
    assert target.phone == "138-0000-0000"
    statuses = list(
        sequence.touches.order_by("round_no").values_list("status", flat=True)
    )
    assert statuses == ["sent", "skipped", "skipped", "skipped"]
    html = client.get(
        reverse("workbench:outreach_detail", args=[target.pk])
        + "?notice=phone_obtained"
    ).content.decode()
    assert 'data-target-status="phone_obtained"' in html
    assert "138-0000-0000" in html
    assert "data-target-stopped" in html
    assert "data-touch-send-form" not in html
    assert "data-generate-form" not in html
    assert 'data-event-kind="phone_obtained"' in html

    response = client.post(
        reverse("workbench:outreach_touch_send", args=[target.pk, touch3.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "已停止触达" in response.content.decode()

    home = client.get(reverse("workbench:home")).content.decode()
    assert 'data-outreach-total="1"' in home
    assert 'data-outreach-phone="1"' in home


def test_record_reply_and_decline(client, org):
    target, sequence = _confirmed(org)
    client.force_login(org["user"])
    response = client.post(
        reverse("workbench:outreach_reply", args=[target.pk]), {"note": "对方回复了"}
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=reply")
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.REPLIED
    assert sequence.touches.filter(status="skipped").count() == 4
    assert OutreachEvent.objects.filter(kind="reply").count() == 1

    response = client.post(
        reverse("workbench:outreach_decline", args=[target.pk]), {"note": "暂不考虑"}
    )
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].endswith("?notice=declined")
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.DECLINED
    assert OutreachEvent.objects.filter(kind="declined").count() == 1


def test_cross_target_touch_and_fact_return_404(client, org):
    target_a, sequence_a = _generated(org)
    target_b = _target(org, name="目标 B")
    fact_a = _fact(target_a, org["user"])
    touch_a = sequence_a.touches.get(round_no=1)
    client.force_login(org["user"])

    response = client.post(
        reverse("workbench:outreach_touch_edit", args=[target_b.pk, touch_a.pk]),
        {
            "angle": "角度",
            "subject": "标题",
            "body": "正文",
            "cta": "CTA",
        },
    )
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "触达轮次不存在" in response.content.decode()

    response = client.post(
        reverse("workbench:outreach_fact_delete", args=[target_b.pk, fact_a.pk])
    )
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "事实素材不存在" in response.content.decode()
    assert OutreachFact.objects.filter(pk=fact_a.pk).exists()


# ── 导航 / 首页 / seed_demo ─────────────────────────────────────────────────


def test_nav_and_home_show_outreach_entry(client, org):
    target = _target(org)
    services.record_phone_obtained(target=target, user=org["user"], phone="13800000000")
    client.force_login(org["user"])
    html = client.get(reverse("workbench:home")).content.decode()
    assert "触达" in html
    assert 'href="/outreach/"' in html
    assert "data-home-outreach" in html
    assert 'data-outreach-total="1"' in html
    assert 'data-outreach-phone="1"' in html
    assert "打开触达工作台" in html


def test_seed_demo_refuses_when_debug_disabled_without_force():
    with pytest.raises(CommandError) as exc_info:
        call_command("seed_demo")
    assert "--force" in str(exc_info.value)
    assert not User.objects.filter(username="demo_admin").exists()


def test_seed_demo_is_idempotent_and_injects_outreach(org):
    call_command("seed_demo", "--force")
    call_command("seed_demo", "--force")
    team = Team.objects.get(code="east-1")
    consultant = User.objects.get(username="demo_consultant")
    target = OutreachTarget.objects.get(team=team, owner=consultant, name="林嘉")
    assert target.facts.count() == 2
    assert target.email == "lin.jia@example.com"
    assert target.status == OutreachTarget.Status.NEW


def test_detail_does_not_render_unsafe_urls_as_links(client, org):
    target = _target(org)
    OutreachTarget.objects.filter(pk=target.pk).update(
        linkedin_url="javascript:alert(1)",
        github_url="data:text/html,<script>alert(1)</script>",
    )
    client.force_login(org["user"])
    response = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    assert 'href="javascript:' not in html
    assert 'href="data:' not in html
    assert "javascript:alert(1)" in html


def test_generate_and_send_email_reject_when_long_task_slots_full(
    client, org, monkeypatch
):
    target, sequence = _confirmed(org)
    touch = sequence.touches.get(round_no=1)
    client.force_login(org["user"])
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    with long_task_slot():
        generate_response = client.post(
            reverse("workbench:outreach_generate", args=[target.pk])
        )
        send_response = client.post(
            reverse("workbench:outreach_touch_email_send", args=[target.pk, touch.pk])
        )
    assert generate_response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in generate_response.content.decode()
    assert send_response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in send_response.content.decode()
    touch.refresh_from_db()
    assert touch.status == OutreachTouch.Status.PENDING


def test_long_task_per_user_quota_applies_to_views(client, org, monkeypatch):
    target, _sequence = _confirmed(org)
    client.force_login(org["user"])
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "2")
    monkeypatch.setenv("HRP_LONG_TASK_MAX_PER_USER", "1")
    with long_task_slot(user=org["user"]):
        response = client.post(reverse("workbench:outreach_generate", args=[target.pk]))
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "单账号" in response.content.decode()


def test_generate_fail_closed_returns_readable_502(client, org):
    target = _target(org)
    client.force_login(org["user"])
    with override_settings(ALLOW_FAKE_PROVIDERS=False):
        response = client.post(reverse("workbench:outreach_generate", args=[target.pk]))
    assert response.status_code == HTTPStatus.BAD_GATEWAY
    html = response.content.decode()
    assert "未配置真实 LLM 网关" in html
    assert "HRP_ALLOW_FAKE=1" in html
    assert OutreachSequence.objects.filter(target=target).count() == 0
