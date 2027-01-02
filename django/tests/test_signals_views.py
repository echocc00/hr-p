# ruff: noqa: RUF001, RUF002, RUF003
"""工作台信号三页视图：列表/新建/详情/判断/审核/反馈/转线索 + 权限/404/槽满 429。"""

from __future__ import annotations

from http import HTTPStatus

import pytest
from django.core.cache import cache

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.llm import LLMError
from hrp.integrations.long_tasks import long_task_slot
from hrp.leads.models import LeadPost
from hrp.signals import services
from hrp.signals.models import MarketSignal
from hrp.signals.models import SignalAssessmentFeedback
from hrp.signals.models import SignalAssessmentRun

pytestmark = pytest.mark.django_db

MATERIAL = "某期货公司总部拟新设 AI 应用团队，公开招聘算法负责人。"
CLIENT_CONTEXT = "该客户属于我们想进入的目标客户。"


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    leader = User.objects.create_user(
        username="leader", team=team_a, data_scope=DataScope.TEAM
    )
    return {
        "team_a": team_a,
        "team_b": team_b,
        "user": user,
        "other": other,
        "leader": leader,
    }


class _BadLLM:
    name = "bad-llm"
    model = "bad-model"

    def chat_json(self, system: str, user: str):
        return {"limitations": "not-a-list"}


class _RaisingLLM:
    name = "raising-llm"
    model = "raising-model"

    def chat_json(self, system: str, user: str):
        msg = "模型网关不可用"
        raise LLMError(msg)


def _make_signal(org, **overrides) -> MarketSignal:
    fields = {
        "user": org["user"],
        "material": MATERIAL,
        "judgment_at": "2026-10-10",
        "client_context": CLIENT_CONTEXT,
    }
    fields.update(overrides)
    return services.create_signal(**fields)


def _make_run(org, signal=None) -> SignalAssessmentRun:
    signal = signal or _make_signal(org)
    return services.run_assessment(
        signal=signal,
        user=org["user"],
        llm=services.get_llm_client(),
    )


# ── 登录 / 权限 ─────────────────────────────────────────────────────────


