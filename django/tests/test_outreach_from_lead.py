# ruff: noqa: RUF001, RUF002, PLR2004
"""线索 → 触达链路：lead_post 外键、create_target_from_lead、来源事实带入与页面。"""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.leads.models import LeadPost
from hrp.outreach import services as outreach_services
from hrp.outreach.errors import OutreachError
from hrp.outreach.models import OutreachFact
from hrp.outreach.models import OutreachTarget
from hrp.signals import services as signal_services

if TYPE_CHECKING:
    from hrp.signals.models import MarketSignal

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
    return {"team_a": team_a, "team_b": team_b, "user": user, "other": other}


def _make_lead(org, **overrides) -> LeadPost:
    fields = {
        "team": org["team_a"],
        "owner": org["user"],
        "created_by": org["user"],
        "source_kind": "paste",
        "title": "量化研究员（猎头发布）",
        "description": ("负责期货、期权量化策略研究与交易模型开发。" * 2),
        "dedup_key": f"lo-{LeadPost.objects.count()}-{overrides.get('title', 't')}",
        "status": LeadPost.Status.CONFIRMED,
        "confirmed_company": "申江期货股份有限公司",
    }
    fields.update(overrides)
    return LeadPost.objects.create(**fields)


def _signal_to_lead(org) -> tuple[MarketSignal, LeadPost]:
    signal = signal_services.create_signal(
        user=org["user"], material=MATERIAL, client_context=CLIENT_CONTEXT
    )
    run = signal_services.run_assessment(
        signal=signal, user=org["user"], llm=signal_services.get_llm_client()
    )
    signal_services.review_run(run=run, user=org["user"], decision="adopted")
    lead = signal_services.convert_to_lead(
        run=run,
        user=org["user"],
        title="量化研究员（猎头发布）",
        confirmed_company="申江期货股份有限公司",
    )
    return signal, lead


# ── service layer ───────────────────────────────────────────────────────


def test_create_target_from_lead_links_lead_and_defaults(org):
    _signal, lead = _signal_to_lead(org)
    target = outreach_services.create_target_from_lead(
        lead=lead, user=org["user"], name="陈工"
    )
    assert target.pk is not None
    assert target.lead_post_id == lead.pk
    assert target.company == "申江期货股份有限公司"
    assert target.position == "量化研究员（猎头发布）"
    assert target.owner == org["user"]
    assert target.team == org["team_a"]
    assert target.status == OutreachTarget.Status.NEW
    assert AuditLog.objects.filter(action="outreach_target_create").exists()


def test_create_target_from_lead_imports_signal_sources_as_facts(org):
    signal, lead = _signal_to_lead(org)
    target = outreach_services.create_target_from_lead(
        lead=lead, user=org["user"], name="陈工"
    )
    facts = list(target.facts.order_by("id"))
    assert len(facts) == len(signal.source_items) == 2
    assert facts[0].title.startswith("S1")
    assert facts[0].content == MATERIAL
    assert facts[0].credibility == OutreachFact.Credibility.MEDIUM
    assert facts[1].content == CLIENT_CONTEXT
    assert AuditLog.objects.filter(action="outreach_fact_add").exists()


def test_create_target_from_lead_without_source_signal_creates_no_facts(org):
    lead = _make_lead(org)
    target = outreach_services.create_target_from_lead(
        lead=lead, user=org["user"], name="陈工"
    )
    assert target.lead_post_id == lead.pk
    assert target.facts.count() == 0


def test_create_target_from_lead_requires_name(org):
    lead = _make_lead(org)
    with pytest.raises(OutreachError) as exc:
        outreach_services.create_target_from_lead(
            lead=lead, user=org["user"], name="  "
        )
    assert exc.value.status == 400
    assert OutreachTarget.objects.count() == 0


def test_create_target_from_lead_rejects_excluded_lead(org):
    lead = _make_lead(org, status=LeadPost.Status.EXCLUDED)
    with pytest.raises(OutreachError) as exc:
        outreach_services.create_target_from_lead(
            lead=lead, user=org["user"], name="陈工"
        )
    assert exc.value.status == 400
    assert OutreachTarget.objects.count() == 0


def test_create_target_from_lead_keeps_explicit_fields(org):
    signal, lead = _signal_to_lead(org)
    target = outreach_services.create_target_from_lead(
        lead=lead,
        user=org["user"],
        name="陈工",
        position="AI 应用负责人",
        email="chen@example.com",
        linkedin_url="https://www.linkedin.com/in/chen",
        notes="来自信号链路的备注",
    )
    assert target.position == "AI 应用负责人"
    assert target.email == "chen@example.com"
    assert target.notes == "来自信号链路的备注"
    assert len(signal.source_items) == 2


# ── views / pages ───────────────────────────────────────────────────────


def test_lead_detail_shows_source_signal_and_outreach_form(client, org):
    signal, lead = _signal_to_lead(org)
    client.force_login(org["user"])
    body = client.get(f"/leads/{lead.pk}/").content.decode()
    assert "data-source-signal" in body
    assert f"/signals/{signal.pk}/" in body
    assert "data-lead-outreach-form" in body
    assert "转为触达目标" in body


def test_post_lead_outreach_creates_target_and_redirects(client, org):
    signal, lead = _signal_to_lead(org)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/outreach/", {"name": "陈工"})
    target = OutreachTarget.objects.get()
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/outreach/{target.pk}/?notice=from_lead"
    assert target.lead_post_id == lead.pk
    assert target.facts.count() == 2

    page = client.get(r["Location"]).content.decode()
    assert "已从线索创建触达目标" in page
    assert "data-source-lead" in page
    assert f"/leads/{lead.pk}/" in page
    assert f"/signals/{signal.pk}/" in page
    assert "S1 · 用户输入" in page


def test_post_lead_outreach_missing_name_is_400(client, org):
    _signal, lead = _signal_to_lead(org)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/outreach/", {"name": ""})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "姓名" in r.content.decode()
    assert OutreachTarget.objects.count() == 0


def test_post_lead_outreach_excluded_lead_is_400(client, org):
    lead = _make_lead(org, status=LeadPost.Status.EXCLUDED)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/outreach/", {"name": "陈工"})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert OutreachTarget.objects.count() == 0


def test_post_lead_outreach_cross_scope_is_403_and_audited(client, org):
    _signal, lead = _signal_to_lead(org)
    client.force_login(org["other"])
    r = client.post(f"/leads/{lead.pk}/outreach/", {"name": "陈工"})
    assert r.status_code == HTTPStatus.FORBIDDEN
    assert OutreachTarget.objects.count() == 0
    assert AuditLog.objects.filter(action="permission_denied").exists()


def test_post_lead_outreach_missing_lead_is_404(client, org):
    client.force_login(org["user"])
    r = client.post("/leads/999999/outreach/", {"name": "陈工"})
    assert r.status_code == HTTPStatus.NOT_FOUND
