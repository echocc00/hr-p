# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import json
from http import HTTPStatus

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.cases.models import Case
from hrp.integrations.long_tasks import long_task_slot
from hrp.leads import services
from hrp.leads.importers import MAX_IMPORT_ITEMS
from hrp.leads.importers import LeadImportError
from hrp.leads.models import EmployerCandidate
from hrp.leads.models import LeadMatchRun
from hrp.leads.models import LeadPost

pytestmark = pytest.mark.django_db

PASTE_SAMPLE = """标题：量化研究员（猎头发布）
发布猎头：某匿名猎头
城市：上海
学历：硕士
经验：3-5年
来源：https://example.com/liepin/quant-view-001
职位描述：
负责期货、期权量化策略研究与交易模型开发。
熟悉 Python 与数据分析，3 年以上相关经验，硕士学历。
"""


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
    lead_user = User.objects.create_user(
        username="lead", team=team_a, data_scope=DataScope.TEAM
    )
    return {
        "team_a": team_a,
        "team_b": team_b,
        "user": user,
        "other": other,
        "lead": lead_user,
    }


def _make_lead(org, **overrides) -> LeadPost:
    fields = {
        "team": org["team_a"],
        "owner": org["user"],
        "created_by": org["user"],
        "title": "量化研究员（猎头发布）",
        "publisher": "某匿名猎头",
        "city": "上海",
        "education": "硕士",
        "experience": "3-5年",
        "description": (
            "负责期货、期权量化策略研究与交易模型开发。"
            "熟悉 Python 与数据分析，3 年以上相关经验，硕士学历。"
        ),
        "source_url": "https://example.com/liepin/quant-view-001",
        "dedup_key": "view-" + str(LeadPost.objects.count()),
        "source_kind": "paste",
    }
    fields.update(overrides)
    return LeadPost.objects.create(**fields)


def _matched(org):
    lead = _make_lead(org)
    run = services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=services.get_search_provider(),
        llm=services.get_llm_client(),
    )
    lead.refresh_from_db()
    return lead, run


# ── 权限 ───────────────────────────────────────────────────────────────────


def test_anonymous_redirected_to_login(client, org):
    lead, run = _matched(org)
    candidate = run.candidates.first()
    for url in ["/leads/", "/leads/import/", f"/leads/{lead.pk}/"]:
        r = client.get(url)
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url
    post_urls = [
        f"/leads/{lead.pk}/match/",
        f"/leads/{lead.pk}/candidates/{candidate.pk}/confirm/",
        f"/leads/{lead.pk}/candidates/{candidate.pk}/exclude/",
        f"/leads/{lead.pk}/confirm-manual/",
        f"/leads/{lead.pk}/priority/",
        f"/leads/{lead.pk}/exclude/",
        f"/leads/{lead.pk}/convert/",
    ]
    for url in post_urls:
        r = client.post(url, {})
        assert r.status_code == HTTPStatus.FOUND, url
        assert "/login/" in r["Location"], url
    assert LeadMatchRun.objects.count() == 1
    assert Case.objects.count() == 0


def test_other_scope_gets_403_and_audit_no_write(client, org):
    lead, run = _matched(org)
    candidate = run.candidates.first()
    client.force_login(org["other"])
    assert client.get(f"/leads/{lead.pk}/").status_code == HTTPStatus.FORBIDDEN
    before = AuditLog.objects.filter(action="permission_denied").count()
    for url, data in [
        (f"/leads/{lead.pk}/match/", {}),
        (f"/leads/{lead.pk}/candidates/{candidate.pk}/confirm/", {}),
        (f"/leads/{lead.pk}/confirm-manual/", {"company": "越权公司"}),
        (f"/leads/{lead.pk}/priority/", {"priority": "high"}),
        (f"/leads/{lead.pk}/convert/", {}),
    ]:
        r = client.post(url, data)
        assert r.status_code == HTTPStatus.FORBIDDEN, url
    assert AuditLog.objects.filter(action="permission_denied").count() >= before + 5
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.PENDING_CONFIRM
    assert lead.confirmed_company == ""
    assert Case.objects.count() == 0
    assert LeadMatchRun.objects.count() == 1