def test_anonymous_redirected_to_login(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    get_urls = ["/signals/", "/signals/new/", f"/signals/{signal.pk}/"]
    for url in get_urls:
        r = client.get(url)
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url
    post_urls = [
        f"/signals/{signal.pk}/run/",
        f"/signals/{signal.pk}/runs/{run.pk}/review/",
        f"/signals/{signal.pk}/runs/{run.pk}/feedback/",
        f"/signals/{signal.pk}/runs/{run.pk}/convert-lead/",
    ]
    for url in post_urls:
        r = client.post(url, {})
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url
    assert SignalAssessmentRun.objects.count() == 1
    assert SignalAssessmentFeedback.objects.count() == 0


def test_cross_scope_detail_and_posts_are_403_and_audited(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["other"])
    r = client.get(f"/signals/{signal.pk}/")
    assert r.status_code == HTTPStatus.FORBIDDEN
    assert AuditLog.objects.filter(action="permission_denied").exists()

    before_runs = SignalAssessmentRun.objects.count()
    for url, data in [
        (f"/signals/{signal.pk}/run/", {}),
        (f"/signals/{signal.pk}/runs/{run.pk}/review/", {"decision": "adopted"}),
        (f"/signals/{signal.pk}/runs/{run.pk}/feedback/", {"feedback": "x"}),
        (f"/signals/{signal.pk}/runs/{run.pk}/convert-lead/", {}),
    ]:
        r = client.post(url, data)
        assert r.status_code == HTTPStatus.FORBIDDEN, url
    assert SignalAssessmentRun.objects.count() == before_runs
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING
    assert SignalAssessmentFeedback.objects.count() == 0
    assert LeadPost.objects.count() == 0


def test_missing_signal_and_cross_signal_run_are_404(client, org):
    signal_a = _make_signal(org)
    signal_b = _make_signal(org)
    run_b = _make_run(org, signal_b)
    client.force_login(org["user"])
    assert client.get("/signals/999999/").status_code == HTTPStatus.NOT_FOUND
    for url in [
        f"/signals/{signal_a.pk}/runs/{run_b.pk}/review/",
        f"/signals/{signal_a.pk}/runs/{run_b.pk}/feedback/",
        f"/signals/{signal_a.pk}/runs/{run_b.pk}/convert-lead/",
    ]:
        assert client.post(url, {}).status_code == HTTPStatus.NOT_FOUND, url
    run_b.refresh_from_db()
    assert run_b.review_status == SignalAssessmentRun.ReviewStatus.PENDING


# ── 列表 / 首页 / 导航 ───────────────────────────────────────────────────


def test_list_shows_stats_filter_and_empty_state(client, org):
    client.force_login(org["user"])
    r = client.get("/signals/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "市场信号" in body
    assert "暂无市场信号" in body or "没有" in body
    assert "data-new-signal" in body

    signal = _make_signal(org)
    r = client.get("/signals/")
    body = r.content.decode()
    assert f'data-signal-id="{signal.pk}"' in body
    assert 'data-signal-state="new"' in body
    assert "未判断" in body

    _make_run(org, signal)
    r = client.get("/signals/")
    body = r.content.decode()
    assert 'data-signal-state="pending_review"' in body
    assert "待审核" in body

    r = client.get("/signals/?status=pending_review")
    assert f'data-signal-id="{signal.pk}"' in r.content.decode()
    r = client.get("/signals/?status=adopted")
    assert f'data-signal-id="{signal.pk}"' not in r.content.decode()

    r = client.get("/signals/?q=不存在的关键词")
    assert f'data-signal-id="{signal.pk}"' not in r.content.decode()

    r = client.get("/signals/?q=AI 应用团队")
    assert f'data-signal-id="{signal.pk}"' in r.content.decode()


def test_other_scope_sees_empty_list(client, org):
    _make_signal(org)
    client.force_login(org["other"])
    r = client.get("/signals/")
    assert r.status_code == HTTPStatus.OK
    assert "data-signal-id=" not in r.content.decode()


def test_home_and_nav_mention_signals(client, org):
    _make_signal(org)
    client.force_login(org["user"])
    r = client.get("/")
    body = r.content.decode()
    assert "信号" in body
    assert "/signals/" in body


# ── 新建 ────────────────────────────────────────────────────────────────


def test_new_page_get_and_create_signal(client, org):
    client.force_login(org["user"])
    r = client.get("/signals/new/")
    assert r.status_code == HTTPStatus.OK
    assert "data-signal-new-form" in r.content.decode()

    r = client.post(
        "/signals/new/",
        {
            "material": MATERIAL,
            "judgment_at": "2026-10-10",
            "client_context": CLIENT_CONTEXT,
            "team_context": "",
        },
    )
    assert r.status_code == HTTPStatus.FOUND
    signal = MarketSignal.objects.get()
    assert r["Location"] == f"/signals/{signal.pk}/?notice=created"
    assert signal.source_items[0]["id"] == "S1"
    assert signal.source_items[1]["id"] == "S2"


def test_new_page_blank_material_400_and_preserves_input(client, org):
    client.force_login(org["user"])
    r = client.post("/signals/new/", {"material": "   ", "judgment_at": "2026-10-10"})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    body = r.content.decode()
    assert "线索原文" in body
    assert "2026-10-10" in body
    assert MarketSignal.objects.count() == 0


def test_new_page_too_long_material_400(client, org):
    client.force_login(org["user"])
    r = client.post("/signals/new/", {"material": "字" * 20001})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "20000" in r.content.decode()
    assert MarketSignal.objects.count() == 0


# ── 详情 / 判断 ─────────────────────────────────────────────────────────


def test_detail_shows_sources_and_run_button(client, org):
    signal = _make_signal(org)
    client.force_login(org["user"])
    r = client.get(f"/signals/{signal.pk}/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert f'data-signal-id="{signal.pk}"' in body
    assert MATERIAL in body
    assert "S1" in body
    assert "data-run-form" in body
    assert "开始判断" in body


def test_run_endpoint_generates_pending_review(client, org):
    signal = _make_signal(org)
    client.force_login(org["user"])
    r = client.post(f"/signals/{signal.pk}/run/")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/signals/{signal.pk}/?notice=run_generated"
    run = SignalAssessmentRun.objects.get(signal=signal)
    assert run.status == SignalAssessmentRun.Status.GENERATED
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING

    page = client.get(r["Location"]).content.decode()
    assert "待审核" in page
    assert 'data-run-status="generated_pending_review"' in page
    assert "data-run-adopt" in page
    assert "data-run-reject" in page
    assert "data-run-feedback" in page
    assert "这家公司是谁" in page or "这家公司是谁？" in page
    assert "data-convert-lead-form" not in page
    assert LeadPost.objects.count() == 0
    assert "待审核" in client.get("/signals/").content.decode()


def test_run_endpoint_marks_needs_revision_without_adopt_button(
    client, org, monkeypatch
):
    signal = _make_signal(org)
    client.force_login(org["user"])
    monkeypatch.setattr("hrp.signals.services.get_llm_client", _BadLLM)
    r = client.post(f"/signals/{signal.pk}/run/")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/signals/{signal.pk}/?notice=run_revision"
    run = SignalAssessmentRun.objects.get(signal=signal)
    assert run.status == SignalAssessmentRun.Status.NEEDS_REVISION
    page = client.get(r["Location"]).content.decode()
    assert "需修订" in page
    assert "结构错误" in page
    assert "data-run-adopt" not in page
    assert "data-convert-lead-form" not in page


def test_run_endpoint_marks_failed_without_adopt_button(client, org, monkeypatch):
    signal = _make_signal(org)
    client.force_login(org["user"])
    monkeypatch.setattr("hrp.signals.services.get_llm_client", _RaisingLLM)
    r = client.post(f"/signals/{signal.pk}/run/")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/signals/{signal.pk}/?notice=run_failed"
    run = SignalAssessmentRun.objects.get(signal=signal)
    assert run.status == SignalAssessmentRun.Status.FAILED
    page = client.get(r["Location"]).content.decode()
    assert "判断失败" in page
    assert "模型网关不可用" in page
    assert "data-run-adopt" not in page


def test_run_endpoint_slots_full_returns_429_without_calling_model(
    client, org, monkeypatch
):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    signal = _make_signal(org)
    client.force_login(org["user"])
    called: list[int] = []

    class _CountingLLM:
        name = "counting"
        model = "counting"

        def chat_json(self, system: str, user: str):
            called.append(1)
            return _BadLLM().chat_json(system, user)

    monkeypatch.setattr("hrp.signals.services.get_llm_client", _CountingLLM)
    cache.clear()
    with long_task_slot():
        r = client.post(f"/signals/{signal.pk}/run/")
    assert r.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in r.content.decode()
    assert called == []
    assert SignalAssessmentRun.objects.count() == 0


# ── 审核 ────────────────────────────────────────────────────────────────


def test_review_adopt_then_convert_form_visible(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/review/",
        {"decision": "adopted", "note": "同意跟进"},
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/signals/{signal.pk}/?notice=adopted"
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.ADOPTED
    assert run.review_note == "同意跟进"
    page = client.get(r["Location"]).content.decode()
    assert "已采纳" in page
    assert "data-convert-lead-form" in page
    assert "data-run-adopt" not in page
    assert LeadPost.objects.count() == 0


def test_review_reject(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/review/",
        {"decision": "rejected", "note": "不跟进"},
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/signals/{signal.pk}/?notice=rejected"
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.REJECTED
    page = client.get(r["Location"]).content.decode()
    assert "已驳回" in page
    assert "data-convert-lead-form" not in page


def test_review_twice_and_invalid_decision_are_400(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    url = f"/signals/{signal.pk}/runs/{run.pk}/review/"
    r = client.post(url, {"decision": "maybe"})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING

    client.post(url, {"decision": "adopted"})
    r = client.post(url, {"decision": "rejected"})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "已审核" in r.content.decode()
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.ADOPTED


def test_review_needs_revision_is_400(client, org, monkeypatch):
    signal = _make_signal(org)
    monkeypatch.setattr("hrp.signals.services.get_llm_client", _BadLLM)
    run = services.run_assessment(signal=signal, user=org["user"])
    client.force_login(org["user"])
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/review/", {"decision": "adopted"}
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "待审核" in r.content.decode()
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING


# ── 反馈 ────────────────────────────────────────────────────────────────


def test_feedback_endpoint_records_without_changing_run(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/feedback/",
        {"feedback": "这里应轻量核实主体"},
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/signals/{signal.pk}/?notice=feedback"
    feedback = SignalAssessmentFeedback.objects.get()
    assert feedback.feedback_text == "这里应轻量核实主体"
    assert feedback.rules_changed is False
    run.refresh_from_db()
    assert run.review_status == SignalAssessmentRun.ReviewStatus.PENDING
    assert run.status == SignalAssessmentRun.Status.GENERATED
    page = client.get(r["Location"]).content.decode()
    assert "这里应轻量核实主体" in page


def test_feedback_blank_is_400(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/feedback/", {"feedback": "   "}
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert SignalAssessmentFeedback.objects.count() == 0


# ── 转线索 ──────────────────────────────────────────────────────────────


def test_convert_lead_requires_adopted(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    r = client.post(f"/signals/{signal.pk}/runs/{run.pk}/convert-lead/", {})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "采纳" in r.content.decode()
    assert LeadPost.objects.count() == 0


def test_convert_lead_after_adopt_redirects_to_lead(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    client.post(f"/signals/{signal.pk}/runs/{run.pk}/review/", {"decision": "adopted"})
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/convert-lead/",
        {
            "title": "某期货 AI 团队信号",
            "description": "",
            "priority": "high",
            "confirmed_company": "申江期货股份有限公司",
        },
    )
    lead = LeadPost.objects.get()
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/leads/{lead.pk}/"
    assert lead.title == "某期货 AI 团队信号"
    assert lead.priority == "high"
    assert lead.status == LeadPost.Status.CONFIRMED
    assert lead.confirmed_company == "申江期货股份有限公司"
    signal.refresh_from_db()
    assert signal.lead_post_id == lead.pk
    assert AuditLog.objects.filter(action="signal_convert_lead").exists()

    # 幂等：再次提交返回同一线索
    r2 = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/convert-lead/", {"title": "再次"}
    )
    assert r2.status_code == HTTPStatus.FOUND
    assert r2["Location"] == f"/leads/{lead.pk}/"
    assert LeadPost.objects.count() == 1


def test_convert_lead_invalid_priority_is_400(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    client.post(f"/signals/{signal.pk}/runs/{run.pk}/review/", {"decision": "adopted"})
    r = client.post(
        f"/signals/{signal.pk}/runs/{run.pk}/convert-lead/",
        {"priority": "urgent"},
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert LeadPost.objects.count() == 0


def test_detail_shows_lead_link_after_convert(client, org):
    signal = _make_signal(org)
    run = _make_run(org, signal)
    client.force_login(org["user"])
    client.post(f"/signals/{signal.pk}/runs/{run.pk}/review/", {"decision": "adopted"})
    run.refresh_from_db()
    lead = services.convert_to_lead(run=run, user=org["user"])
    page = client.get(f"/signals/{signal.pk}/").content.decode()
    assert "data-lead-link" in page
    assert f"/leads/{lead.pk}/" in page
    assert "data-convert-lead-form" not in page
