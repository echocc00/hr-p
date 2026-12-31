# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

import pytest
from django.db import IntegrityError
from django.db import transaction
from django.test import override_settings

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.firstcall.social_search import SocialCandidate
from hrp.firstcall.social_search import SocialSearchResult
from hrp.leads.link_import import FetchedPage
from hrp.outreach import lookup_public_web
from hrp.outreach import lookup_services
from hrp.outreach import services
from hrp.outreach.errors import OutreachError
from hrp.outreach.lookup_providers import FakeContactProvider
from hrp.outreach.lookup_providers import LookupCandidateData
from hrp.outreach.models import OutreachEvent
from hrp.outreach.models import OutreachLookupCandidate
from hrp.outreach.models import OutreachLookupRun
from hrp.outreach.models import OutreachTarget
from hrp.outreach.models import OutreachTouch

pytestmark = pytest.mark.django_db


class _NoopSearch:
    name = "noop"

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        return []


class _BrokenSearch:
    name = "broken"

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        msg = "搜索网关连接失败或超时，请稍后重试"
        raise RuntimeError(msg)


class _StaticSearch:
    name = "static_search"

    def __init__(self, urls):
        self.urls = urls

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        return [
            {"title": f"result-{index}", "url": url, "snippet": "", "content": ""}
            for index, url in enumerate(self.urls[:limit])
        ]


class _StaticProvider:
    name = "static_demo"

    def __init__(self, items):
        self.items = items

    def enrich(self, target):
        return list(self.items)


class _FakeSocialSearch:
    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = []

    def __call__(self, username: str) -> SocialSearchResult:
        self.calls.append(username)
        return SocialSearchResult(
            raw_input=username,
            username=username,
            derived_from_email=False,
            candidates=self.candidates,
        )


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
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
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east-lookup")
    team_b = Team.objects.create(name="华北一组", code="north-lookup")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    return {"team_a": team_a, "team_b": team_b, "user": user, "other": other}


def _target(org, **overrides) -> OutreachTarget:
    fields = {"user": org["user"], "name": "周明", "company": "某量化私募"}
    fields.update(overrides)
    return services.create_target(**fields)


def _social_candidate(site: str, url: str) -> SocialCandidate:
    return SocialCandidate(
        site=site,
        url=url,
        material_title=f"社交平台·{site}：linjia",
        material_content=f"候选社交账号线索（待人工核实）\n站点：{site}\n主页链接：{url}",
    )


def test_run_lookup_requires_sources_and_validates_source(org):
    target = _target(org)
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.run_lookup(target=target, user=org["user"], sources=[])
    assert excinfo.value.message == "请至少选择一种查找来源"
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.run_lookup(target=target, user=org["user"], sources=["bogus"])
    assert "不支持的查找来源" in excinfo.value.message
    assert OutreachLookupRun.objects.count() == 0
    assert OutreachLookupCandidate.objects.count() == 0


def test_run_lookup_isolates_partial_failures_and_never_writes_target(org):
    target = _target(org, name="周明", company="某量化私募", position="量化研究员")
    social_fn = _FakeSocialSearch(
        [
            _social_candidate("GitHub", "https://github.com/zhouming-demo"),
            _social_candidate("X", "https://x.com/zhouming_demo"),
        ]
    )
    run = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["public_web", "third_party", "social"],
        usernames="zhouming-demo",
        contact_provider=FakeContactProvider(),
        search_provider=_BrokenSearch(),
        social_search=social_fn,
    )
    assert run.sources == ["public_web", "third_party", "social"]
    assert run.query_snapshot["name"] == "周明"
    assert run.query_snapshot["usernames"] == "zhouming-demo"
    # 公开网页搜索失败只记录错误，不阻断第三方/社交来源
    assert any(
        err["source"] == "public_web" and "公开搜索失败" in err["message"]
        for err in run.errors
    )
    candidates = list(
        OutreachLookupCandidate.objects.filter(target=target).order_by("source", "kind")
    )
    sources = {c.source for c in candidates}
    assert {"third_party", "social"} <= sources
    third_party = [c for c in candidates if c.source == "third_party"]
    assert {c.kind for c in third_party} == {"email", "linkedin", "social"}
    assert all(c.provider == "fake_demo" for c in third_party)
    assert all(c.label.startswith("【演示数据】") for c in third_party)
    assert all(c.status == "pending" for c in candidates)
    assert all(c.created_by == org["user"] for c in candidates)
    assert all(c.run_id == run.pk for c in candidates)
    github = next(c for c in candidates if c.source == "social" and c.kind == "github")
    assert github.value == "https://github.com/zhouming-demo"
    assert github.provider == "maigret"
    assert "待人工核实" in github.evidence
    # 绝不自动写目标字段 / 不自动采纳
    target.refresh_from_db()
    assert target.email == ""
    assert target.linkedin_url == ""
    assert target.github_url == ""
    assert target.social_profiles == []
    assert target.status == OutreachTarget.Status.NEW
    assert AuditLog.objects.filter(action="outreach_lookup_run").count() == 1


