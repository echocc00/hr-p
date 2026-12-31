# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

from http import HTTPStatus

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.long_tasks import long_task_slot
from hrp.outreach import lookup_services
from hrp.outreach import services
from hrp.outreach.errors import OutreachError
from hrp.outreach.models import OutreachEvent
from hrp.outreach.models import OutreachLookupCandidate
from hrp.outreach.models import OutreachLookupRun
from hrp.outreach.models import OutreachTarget
from hrp.outreach.models import OutreachTouch

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        "HRP_LLM_BASE_URL",
        "HRP_CONTACT_PROVIDER",
        "HRP_CONTACT_PROVIDER_BASE_URL",
        "HRP_CONTACT_PROVIDER_API_KEY",
        "HRP_CONTACT_PROVIDER_TIMEOUT",
        "HRP_PDL_API_KEY",
        "HRP_PDL_BASE_URL",
        "HRP_PDL_TIMEOUT",
        "HRP_LEAD_SEARCH_PROVIDER",
        "HRP_LEAD_SEARCH_BASE_URL",
        "HRP_LEAD_SEARCH_API_KEY",
        "HRP_LEAD_SEARCH_TIMEOUT",
        "HRP_MAIGRET_BIN",
        "HRP_OUTREACH_SEND_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east-lookup-view")
    team_b = Team.objects.create(name="华北一组", code="north-lookup-view")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    return {"team_a": team_a, "team_b": team_b, "user": user, "other": other}


def _target(org, **overrides) -> OutreachTarget:
    fields = {"user": org["user"], "name": "周明"}
    fields.update(overrides)
    return services.create_target(**fields)


def _candidate(target, **overrides) -> OutreachLookupCandidate:
    fields = {
        "source": "third_party",
        "provider": "fake_demo",
        "kind": "email",
        "value": "new@example.com",
        "label": "演示邮箱",
    }
    fields.update(overrides)
    return OutreachLookupCandidate.objects.create(target=target, **fields)


def test_anonymous_redirected_to_login_without_writes(client, org):
    target = _target(org)
    candidate = _candidate(target)
    urls = [
        reverse("workbench:outreach_lookup_run", args=[target.pk]),
        reverse("workbench:outreach_lookup_adopt", args=[target.pk, candidate.pk]),
        reverse("workbench:outreach_lookup_dismiss", args=[target.pk, candidate.pk]),
    ]
    for url in urls:
        response = client.post(url, {"sources": ["third_party"]})
        assert response.status_code == HTTPStatus.FOUND, url
        assert "/login/" in response["Location"]
    assert OutreachLookupRun.objects.count() == 0
    candidate.refresh_from_db()
    assert candidate.status == "pending"


def test_cross_scope_post_403_audit_and_no_write(client, org):
    target = _target(org)
    candidate = _candidate(target)
    client.force_login(org["other"])
    before_denied = AuditLog.objects.filter(action="permission_denied").count()
    responses = [
        client.post(
            reverse("workbench:outreach_lookup_run", args=[target.pk]),
            {"sources": ["third_party"]},
        ),
        client.post(
            reverse("workbench:outreach_lookup_adopt", args=[target.pk, candidate.pk])
        ),
        client.post(
            reverse("workbench:outreach_lookup_dismiss", args=[target.pk, candidate.pk])
        ),
    ]
    for response in responses:
        assert response.status_code == HTTPStatus.FORBIDDEN
    after_denied = AuditLog.objects.filter(action="permission_denied").count()
    assert after_denied >= before_denied + 3
    assert OutreachLookupRun.objects.count() == 0
    candidate.refresh_from_db()
    assert candidate.status == "pending"
    target.refresh_from_db()
    assert target.email == ""


def test_missing_target_returns_404(client, org):
    client.force_login(org["user"])
    for url in [
        reverse("workbench:outreach_lookup_run", args=[999999]),
        reverse("workbench:outreach_lookup_adopt", args=[999999, 1]),
        reverse("workbench:outreach_lookup_dismiss", args=[999999, 1]),
    ]:
        response = client.post(url, {"sources": ["third_party"]})
        assert response.status_code == HTTPStatus.NOT_FOUND, url


