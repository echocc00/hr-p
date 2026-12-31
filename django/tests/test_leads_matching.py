# ruff: noqa: RUF001, RUF003, PLR2004, E501
from __future__ import annotations

from http import HTTPStatus

import pytest
from django.test import override_settings

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.cases.models import Case
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import ModelOutputError
from hrp.leads import features as lead_features
from hrp.leads import services
from hrp.leads.alignment import align_llm_candidates
from hrp.leads.constants import MAX_CANDIDATES
from hrp.leads.models import EmployerCandidate
from hrp.leads.models import LeadMatchRun
from hrp.leads.models import LeadPost
from hrp.leads.search_providers import FakeSearchProvider
from hrp.leads.search_providers import SearchError
from hrp.leads.services import LeadError

pytestmark = pytest.mark.django_db

QUANT_PASTE = """标题：量化研究员（猎头发布）
发布猎头：某匿名猎头
城市：上海
学历：硕士
经验：3-5年
来源：https://example.com/liepin/quant-001
职位描述：
负责期货、期权量化策略研究与交易模型开发。
熟悉 Python 与数据分析，3 年以上相关经验，硕士学历。
"""

SEARCH_RESULTS = [
    {
        "company": "沪东期货有限公司",
        "title": "沪东期货有限公司 招聘 量化研究员",
        "url": "https://example.com/jobs/hudong-quant",
        "snippet": "沪东期货有限公司招聘量化研究员，负责期货量化交易策略与 Python 数据分析。",
        "content": "沪东期货有限公司 量化研究员：期货、期权量化策略研究，交易模型开发。",
    },
    {
        "company": "申江期货股份有限公司",
        "title": "申江期货股份有限公司 招聘 期货研究员",
        "url": "https://example.com/jobs/shenjiang-research",
        "snippet": "申江期货股份有限公司招聘期货研究员，负责品种研究与交易支持。",
        "content": "申江期货股份有限公司 期货研究员：品种研究、交易策略支持。",
    },
]


@pytest.fixture
def org():
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return {"team": team, "user": user}


def _make_lead(org, **overrides) -> LeadPost:
    fields = {
        "team": org["team"],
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
        "source_url": "https://example.com/liepin/quant-001",
        "dedup_key": "k-" + str(LeadPost.objects.count()),
        "source_kind": "paste",
    }
    fields.update(overrides)
    return LeadPost.objects.create(**fields)


# ── 特征抽取 / 查询 / 规则分 ───────────────────────────────────────────────


def test_extract_features_deterministic_fields():
    feats = lead_features.extract_features(
        title="量化研究员（猎头发布）",
        description=(
            "负责期货、期权量化策略研究与交易模型开发。"
            "熟悉 Python 与数据分析，3 年以上相关经验，硕士学历。"
        ),
        city="上海",
        education="硕士",
        experience="3-5年",
    )
    assert "量化" in feats["title_terms"]
    assert "研究员" in feats["title_terms"]
    assert "期货" in feats["keywords"]
    assert "量化" in feats["keywords"]
    assert "交易" in feats["keywords"]
    assert "python" in feats["keywords"]
    assert feats["phrases"]
    assert feats["city"] == "上海"
    assert feats["education"] == "硕士"
    assert feats["years"] == 3
    assert feats["seniority"] in {"junior", "mid", "senior", "lead"}


def test_build_search_queries_bounded_and_contains_city_and_title():
    feats = lead_features.extract_features(
        title="量化研究员",
        description="负责期货量化策略研究与交易模型开发，熟悉 Python。",
        city="上海",
    )
    queries = lead_features.build_search_queries(feats, city="上海", title="量化研究员")
    assert 1 <= len(queries) <= 4
    assert len(set(queries)) == len(queries)
    assert any("上海" in q and "量化研究员" in q for q in queries)
    assert all(q.strip() for q in queries)