def test_run_lookup_unconfigured_third_party_records_error_without_fake(org):
    target = _target(org)
    run = lookup_services.run_lookup(
        target=target, user=org["user"], sources=["third_party"]
    )
    assert OutreachLookupCandidate.objects.filter(target=target).count() == 0
    assert len(run.errors) == 1
    assert run.errors[0]["source"] == "third_party"
    assert "未配置第三方数据服务" in run.errors[0]["message"]
    assert "fake" in run.errors[0]["message"]
    assert "fake_demo" not in run.errors[0]["message"]


def test_run_lookup_dedupes_candidates_and_keeps_dismissed_state(org):
    target = _target(org, name="周明")
    social_fn = _FakeSocialSearch(
        [_social_candidate("X", "https://x.com/zhouming_demo")]
    )
    first = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party", "social"],
        usernames="zhouming-demo",
        contact_provider=FakeContactProvider(),
        social_search=social_fn,
        search_provider=_NoopSearch(),
    )
    total = OutreachLookupCandidate.objects.filter(target=target).count()
    assert total == 4  # 第三方 3 + 社交 1
    # 同值不同来源仍是独立候选（唯一键含 source）
    assert (
        OutreachLookupCandidate.objects.filter(
            target=target, kind="social", value="https://x.com/zhouming_demo"
        ).count()
        == 2
    )
    dismissed = OutreachLookupCandidate.objects.filter(
        target=target, source="third_party", kind="email"
    ).first()
    lookup_services.dismiss_candidate(
        target=target, candidate_id=dismissed.pk, user=org["user"]
    )

    second = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party", "social"],
        usernames="zhouming-demo",
        contact_provider=FakeContactProvider(),
        social_search=social_fn,
        search_provider=_NoopSearch(),
    )
    assert second.pk != first.pk
    assert OutreachLookupCandidate.objects.filter(target=target).count() == total
    dismissed.refresh_from_db()
    assert dismissed.status == "dismissed"
    pending = OutreachLookupCandidate.objects.filter(target=target, status="pending")
    assert pending.count() == total - 1
    assert all(item.run_id == second.pk for item in pending)


def test_run_lookup_public_web_records_real_search_provider(org, monkeypatch):
    target = _target(org, position="量化研究员")
    monkeypatch.setattr(
        lookup_public_web, "validate_public_url", lambda url: url.strip()
    )

    def fetcher(url: str) -> FetchedPage:
        if "pasted" in url:
            text = "<p>邮箱：pasted@example.com</p>"
        else:
            text = "<p>邮箱：search@example.com</p>"
        return FetchedPage(url=url, content_type="text/html", text=text)

    run = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["public_web"],
        public_urls="https://example.com/pasted",
        fetcher=fetcher,
        search_provider=_StaticSearch(["https://example.com/search"]),
    )
    candidates = {
        c.value: c
        for c in OutreachLookupCandidate.objects.filter(target=target, run=run)
    }
    assert candidates["pasted@example.com"].provider == "public_web"
    assert candidates["search@example.com"].provider == "static_search"
    assert all(c.source == "public_web" for c in candidates.values())