def test_detail_renders_lookup_panel_and_keeps_existing_hooks(client, org):
    target = _target(org)
    client.force_login(org["user"])
    response = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    assert "data-outreach-lookup" in html
    assert "自动查找联系方式" in html
    assert "data-lookup-form" in html
    for source in ("public_web", "third_party", "social"):
        assert f'value="{source}"' in html
        assert f'id="lookup-source-{source}"' in html
    assert "checked" in html
    assert "data-lookup-provider-status" in html
    assert "未配置第三方数据服务" in html
    assert "data-lookup-search-provider-status" in html
    assert "公开搜索：本地夹具（fake，未配置真实搜索）" in html
    assert "data-lookup-empty" in html
    assert "data-lookup-candidates" not in html
    assert "系统不会自动抓取社交平台或猜测联系方式" not in html
    assert "自动查找结果只作为待人工核实候选" in html
    for hook in (
        "data-target-status",
        "data-fact-form",
        "data-generate-form",
        "data-reply-form",
        "data-phone-form",
        "data-decline-form",
        "data-social-profiles",
    ):
        assert hook in html


def test_detail_shows_configured_bocha_search_provider_status(client, org, monkeypatch):
    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "bocha")
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "bocha-secret")
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    target = _target(org)
    client.force_login(org["user"])
    response = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    assert "data-lookup-search-provider-status" in html
    assert "公开搜索：博查（bocha）" in html
    assert "bocha-secret" not in html


def test_run_lookup_rejects_empty_or_invalid_sources(client, org):
    target = _target(org)
    client.force_login(org["user"])
    url = reverse("workbench:outreach_lookup_run", args=[target.pk])
    response = client.post(url, {})
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "请至少选择一种查找来源" in response.content.decode()
    response = client.post(url, {"sources": ["bogus"]})
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "不支持的查找来源" in response.content.decode()
    assert OutreachLookupRun.objects.count() == 0
    assert OutreachLookupCandidate.objects.count() == 0


def test_run_lookup_rejects_when_long_task_slots_full(client, org, monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    target = _target(org)
    client.force_login(org["user"])
    url = reverse("workbench:outreach_lookup_run", args=[target.pk])
    cache.clear()
    with long_task_slot():
        response = client.post(url, {"sources": ["third_party"]})
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in response.content.decode()
    assert OutreachLookupRun.objects.count() == 0


def test_run_lookup_unconfigured_third_party_renders_readable_error(client, org):
    target = _target(org)
    client.force_login(org["user"])
    url = reverse("workbench:outreach_lookup_run", args=[target.pk])
    response = client.post(url, {"sources": ["third_party"]})
    assert response.status_code == HTTPStatus.FOUND
    assert "notice=lookup_run" in response["Location"]
    detail = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=lookup_run"
    )
    html = detail.content.decode()
    assert "自动查找已完成" in html
    assert "data-lookup-run" in html
    assert "未配置第三方数据服务" in html
    assert 'data-lookup-error-source="third_party"' in html
    assert "data-lookup-candidate" not in html
    assert OutreachLookupCandidate.objects.count() == 0
    assert OutreachLookupRun.objects.count() == 1


def test_run_lookup_with_fake_provider_renders_candidates(client, org, monkeypatch):
    monkeypatch.setenv("HRP_CONTACT_PROVIDER", "fake")
    target = _target(org, name="周明")
    client.force_login(org["user"])
    url = reverse("workbench:outreach_lookup_run", args=[target.pk])
    response = client.post(url, {"sources": ["third_party"]})
    assert response.status_code == HTTPStatus.FOUND
    assert "notice=lookup_run" in response["Location"]
    assert OutreachLookupRun.objects.count() == 1
    assert OutreachLookupCandidate.objects.filter(target=target).count() == 3
    assert AuditLog.objects.filter(action="outreach_lookup_run").count() == 1

    detail = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=lookup_run"
    )
    html = detail.content.decode()
    assert html.count("data-lookup-candidate ") == 3
    assert "data-candidate-demo" in html
    assert "演示数据" in html
    assert 'data-candidate-kind="email"' in html
    assert 'data-candidate-source="third_party"' in html
    assert "采纳邮箱" in html
    assert "data-lookup-adopt-form" in html
    assert "data-lookup-dismiss-form" in html
    assert "待核实" in html
    assert "fake_demo" in html
    assert "data-lookup-empty" not in html