def test_score_candidate_is_server_side_and_deterministic():
    feats = lead_features.extract_features(
        title="量化研究员",
        description="负责期货、期权量化策略研究与交易模型开发，熟悉 Python 与数据分析。",
        city="上海",
    )
    good = lead_features.score_candidate(
        feats,
        "沪东期货有限公司",
        [
            "沪东期货有限公司 招聘 量化研究员",
            "沪东期货有限公司招聘量化研究员，负责期货量化交易策略与 Python 数据分析。",
        ],
    )
    bad = lead_features.score_candidate(
        feats,
        "远山网络科技有限公司",
        ["远山网络科技有限公司 招聘 后端工程师", "负责 Java 微服务与支付系统。"],
    )
    assert 0 <= bad[0] < good[0] <= 100
    assert good[1]
    assert (
        good[0]
        == lead_features.score_candidate(
            feats,
            "沪东期货有限公司",
            [
                "沪东期货有限公司 招聘 量化研究员",
                "沪东期货有限公司招聘量化研究员，负责期货量化交易策略与 Python 数据分析。",
            ],
        )[0]
    )
    assert any("沪东期货有限公司" in point for point in good[1])
    assert bad[2]


# ── 对齐（服务端信任边界）────────────────────────────────────────────────


def test_align_drops_hallucinated_company_and_invalid_evidence():
    feats = lead_features.extract_features(
        title="量化研究员",
        description="负责期货、期权量化策略研究与交易模型开发，熟悉 Python 与数据分析。",
        city="上海",
    )
    raw = {
        "candidates": [
            {
                "company": "沪东期货有限公司",
                "confidence": "高",
                "score": 99,
                "status": "confirmed",
                "matched_points": ["模型自写命中点"],
                "evidence": [
                    {
                        "url": "https://example.com/jobs/hudong-quant",
                        "title": "沪东期货有限公司 招聘 量化研究员",
                        "snippet": "沪东期货",
                    }
                ],
            },
            {
                "company": "不存在的影子公司有限公司",
                "confidence": "高",
                "evidence": [{"url": "https://example.com/jobs/hudong-quant"}],
            },
            {
                "company": "申江期货股份有限公司",
                "confidence": "超高",
                "evidence": [{"url": "https://evil.example.com/fake"}],
            },
            {
                "company": "申江期货股份有限公司",
                "confidence": "中",
                "evidence": [
                    {
                        "url": "https://example.com/jobs/shenjiang-research",
                        "title": "申江期货股份有限公司 招聘 期货研究员",
                    }
                ],
            },
        ]
    }
    aligned = align_llm_candidates(raw, SEARCH_RESULTS, feats)
    companies = [c["company"] for c in aligned]
    assert "不存在的影子公司有限公司" not in companies
    assert "申江期货股份有限公司" in companies
    assert len(aligned) == 2
    first = aligned[0]
    assert first["rank"] == 1
    assert {c["rank"] for c in aligned} == {1, 2}
    assert first["confidence"] == "high"
    assert first["status"] == "pending"
    assert first["score"] <= 100
    assert first["matched_points"] != ["模型自写命中点"]
    assert all(
        e["url"] == "https://example.com/jobs/hudong-quant" for e in first["evidence"]
    )
    shenjiang = next(c for c in aligned if c["company"] == "申江期货股份有限公司")
    assert shenjiang["confidence"] == "medium"
    assert aligned[0]["score"] >= aligned[1]["score"]


def test_align_requires_candidates_list_and_caps_and_dedupes():
    feats = lead_features.extract_features(
        title="量化研究员",
        description="负责期货、期权量化策略研究与交易模型开发。",
        city="上海",
    )
    with pytest.raises(ModelOutputError):
        align_llm_candidates({"result": []}, SEARCH_RESULTS, feats)

    results = [
        {
            "company": f"候选公司{i}有限公司",
            "title": f"候选公司{i}有限公司 招聘 量化研究员",
            "url": f"https://example.com/jobs/{i}",
            "snippet": "招聘量化研究员，负责期货策略。",
        }
        for i in range(1, 8)
    ]
    raw = {
        "candidates": [
            {
                "company": f"候选公司{i}有限公司",
                "confidence": "中",
                "evidence": [{"url": f"https://example.com/jobs/{i}"}],
            }
            for i in range(1, 8)
        ]
    }
    raw["candidates"].append(
        {
            "company": "候选公司1有限公司",
            "confidence": "低",
            "evidence": [{"url": "https://example.com/jobs/1"}],
        }
    )
    aligned = align_llm_candidates(raw, results, feats)
    assert len(aligned) == MAX_CANDIDATES
    assert len({c["company"] for c in aligned}) == MAX_CANDIDATES