def test_run_lookup_discards_invalid_candidates(org):
    target = _target(org)
    provider = _StaticProvider(
        [
            LookupCandidateData(kind="email", value="not-an-email"),
            LookupCandidateData(kind="phone", value="abc"),
            LookupCandidateData(kind="linkedin", value="javascript:alert(1)"),
            LookupCandidateData(kind="social", value="ftp://example.com/x"),
            LookupCandidateData(kind="email", value="ok@example.com"),
        ]
    )
    run = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party"],
        contact_provider=provider,
        search_provider=_NoopSearch(),
    )
    assert OutreachLookupCandidate.objects.filter(target=target).count() == 1
    assert any("已忽略不合法的候选" in err["message"] for err in run.errors)
    assert run.errors[0]["source"] == "third_party"


def _make_candidate(  # noqa: PLR0913
    target, *, source="third_party", kind, value, label="", provider="static"
) -> OutreachLookupCandidate:
    return OutreachLookupCandidate.objects.create(
        target=target,
        source=source,
        provider=provider,
        kind=kind,
        value=value,
        label=label,
        status=OutreachLookupCandidate.Status.PENDING,
    )


def test_adopt_email_linkedin_github_updates_target_and_audits(org):
    target = _target(org, email="old@example.com")
    email = _make_candidate(
        target, kind="email", value="new@example.com", label="公开网页"
    )
    linkedin = _make_candidate(
        target,
        kind="linkedin",
        value="https://www.linkedin.com/in/zhouming-demo",
        label="领英",
    )
    github = _make_candidate(
        target, kind="github", value="https://github.com/zhouming", label="GitHub"
    )
    adopted = lookup_services.adopt_candidate(
        target=target, candidate_id=email.pk, user=org["user"]
    )
    target.refresh_from_db()
    assert target.email == "new@example.com"
    assert adopted.status == "adopted"
    assert adopted.adopted_by == org["user"]
    assert adopted.adopted_at is not None
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=email.pk, user=org["user"]
        )
    assert excinfo.value.message == "该候选已采纳"

    lookup_services.adopt_candidate(
        target=target, candidate_id=linkedin.pk, user=org["user"]
    )
    lookup_services.adopt_candidate(
        target=target, candidate_id=github.pk, user=org["user"]
    )
    target.refresh_from_db()
    assert target.linkedin_url == "https://www.linkedin.com/in/zhouming-demo"
    assert target.github_url == "https://github.com/zhouming"
    adopt_logs = AuditLog.objects.filter(action="outreach_lookup_candidate_adopt")
    assert adopt_logs.count() == 3
    audit = AuditLog.objects.filter(action="outreach_lookup_candidate_adopt").first()
    assert audit.after["kind"] in ("email", "linkedin", "github")


def test_adopt_phone_runs_phone_flow_and_stops_touches(org):
    target = _target(org, name="陈岚")
    sequence = services.generate_sequence(target=target, user=org["user"])
    services.confirm_sequence(target=target, sequence_id=sequence.pk, user=org["user"])
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.ACTIVE
    phone = _make_candidate(
        target,
        kind="phone",
        value="+86 138 0000 1234",
        label="演示电话",
        provider="fake_demo",
    )
    adopted = lookup_services.adopt_candidate(
        target=target, candidate_id=phone.pk, user=org["user"]
    )
    target.refresh_from_db()
    assert adopted.status == "adopted"
    assert target.phone == "+86 138 0000 1234"
    assert target.status == OutreachTarget.Status.PHONE_OBTAINED
    assert target.phone_obtained_at is not None
    touches = list(OutreachTouch.objects.filter(target=target))
    assert touches
    assert all(t.status == "skipped" for t in touches)
    event = OutreachEvent.objects.filter(
        target=target, kind=OutreachEvent.Kind.PHONE_OBTAINED
    ).first()
    assert event is not None
    assert event.phone == "+86 138 0000 1234"
    assert "自动查找采纳" in event.detail
    assert "第三方数据" in event.detail
    assert event.actor == org["user"]
    touch = touches[0]
    with pytest.raises(OutreachError) as excinfo:
        services.mark_touch_sent(target=target, touch_id=touch.pk, user=org["user"])
    assert "目标已停止触达" in excinfo.value.message
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"outreach_phone_obtained", "outreach_lookup_candidate_adopt"} <= actions