def test_missing_lead_404(client, org):
    client.force_login(org["user"])
    assert client.get("/leads/999999/").status_code == HTTPStatus.NOT_FOUND
    assert client.post("/leads/999999/match/").status_code == HTTPStatus.NOT_FOUND
    assert (
        client.post("/leads/999999/confirm-manual/", {"company": "x"}).status_code
        == HTTPStatus.NOT_FOUND
    )


# ── 列表 / 首页 / 导航 ─────────────────────────────────────────────────────


def test_lead_list_stats_filters_and_visibility(client, org):
    lead_a = _make_lead(org, title="量化研究员（猎头发布）")
    lead_b = _make_lead(
        org, title="期货研究员", description="负责品种研究与交易支持。", dedup_key="b"
    )
    services.set_priority(lead=lead_a, priority="high", user=org["user"])
    services.confirm_manual_company(
        lead=lead_b, company="申江期货股份有限公司", user=org["user"]
    )
    client.force_login(org["user"])
    r = client.get("/leads/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "量化研究员（猎头发布）" in body
    assert "期货研究员" in body
    assert f'data-lead-id="{lead_a.pk}"' in body
    assert 'data-lead-status="new"' in body
    assert 'data-lead-priority="high"' in body
    assert "线索总数" in body
    assert "待确认雇主" in body
    assert 'href="/leads/import/"' in body
    assert 'aria-current="page"' in body

    filtered = client.get("/leads/?priority=high").content.decode()
    assert "量化研究员（猎头发布）" in filtered
    assert "期货研究员" not in filtered
    confirmed = client.get("/leads/?status=confirmed").content.decode()
    assert "期货研究员" in confirmed
    assert "量化研究员（猎头发布）" not in confirmed
    searched = client.get("/leads/?q=申江").content.decode()
    assert "期货研究员" in searched
    assert "量化研究员（猎头发布）" not in searched

    client.force_login(org["other"])
    other_body = client.get("/leads/").content.decode()
    assert "量化研究员（猎头发布）" not in other_body
    assert "还没有职位线索" in other_body


def test_home_and_nav_show_lead_entry(client, org):
    _make_lead(org)
    client.force_login(org["user"])
    body = client.get("/").content.decode()
    assert 'href="/leads/"' in body
    assert "职位线索" in body
    assert "线索" in body
    client.force_login(org["other"])
    other_body = client.get("/").content.decode()
    assert 'href="/leads/"' in other_body


# ── 导入 ───────────────────────────────────────────────────────────────────


def test_import_page_and_post_flow(client, org):
    client.force_login(org["user"])
    r = client.get("/leads/import/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert "data-import-form" in body
    assert 'name="source_kind"' in body
    assert 'name="raw_text"' in body
    assert 'name="csrfmiddlewaretoken"' in body
    for value in ("paste", "url", "csv", "json", "html"):
        assert f'value="{value}"' in body
    assert "链接导入" in body
    assert "每行一条" in body
    assert 'for="lead-source-kind"' in body
    assert 'for="lead-raw-text"' in body

    r = client.post(
        "/leads/import/", {"source_kind": "paste", "raw_text": PASTE_SAMPLE}
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == "/leads/?imported=1&duplicates=0"
    assert LeadPost.objects.count() == 1

    r = client.post(
        "/leads/import/", {"source_kind": "paste", "raw_text": PASTE_SAMPLE}
    )
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == "/leads/?imported=0&duplicates=1"
    assert LeadPost.objects.count() == 1
    body = client.get(r["Location"]).content.decode()
    assert "已导入 0 条" in body
    assert "跳过重复 1 条" in body


def test_import_validation_error_keeps_form(client, org):
    client.force_login(org["user"])
    r = client.post(
        "/leads/import/",
        {"source_kind": "paste", "raw_text": "标题：只有标题\n城市：上海"},
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    body = r.content.decode()
    assert "缺少 JD 正文" in body
    assert "data-import-form" in body
    assert "标题：只有标题" in body
    assert LeadPost.objects.count() == 0

    r = client.post("/leads/import/", {"source_kind": "xml", "raw_text": "x"})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "不支持的导入格式" in r.content.decode()


def test_import_url_rejects_when_long_task_slots_full(client, org, monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    client.force_login(org["user"])
    called: list[str] = []

    def fake_fetch(raw_urls: str, fetcher=None):
        called.append(raw_urls)
        return []

    monkeypatch.setattr("hrp.leads.services.fetch_url_posts", fake_fetch)
    cache.clear()
    with long_task_slot():
        r = client.post(
            "/leads/import/",
            {"source_kind": "url", "raw_text": "https://example.com/job"},
        )
    assert r.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in r.content.decode()
    assert called == []


def test_import_url_post_flow_and_error_keeps_form(client, org, monkeypatch):
    client.force_login(org["user"])
    url = "https://www.liepin.com/a/83265277.shtml"

    def fake_fetch(raw_urls: str, fetcher=None):
        assert raw_urls.strip() == url
        return [
            {
                "title": "私募量化研究员",
                "publisher": "肖先生",
                "city": "上海",
                "salary": "50-80k·24薪",
                "experience": "3-5年",
                "education": "本科",
                "source_url": url,
                "external_id": "83265277",
                "description": "负责股票量化策略研究。",
                "published_at": "2026-12-28",
            }
        ]

    monkeypatch.setattr("hrp.leads.services.fetch_url_posts", fake_fetch)
    r = client.post("/leads/import/", {"source_kind": "url", "raw_text": url})
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == "/leads/?imported=1&duplicates=0"
    lead = LeadPost.objects.get()
    assert lead.source_kind == LeadPost.SourceKind.URL
    assert lead.source_url == url
    assert lead.title == "私募量化研究员"
    assert lead.description == "负责股票量化策略研究。"

    r = client.post("/leads/import/", {"source_kind": "url", "raw_text": url})
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == "/leads/?imported=0&duplicates=1"
    assert LeadPost.objects.count() == 1

    def failing_fetch(raw_urls: str, fetcher=None):
        msg = "第 1 条链接：仅支持公网 http/https 地址"
        raise LeadImportError(msg)

    monkeypatch.setattr("hrp.leads.services.fetch_url_posts", failing_fetch)
    r = client.post(
        "/leads/import/",
        {"source_kind": "url", "raw_text": "http://127.0.0.1/job"},
    )
    assert r.status_code == HTTPStatus.BAD_REQUEST
    body = r.content.decode()
    assert "仅支持公网" in body
    assert "data-import-form" in body
    assert 'value="url" selected' in body
    assert LeadPost.objects.count() == 1


# ── 详情 / 比对 / 候选 ─────────────────────────────────────────────────────


def test_detail_renders_features_and_hooks(client, org):
    lead = _make_lead(org)
    client.force_login(org["user"])
    r = client.get(f"/leads/{lead.pk}/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert f'data-lead-id="{lead.pk}"' in body
    assert 'data-lead-status="new"' in body
    assert "负责期货、期权量化策略研究与交易模型开发" in body
    assert "data-match-form" in body
    assert "data-manual-form" in body
    assert "data-priority-form" in body
    assert "data-lead-exclude-form" in body
    assert "期货" in body
    assert "量化研究员" in body
    assert 'href="/leads/"' in body
    assert "data-candidate" not in body


def test_match_post_and_candidate_rendering(client, org):
    lead = _make_lead(org)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/match/")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/leads/{lead.pk}/?notice=match"
    run = LeadMatchRun.objects.get(lead=lead)
    assert run.version == 1
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.PENDING_CONFIRM

    body = client.get(r["Location"]).content.decode()
    assert "data-candidate" in body
    assert 'data-lead-status="pending_confirm"' in body
    assert 'data-candidate-status="pending"' in body
    assert "data-candidate-confidence" in body
    assert "data-candidate-score" in body
    assert "data-evidence-link" in body
    assert "https://example.com/jobs/hudong-quant" in body
    assert "不存在影子公司有限公司" not in body
    assert "data-confirm-form" in body
    assert "data-exclude-form" in body
    assert "置信度" in body
    assert "匹配分" in body
    assert "命中点" in body


def test_match_missing_description_400(client, org):
    lead = _make_lead(org, description="")
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/match/")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "缺少 JD 正文" in r.content.decode()
    assert LeadMatchRun.objects.count() == 0


def test_candidate_confirm_exclude_and_cross_lead_404(client, org):
    lead, run = _matched(org)
    first = run.candidates.order_by("rank").first()
    second = run.candidates.order_by("rank")[1] if run.candidates.count() > 1 else None
    client.force_login(org["user"])

    if second is not None:
        r = client.post(f"/leads/{lead.pk}/candidates/{second.pk}/exclude/")
        assert r.status_code == HTTPStatus.FOUND
        second.refresh_from_db()
        assert second.status == EmployerCandidate.Status.EXCLUDED

    r = client.post(f"/leads/{lead.pk}/candidates/{first.pk}/confirm/")
    assert r.status_code == HTTPStatus.FOUND
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.CONFIRMED
    assert lead.confirmed_company == first.company
    body = client.get(f"/leads/{lead.pk}/").content.decode()
    assert 'data-lead-status="confirmed"' in body
    assert first.company in body
    assert "data-convert-form" in body
    assert 'data-candidate-status="confirmed"' in body
    assert "data-confirm-form" not in body
    if second is not None:
        assert f"/leads/{lead.pk}/candidates/{second.pk}/confirm/" not in body
        assert 'data-candidate-status="excluded"' in body

    r = client.post(f"/leads/{lead.pk}/candidates/{first.pk}/exclude/")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "已确认的候选雇主不能排除" in r.content.decode()

    # 跨线索候选 404
    other_lead = _make_lead(org, title="另一条线索", dedup_key="cross-lead")
    r = client.post(f"/leads/{other_lead.pk}/candidates/{first.pk}/confirm/")
    assert r.status_code == HTTPStatus.NOT_FOUND
    r = client.post(f"/leads/{lead.pk}/candidates/999999/confirm/")
    assert r.status_code == HTTPStatus.NOT_FOUND


def test_manual_confirm_priority_and_exclude_lead_views(client, org):
    lead = _make_lead(org)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/confirm-manual/", {"company": "  "})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "请填写确认的雇主名称" in r.content.decode()

    r = client.post(
        f"/leads/{lead.pk}/confirm-manual/",
        {"company": "沪东期货有限公司"},
    )
    assert r.status_code == HTTPStatus.FOUND
    lead.refresh_from_db()
    assert lead.confirmed_company == "沪东期货有限公司"
    assert lead.status == LeadPost.Status.CONFIRMED

    r = client.post(f"/leads/{lead.pk}/priority/", {"priority": "urgent"})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "优先级不合法" in r.content.decode()
    r = client.post(f"/leads/{lead.pk}/priority/", {"priority": "high"})
    assert r.status_code == HTTPStatus.FOUND
    lead.refresh_from_db()
    assert lead.priority == LeadPost.Priority.HIGH

    r = client.post(f"/leads/{lead.pk}/exclude/")
    assert r.status_code == HTTPStatus.FOUND
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.EXCLUDED


# ── 转案件 ─────────────────────────────────────────────────────────────────


def test_convert_requires_confirmed_then_creates_case_with_jd_and_backlink(client, org):
    lead = _make_lead(org)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/convert/")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "请先确认雇主后再转为案件" in r.content.decode()
    assert Case.objects.count() == 0

    services.confirm_manual_company(
        lead=lead, company="沪东期货有限公司", user=org["user"]
    )
    r = client.post(f"/leads/{lead.pk}/convert/")
    assert r.status_code == HTTPStatus.FOUND
    case = Case.objects.get()
    assert r["Location"] == f"/cases/{case.pk}/"
    assert case.jd_text == lead.description
    assert "沪东期货有限公司" in case.title
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.CONVERTED
    assert lead.converted_case_id == case.pk

    case_body = client.get(f"/cases/{case.pk}/").content.decode()
    assert "负责期货、期权量化策略研究与交易模型开发" in case_body

    lead_body = client.get(f"/leads/{lead.pk}/").content.decode()
    assert 'data-lead-status="converted"' in lead_body
    assert "data-case-link" in lead_body
    assert f'href="/cases/{case.pk}/"' in lead_body
    assert "data-convert-form" not in lead_body

    r = client.post(f"/leads/{lead.pk}/convert/")
    assert r.status_code == HTTPStatus.FOUND
    assert r["Location"] == f"/cases/{case.pk}/"
    assert Case.objects.count() == 1

    r = client.post(f"/leads/{lead.pk}/exclude/")
    assert r.status_code == HTTPStatus.BAD_REQUEST
    assert "已转案件的线索不能排除" in r.content.decode()


# ── 种子与快照 ─────────────────────────────────────────────────────────────


def test_seed_demo_injects_leads_idempotently():
    call_command("seed_demo", "--force")
    call_command("seed_demo", "--force")
    consultant = User.objects.get(username="demo_consultant")
    leads = LeadPost.objects.filter(owner=consultant)
    assert leads.count() >= 2
    titles = set(leads.values_list("title", flat=True))
    assert any("量化" in title for title in titles)
    assert any("期货" in title for title in titles)
    assert all(lead.description.strip() for lead in leads)


def test_match_view_idempotent_with_snapshots_flow(client, org):
    lead = _make_lead(org)
    client.force_login(org["user"])
    client.post(f"/leads/{lead.pk}/match/")
    client.post(f"/leads/{lead.pk}/match/")
    body = client.get(f"/leads/{lead.pk}/").content.decode()
    assert "v2" in body
    assert LeadMatchRun.objects.filter(lead=lead).count() == 2


def test_detail_does_not_render_unsafe_source_url_as_link(client, org):
    lead = _make_lead(org, source_url="javascript:alert(1)")
    client.force_login(org["user"])
    r = client.get(f"/leads/{lead.pk}/")
    assert r.status_code == HTTPStatus.OK
    body = r.content.decode()
    assert 'href="javascript:' not in body
    assert "javascript:alert(1)" in body


def test_match_rejects_when_long_task_slots_full(client, org, monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    lead = _make_lead(org)
    client.force_login(org["user"])
    with long_task_slot():
        r = client.post(f"/leads/{lead.pk}/match/")
    assert r.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "并发" in r.content.decode()
    assert LeadMatchRun.objects.count() == 0


@override_settings(ALLOW_FAKE_PROVIDERS=False)
def test_match_post_fail_closed_returns_readable_502(client, org, monkeypatch):
    for name in (
        "HRP_LLM_BASE_URL",
        "HRP_LEAD_SEARCH_PROVIDER",
        "HRP_LEAD_SEARCH_BASE_URL",
        "HRP_LEAD_SEARCH_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    lead = _make_lead(org)
    client.force_login(org["user"])
    r = client.post(f"/leads/{lead.pk}/match/")
    assert r.status_code == HTTPStatus.BAD_GATEWAY
    body = r.content.decode()
    assert "未配置真实" in body
    assert "HRP_ALLOW_FAKE=1" in body
    assert LeadMatchRun.objects.count() == 0


def test_import_rejects_over_max_items_without_persisting(client, org):
    client.force_login(org["user"])
    raw = json.dumps(
        {
            "jobs": [
                {"title": f"职位{i}", "description": f"负责量化研究 {i}。"}
                for i in range(MAX_IMPORT_ITEMS + 1)
            ]
        },
        ensure_ascii=False,
    )
    r = client.post("/leads/import/", {"source_kind": "json", "raw_text": raw})
    assert r.status_code == HTTPStatus.BAD_REQUEST
    body = r.content.decode()
    assert f"单次导入最多 {MAX_IMPORT_ITEMS} 条" in body
    assert "data-import-form" in body
    assert LeadPost.objects.count() == 0