def test_align_downgrades_invalid_confidence_and_ignores_model_status():
    feats = lead_features.extract_features(title="量化研究员", description="期货量化")
    raw = {
        "candidates": [
            {
                "company": "沪东期货有限公司",
                "confidence": "very-high",
                "status": "confirmed",
                "confirmed_company": "沪东期货有限公司",
                "evidence": [{"url": "https://example.com/jobs/hudong-quant"}],
            }
        ]
    }
    aligned = align_llm_candidates(raw, SEARCH_RESULTS, feats)
    assert len(aligned) == 1
    assert aligned[0]["confidence"] == "low"
    assert aligned[0]["status"] == "pending"
    assert "confirmed_company" not in aligned[0]


# ── 服务：比对版本化 / 失败无残留 / 不自动确认 ──────────────────────────────


def test_match_lead_creates_run_and_pending_candidates(org):
    lead = _make_lead(org)
    run = services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=FakeSearchProvider(),
        llm=FakeLLMClient(),
    )
    assert run.version == 1
    assert run.provider == "fake"
    assert run.llm_provider in {"fake", "FakeLLMClient"}
    assert 1 <= len(run.queries) <= 4
    assert run.result_count >= 1
    assert run.candidate_count >= 1
    assert "features" in run.input_snapshot
    assert "results" in run.input_snapshot
    candidates = list(run.candidates.all())
    assert candidates
    assert all(c.status == EmployerCandidate.Status.PENDING for c in candidates)
    assert all(c.confidence in {"high", "medium", "low"} for c in candidates)
    assert all(0 <= c.score <= 100 for c in candidates)
    assert all(c.evidence for c in candidates)
    assert all(
        e["url"].startswith("https://example.com/jobs/")
        for c in candidates
        for e in c.evidence
    )
    assert all("不存在" not in c.company for c in candidates)
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.PENDING_CONFIRM
    assert lead.confirmed_company == ""
    assert AuditLog.objects.filter(action="lead_match").exists()


def test_match_lead_rerun_versions_and_preserves_history(org):
    lead = _make_lead(org)
    run1 = services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=FakeSearchProvider(),
        llm=FakeLLMClient(),
    )
    count1 = run1.candidates.count()
    run2 = services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=FakeSearchProvider(),
        llm=FakeLLMClient(),
    )
    assert run2.version == 2
    assert run1.pk != run2.pk
    assert LeadMatchRun.objects.filter(lead=lead).count() == 2
    assert EmployerCandidate.objects.filter(lead=lead).count() == count1 * 2
    assert EmployerCandidate.objects.filter(run=run1).count() == count1


def test_match_lead_empty_results_creates_zero_candidate_run(org):
    lead = _make_lead(
        org,
        title="火星基地架构师",
        description="负责火星基地的能源系统设计。",
        city="火星",
    )

    class EmptyProvider:
        name = "empty"

        def search(self, query: str, limit: int = 5):
            return []

    run = services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=EmptyProvider(),
        llm=FakeLLMClient(),
    )
    assert run.result_count == 0
    assert run.candidate_count == 0
    assert run.candidates.count() == 0
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.NEW


def test_match_lead_requires_description(org):
    lead = _make_lead(org, description="   ")
    with pytest.raises(LeadError) as exc:
        services.match_lead(
            lead=lead,
            user=org["user"],
            search_provider=FakeSearchProvider(),
            llm=FakeLLMClient(),
        )
    assert exc.value.status == HTTPStatus.BAD_REQUEST
    assert LeadMatchRun.objects.count() == 0