def test_adopt_social_appends_profile_and_dedupes(org):
    target = _target(org)
    first = _make_candidate(
        target,
        source="third_party",
        kind="social",
        value="https://x.com/zhouming_demo",
        label="X（Twitter）",
    )
    same_url_other_source = _make_candidate(
        target,
        source="public_web",
        kind="social",
        value="https://x.com/zhouming_demo",
        label="X（Twitter）",
    )
    second = _make_candidate(
        target,
        source="social",
        kind="social",
        value="https://github.com/zhouming",
        label="GitHub",
        provider="maigret",
    )
    lookup_services.adopt_candidate(
        target=target, candidate_id=first.pk, user=org["user"]
    )
    lookup_services.adopt_candidate(
        target=target, candidate_id=same_url_other_source.pk, user=org["user"]
    )
    lookup_services.adopt_candidate(
        target=target, candidate_id=second.pk, user=org["user"]
    )
    target.refresh_from_db()
    assert target.social_profiles == [
        {"platform": "X（Twitter）", "url": "https://x.com/zhouming_demo"},
        {"platform": "GitHub", "url": "https://github.com/zhouming"},
    ]


def test_adopt_rejects_declined_target_and_invalid_values(org):
    target = _target(org)
    candidate = _make_candidate(target, kind="email", value="bad@")
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=candidate.pk, user=org["user"]
        )
    assert excinfo.value.message == "候选邮箱格式不正确"

    phone = _make_candidate(target, kind="phone", value="abc")
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=phone.pk, user=org["user"]
        )
    assert "候选电话格式不正确" in excinfo.value.message

    link = _make_candidate(target, kind="linkedin", value="ftp://example.com/in/x")
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=link.pk, user=org["user"]
        )
    assert "http:// 或 https://" in excinfo.value.message
    target.refresh_from_db()
    assert target.email == ""
    assert target.phone == ""
    assert target.status == OutreachTarget.Status.NEW

    services.record_declined(target=target, user=org["user"], note="暂不考虑")
    ok = _make_candidate(target, kind="email", value="ok@example.com")
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=ok.pk, user=org["user"]
        )
    assert excinfo.value.message == "目标已拒绝，不能采纳联系方式"
    ok.refresh_from_db()
    assert ok.status == "pending"


def test_dismiss_and_state_constraints(org):
    target = _target(org)
    candidate = _make_candidate(target, kind="email", value="a@example.com")
    dismissed = lookup_services.dismiss_candidate(
        target=target, candidate_id=candidate.pk, user=org["user"]
    )
    assert dismissed.status == "dismissed"
    assert (
        AuditLog.objects.filter(action="outreach_lookup_candidate_dismiss").count() == 1
    )
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.dismiss_candidate(
            target=target, candidate_id=candidate.pk, user=org["user"]
        )
    assert excinfo.value.message == "该候选已忽略"
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=target, candidate_id=candidate.pk, user=org["user"]
        )
    assert excinfo.value.message == "该候选已忽略，不能采纳"

    adopted_candidate = _make_candidate(target, kind="email", value="b@example.com")
    lookup_services.adopt_candidate(
        target=target, candidate_id=adopted_candidate.pk, user=org["user"]
    )
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.dismiss_candidate(
            target=target, candidate_id=adopted_candidate.pk, user=org["user"]
        )
    assert excinfo.value.message == "该候选已采纳，不能忽略"