def test_run_lookup_public_web_ssrf_error_is_rendered(client, org):
    target = _target(org, name="周明")
    client.force_login(org["user"])
    url = reverse("workbench:outreach_lookup_run", args=[target.pk])
    response = client.post(
        url,
        {"sources": ["public_web"], "public_urls": "http://127.0.0.1:8000/internal"},
    )
    assert response.status_code == HTTPStatus.FOUND
    detail = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    html = detail.content.decode()
    assert 'data-lookup-error-source="public_web"' in html
    assert "仅支持公网" in html
    assert OutreachLookupCandidate.objects.count() == 0
    assert OutreachLookupRun.objects.count() == 1


def test_adopt_candidates_via_view(client, org):
    client.force_login(org["user"])
    target = _target(org)
    email = _candidate(target, kind="email", value="new@example.com")
    linkedin = _candidate(
        target,
        kind="linkedin",
        value="https://www.linkedin.com/in/zhouming-demo",
        label="领英",
    )
    social = _candidate(
        target,
        kind="social",
        value="https://x.com/zhouming_demo",
        label="X（Twitter）",
    )
    for candidate, expected_notice in (
        (email, "lookup_adopt"),
        (linkedin, "lookup_adopt"),
        (social, "lookup_adopt"),
    ):
        response = client.post(
            reverse("workbench:outreach_lookup_adopt", args=[target.pk, candidate.pk])
        )
        assert response.status_code == HTTPStatus.FOUND
        assert f"notice={expected_notice}" in response["Location"]
    target.refresh_from_db()
    assert target.email == "new@example.com"
    assert target.linkedin_url == "https://www.linkedin.com/in/zhouming-demo"
    assert target.social_profiles == [
        {"platform": "X（Twitter）", "url": "https://x.com/zhouming_demo"}
    ]
    detail = client.get(
        reverse("workbench:outreach_detail", args=[target.pk]) + "?notice=lookup_adopt"
    )
    html = detail.content.decode()
    assert "候选已采纳并写入目标" in html
    assert "data-lookup-processed" in html
    assert "已采纳" in html
    assert "data-social-profile-link" in html
    assert "X（Twitter）" in html
    assert "data-lookup-empty" in html


def test_adopt_phone_via_view_stops_touches(client, org):
    client.force_login(org["user"])
    target = _target(org, name="陈岚")
    sequence = services.generate_sequence(target=target, user=org["user"])
    services.confirm_sequence(target=target, sequence_id=sequence.pk, user=org["user"])
    phone = _candidate(
        target,
        kind="phone",
        value="+86 138 0000 1234",
        label="演示电话",
    )
    response = client.post(
        reverse("workbench:outreach_lookup_adopt", args=[target.pk, phone.pk])
    )
    assert response.status_code == HTTPStatus.FOUND
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.PHONE_OBTAINED
    assert target.phone == "+86 138 0000 1234"
    assert target.phone_obtained_at is not None
    touches = list(OutreachTouch.objects.filter(target=target))
    assert touches
    assert all(t.status == "skipped" for t in touches)
    assert OutreachEvent.objects.filter(
        target=target, kind=OutreachEvent.Kind.PHONE_OBTAINED
    ).exists()
    detail = client.get(reverse("workbench:outreach_detail", args=[target.pk]))
    html = detail.content.decode()
    assert 'data-target-status="phone_obtained"' in html
    assert "data-target-stopped" in html
    assert "data-phone" in html
    assert "+86 138 0000 1234" in html
    assert "data-touch-status-badge" in html
    send_url = reverse("workbench:outreach_touch_send", args=[target.pk, touches[0].pk])
    send_response = client.post(send_url)
    assert send_response.status_code == HTTPStatus.BAD_REQUEST
    assert "目标已停止触达" in send_response.content.decode()