def test_match_lead_failures_return_502_without_leftovers(org):
    lead = _make_lead(org)

    class BrokenSearch:
        name = "broken"

        def search(self, query: str, limit: int = 5):
            msg = "搜索网关连接失败或超时，请稍后重试"
            raise SearchError(msg)

    with pytest.raises(LeadError) as exc:
        services.match_lead(
            lead=lead,
            user=org["user"],
            search_provider=BrokenSearch(),
            llm=FakeLLMClient(),
        )
    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert LeadMatchRun.objects.count() == 0
    assert EmployerCandidate.objects.count() == 0

    class BrokenLLM:
        name = "broken"

        def chat_json(self, system: str, user: str):
            msg = "模型网关连接失败或超时，请稍后重试"
            raise LLMError(msg)

    with pytest.raises(LeadError) as exc:
        services.match_lead(
            lead=lead,
            user=org["user"],
            search_provider=FakeSearchProvider(),
            llm=BrokenLLM(),
        )
    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert LeadMatchRun.objects.count() == 0

    class BadShapeLLM:
        name = "bad-shape"

        def chat_json(self, system: str, user: str):
            return {"unexpected": True}

    with pytest.raises(LeadError) as exc:
        services.match_lead(
            lead=lead,
            user=org["user"],
            search_provider=FakeSearchProvider(),
            llm=BadShapeLLM(),
        )
    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert LeadMatchRun.objects.count() == 0
    assert EmployerCandidate.objects.count() == 0
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.NEW


def test_match_lead_does_not_regress_confirmed_or_converted(org):
    lead = _make_lead(org)
    services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=FakeSearchProvider(),
        llm=FakeLLMClient(),
    )
    lead.refresh_from_db()
    lead.status = LeadPost.Status.CONFIRMED
    lead.confirmed_company = "沪东期货有限公司"
    lead.save()
    services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=FakeSearchProvider(),
        llm=FakeLLMClient(),
    )
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.CONFIRMED
    assert lead.confirmed_company == "沪东期货有限公司"


# ── 确认 / 排除 / 手工确认 / 优先级 / 转案件 ───────────────────────────────


def _matched_lead(org):
    lead = _make_lead(org)
    run = services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=FakeSearchProvider(),
        llm=FakeLLMClient(),
    )
    lead.refresh_from_db()
    return lead, run


def test_confirm_candidate_sets_lead_and_excludes_siblings(org):
    lead, run = _matched_lead(org)
    first = run.candidates.order_by("rank").first()
    confirmed = services.confirm_candidate(
        lead=lead, candidate_id=first.pk, user=org["user"]
    )
    assert confirmed.status == EmployerCandidate.Status.CONFIRMED
    for other in run.candidates.exclude(pk=first.pk):
        assert other.status == EmployerCandidate.Status.EXCLUDED
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.CONFIRMED
    assert lead.confirmed_company == first.company
    assert lead.confirmed_candidate_id == first.pk
    assert lead.confirmed_by == org["user"]
    assert lead.confirmed_at is not None
    assert AuditLog.objects.filter(action="lead_confirm").exists()


def test_candidate_cross_lead_and_not_found_returns_404(org):
    lead, run = _matched_lead(org)
    other = _make_lead(org, title="另一条线索", dedup_key="other-lead")
    candidate = run.candidates.first()
    with pytest.raises(LeadError) as exc:
        services.confirm_candidate(
            lead=other, candidate_id=candidate.pk, user=org["user"]
        )
    assert exc.value.status == HTTPStatus.NOT_FOUND
    with pytest.raises(LeadError) as exc:
        services.exclude_candidate(lead=lead, candidate_id=999999, user=org["user"])
    assert exc.value.status == HTTPStatus.NOT_FOUND


def test_exclude_candidate_and_cannot_exclude_confirmed(org):
    lead, run = _matched_lead(org)
    first = run.candidates.order_by("rank").first()
    excluded = services.exclude_candidate(
        lead=lead, candidate_id=first.pk, user=org["user"]
    )
    assert excluded.status == EmployerCandidate.Status.EXCLUDED

    services.confirm_candidate(lead=lead, candidate_id=first.pk, user=org["user"])
    with pytest.raises(LeadError) as exc:
        services.exclude_candidate(lead=lead, candidate_id=first.pk, user=org["user"])
    assert exc.value.status == HTTPStatus.BAD_REQUEST