def test_cross_target_candidate_returns_404(org):
    target = _target(org, name="周明")
    other_target = _target(org, name="陈岚")
    candidate = _make_candidate(target, kind="email", value="a@example.com")
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.adopt_candidate(
            target=other_target, candidate_id=candidate.pk, user=org["user"]
        )
    assert excinfo.value.status == 404
    assert excinfo.value.message == "候选不存在"
    with pytest.raises(OutreachError) as excinfo:
        lookup_services.dismiss_candidate(
            target=other_target, candidate_id=candidate.pk, user=org["user"]
        )
    assert excinfo.value.status == 404
    candidate.refresh_from_db()
    assert candidate.status == "pending"


def test_latest_run_and_pending_processed_helpers(org):
    target = _target(org, name="周明")
    first = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party"],
        contact_provider=FakeContactProvider(),
        search_provider=_NoopSearch(),
    )
    candidate = OutreachLookupCandidate.objects.filter(target=target).first()
    lookup_services.dismiss_candidate(
        target=target, candidate_id=candidate.pk, user=org["user"]
    )
    second = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party"],
        contact_provider=FakeContactProvider(),
        search_provider=_NoopSearch(),
    )
    assert lookup_services.latest_lookup_run(target).pk == second.pk
    assert lookup_services.latest_lookup_run(target).pk != first.pk
    pending = lookup_services.pending_candidates(target)
    assert len(pending) == 2
    assert all(item.status == "pending" for item in pending)
    processed = lookup_services.processed_candidates(target)
    assert [item.pk for item in processed] == [candidate.pk]


def test_candidate_unique_constraint_and_properties(org):
    target = _target(org)
    _make_candidate(
        target,
        source="third_party",
        kind="email",
        value="dup@example.com",
        label="演示邮箱",
        provider="fake_demo",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        _make_candidate(
            target,
            source="third_party",
            kind="email",
            value="dup@example.com",
            label="演示邮箱",
            provider="fake_demo",
        )
    candidate = OutreachLookupCandidate.objects.get(target=target)
    assert candidate.source_label == "第三方数据"
    assert candidate.kind_label == "邮箱"
    assert candidate.status_label == "待确认"
    assert candidate.is_pending is True
    assert candidate.is_demo is True
    assert candidate.is_link is False
    assert candidate.adopt_label == "采纳邮箱"


def test_run_lookup_handles_unexpected_source_exception(org):
    target = _target(org)

    class _ExplodingProvider:
        name = "exploding"

        def enrich(self, target):
            msg = "第三方网关返回了奇怪的东西"
            raise RuntimeError(msg)

    run = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party"],
        contact_provider=_ExplodingProvider(),
        search_provider=_NoopSearch(),
    )
    assert run.errors == [
        {"source": "third_party", "message": "该来源执行失败，请稍后重试"}
    ]
    assert all("奇怪" not in err["message"] for err in run.errors)
    assert OutreachLookupCandidate.objects.filter(target=target).count() == 0


def test_lookup_summary_aggregates_sources_errors_and_candidates(org):
    target = _target(org)
    run = lookup_services.run_lookup(
        target=target,
        user=org["user"],
        sources=["third_party", "social"],
        usernames="zhouming-demo",
        contact_provider=FakeContactProvider(),
        social_search=_FakeSocialSearch([]),
        search_provider=_NoopSearch(),
    )
    summary = lookup_services.lookup_summary(run)
    assert summary["run_id"] == run.pk
    assert summary["sources"] == ["third_party", "social"]
    assert summary["source_labels"] == ["第三方数据", "社交检索"]
    assert summary["candidate_count"] == run.candidates.count()
    assert summary["error_count"] == len(summary["errors"]) == len(run.errors)
    assert all(error["source_label"] for error in summary["errors"])


def test_run_lookup_public_web_fail_closed_records_readable_config_error(org):
    target = _target(org)
    with override_settings(ALLOW_FAKE_PROVIDERS=False):
        run = lookup_services.run_lookup(
            target=target,
            user=org["user"],
            sources=["public_web"],
        )
    assert len(run.errors) == 1
    assert run.errors[0]["source"] == "public_web"
    assert "未配置真实公开搜索服务" in run.errors[0]["message"]
    assert "HRP_ALLOW_FAKE=1" in run.errors[0]["message"]
    assert OutreachLookupCandidate.objects.filter(target=target).count() == 0