def test_dismiss_via_view_and_dismissed_cannot_be_adopted(client, org):
    client.force_login(org["user"])
    target = _target(org)
    candidate = _candidate(target, value="keep@example.com")
    response = client.post(
        reverse("workbench:outreach_lookup_dismiss", args=[target.pk, candidate.pk])
    )
    assert response.status_code == HTTPStatus.FOUND
    assert "notice=lookup_dismiss" in response["Location"]
    candidate.refresh_from_db()
    assert candidate.status == "dismissed"
    assert (
        AuditLog.objects.filter(action="outreach_lookup_candidate_dismiss").count() == 1
    )
    detail = client.get(
        reverse("workbench:outreach_detail", args=[target.pk])
        + "?notice=lookup_dismiss"
    )
    html = detail.content.decode()
    assert "候选已忽略" in html
    assert "data-lookup-processed-item" in html
    assert "已忽略" in html
    assert "data-lookup-empty" in html

    adopt = client.post(
        reverse("workbench:outreach_lookup_adopt", args=[target.pk, candidate.pk])
    )
    assert adopt.status_code == HTTPStatus.BAD_REQUEST
    assert "该候选已忽略，不能采纳" in adopt.content.decode()
    target.refresh_from_db()
    assert target.email == ""


def test_cross_target_candidate_returns_404(client, org):
    client.force_login(org["user"])
    target = _target(org, name="周明")
    other_target = _target(org, name="陈岚")
    candidate = _candidate(target)
    response = client.post(
        reverse("workbench:outreach_lookup_adopt", args=[other_target.pk, candidate.pk])
    )
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "候选不存在" in response.content.decode()
    candidate.refresh_from_db()
    assert candidate.status == "pending"
    dismiss = client.post(
        reverse(
            "workbench:outreach_lookup_dismiss", args=[other_target.pk, candidate.pk]
        )
    )
    assert dismiss.status_code == HTTPStatus.NOT_FOUND
    assert "候选不存在" in dismiss.content.decode()


def test_declined_target_adopt_rejected_via_view(client, org):
    client.force_login(org["user"])
    target = _target(org)
    services.record_declined(target=target, user=org["user"], note="暂不考虑")
    candidate = _candidate(target)
    response = client.post(
        reverse("workbench:outreach_lookup_adopt", args=[target.pk, candidate.pk])
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "目标已拒绝，不能采纳联系方式" in response.content.decode()
    target.refresh_from_db()
    assert target.email == ""
    candidate.refresh_from_db()
    assert candidate.status == "pending"


def test_service_errors_are_re_raised_readable(org):
    target = _target(org)
    candidate = _candidate(target)
    lookup_services.dismiss_candidate(
        target=target, candidate_id=candidate.pk, user=org["user"]
    )
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=candidate.pk, user=org["user"]
        )
    assert excinfo.value.message == "该候选已忽略，不能采纳"


def test_run_lookup_public_web_fail_closed_returns_readable_error(client, org):
    target = _target(org)
    client.force_login(org["user"])
    url = reverse("workbench:outreach_lookup_run", args=[target.pk])
    with override_settings(ALLOW_FAKE_PROVIDERS=False):
        response = client.post(url, {"sources": ["public_web"]})
    assert response.status_code == HTTPStatus.FOUND
    run = OutreachLookupRun.objects.filter(target=target).latest("id")
    assert len(run.errors) == 1
    assert "未配置真实公开搜索服务" in run.errors[0]["message"]
    assert "HRP_ALLOW_FAKE=1" in run.errors[0]["message"]