def test_confirm_manual_company_priority_and_exclude_lead(org):
    lead = _make_lead(org)
    with pytest.raises(LeadError):
        services.confirm_manual_company(lead=lead, company="  ", user=org["user"])
    services.confirm_manual_company(
        lead=lead, company="沪东期货有限公司", user=org["user"]
    )
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.CONFIRMED
    assert lead.confirmed_company == "沪东期货有限公司"
    assert lead.confirmed_candidate_id is None

    with pytest.raises(LeadError):
        services.set_priority(lead=lead, priority="urgent", user=org["user"])
    services.set_priority(lead=lead, priority="high", user=org["user"])
    lead.refresh_from_db()
    assert lead.priority == LeadPost.Priority.HIGH

    services.exclude_lead(lead=lead, user=org["user"])
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.EXCLUDED


def test_convert_to_case_requires_confirm_and_is_idempotent(org):
    lead = _make_lead(org)
    with pytest.raises(LeadError) as exc:
        services.convert_to_case(lead=lead, user=org["user"])
    assert exc.value.status == HTTPStatus.BAD_REQUEST
    assert Case.objects.count() == 0

    services.confirm_manual_company(
        lead=lead, company="沪东期货有限公司", user=org["user"]
    )
    case = services.convert_to_case(lead=lead, user=org["user"])
    assert case.jd_text == lead.description
    assert "沪东期货有限公司" in case.title
    assert lead.title in case.title
    assert case.team_id == lead.team_id
    assert case.owner_id == org["user"].pk
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.CONVERTED
    assert lead.converted_case_id == case.pk
    assert Case.objects.count() == 1
    assert AuditLog.objects.filter(action="lead_convert").exists()

    again = services.convert_to_case(lead=lead, user=org["user"])
    assert again.pk == case.pk
    assert Case.objects.count() == 1

    with pytest.raises(LeadError) as exc:
        services.exclude_lead(lead=lead, user=org["user"])
    assert exc.value.status == HTTPStatus.BAD_REQUEST
    with pytest.raises(LeadError) as exc:
        services.confirm_manual_company(lead=lead, company="另一家", user=org["user"])
    assert exc.value.status == HTTPStatus.BAD_REQUEST


def test_lead_stats_and_queryset_filters(org):
    lead_a = _make_lead(org)
    lead_b = _make_lead(
        org, title="期货研究员", description="负责品种研究与交易支持。", dedup_key="b"
    )
    other = User.objects.create_user(username="other", data_scope=DataScope.SELF)
    services.set_priority(lead=lead_a, priority="high", user=org["user"])
    services.confirm_manual_company(
        lead=lead_b, company="申江期货股份有限公司", user=org["user"]
    )

    stats = services.lead_stats(org["user"])
    assert stats["total"] == 2
    assert stats["confirmed"] == 1
    assert stats["high_priority"] == 1
    assert services.lead_stats(other)["total"] == 0

    only_high = list(services.leads_queryset(org["user"], priority="high"))
    assert [x.pk for x in only_high] == [lead_a.pk]
    confirmed = list(services.leads_queryset(org["user"], status="confirmed"))
    assert [x.pk for x in confirmed] == [lead_b.pk]
    by_q = list(services.leads_queryset(org["user"], q="品种"))
    assert [x.pk for x in by_q] == [lead_b.pk]
    assert services.leads_queryset(other).count() == 0


def test_match_lead_maps_missing_llm_to_readable_502(org, monkeypatch):
    monkeypatch.delenv("HRP_LLM_BASE_URL", raising=False)
    lead = _make_lead(org)
    with override_settings(ALLOW_FAKE_PROVIDERS=False), pytest.raises(LeadError) as exc:
        services.match_lead(
            lead=lead,
            user=org["user"],
            search_provider=FakeSearchProvider(),
        )
    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert "未配置真实 LLM 网关" in exc.value.message
    assert LeadMatchRun.objects.count() == 0
