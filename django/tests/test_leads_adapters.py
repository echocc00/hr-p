# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import OpenAICompatibleClient
from hrp.integrations.llm import get_llm_client
from hrp.leads import prompts
from hrp.leads import services
from hrp.leads.alignment import align_llm_candidates
from hrp.leads.models import EmployerCandidate
from hrp.leads.models import LeadMatchRun
from hrp.leads.models import LeadPost
from hrp.leads.search_providers import FakeSearchProvider
from hrp.leads.search_providers import HttpSearchProvider
from hrp.leads.search_providers import SearchError
from hrp.leads.search_providers import get_search_provider
from hrp.leads.services import LeadError

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return {"team": team, "user": user}


class _GatewayState:
    def __init__(self) -> None:
        self.requests: list[dict[str, object]] = []
        self.mode = "ok"


@pytest.fixture
def search_gateway():
    state = _GatewayState()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            state.requests.append(
                {
                    "path": self.path,
                    "authorization": self.headers.get("Authorization", ""),
                    "body": body,
                }
            )
            if state.mode == "500":
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"boom")
                return
            if state.mode == "nonjson":
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"not json")
                return
            if state.mode == "badshape":
                payload = {"foo": []}
            else:
                payload = {
                    "results": [
                        {
                            "title": "沪东期货有限公司 招聘 量化研究员",
                            "url": "https://example.com/jobs/gw-1",
                            "snippet": "沪东期货有限公司招聘量化研究员",
                            "company": "沪东期货有限公司",
                        },
                        {"title": "", "url": "https://example.com/jobs/bad"},
                        {"title": "非法链接", "url": "ftp://example.com/x"},
                    ]
                }
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}/search"
    state.base_url = base_url  # type: ignore[attr-defined]
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


# ── FakeSearchProvider ─────────────────────────────────────────────────────


def test_fake_search_provider_returns_grounded_results_and_empty_for_unmatched():
    provider = FakeSearchProvider()
    results = provider.search("上海 量化研究员 招聘", limit=5)
    companies = [r["company"] for r in results]
    assert "沪东期货有限公司" in companies
    assert "远山网络科技有限公司" not in companies
    assert all(r["url"].startswith("https://example.com/jobs/") for r in results)
    assert all(r["title"] and r["snippet"] for r in results)

    limited = provider.search("上海 量化研究员 招聘", limit=1)
    assert len(limited) == 1
    assert provider.search("火星 基地 架构师", limit=5) == []


# ── HttpSearchProvider ─────────────────────────────────────────────────────


def test_http_search_provider_contract_and_validation(search_gateway):
    provider = HttpSearchProvider(
        search_gateway.base_url, api_key="test-key", timeout=5.0
    )
    results = provider.search("上海 量化研究员", limit=3)
    assert len(results) == 1
    assert results[0]["url"] == "https://example.com/jobs/gw-1"
    request = search_gateway.requests[-1]
    assert request["path"] == "/search"
    assert request["authorization"] == "Bearer test-key"
    assert request["body"] == {"query": "上海 量化研究员", "limit": 3}


def test_http_search_provider_errors_are_readable(search_gateway):
    provider = HttpSearchProvider(search_gateway.base_url, timeout=5.0)
    for mode, needle in [
        ("500", "搜索网关返回错误"),
        ("nonjson", "搜索网关"),
        ("badshape", "搜索网关"),
    ]:
        search_gateway.mode = mode
        with pytest.raises(SearchError) as exc:
            provider.search("上海 量化研究员", limit=3)
        assert needle in exc.value.message
        assert exc.value.status == HTTPStatus.BAD_GATEWAY

    with pytest.raises(SearchError) as exc:
        HttpSearchProvider("ftp://example.com/search").search("x")
    assert "http" in exc.value.message

    with pytest.raises(SearchError) as exc:
        HttpSearchProvider("http://127.0.0.1:1/search", timeout=0.5).search("x")
    assert "连接失败" in exc.value.message or "超时" in exc.value.message


def test_get_search_provider_switches_by_env(monkeypatch):
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    assert isinstance(get_search_provider(), FakeSearchProvider)

    monkeypatch.setenv("HRP_LEAD_SEARCH_BASE_URL", "http://127.0.0.1:9999/search")
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "k1")
    monkeypatch.setenv("HRP_LEAD_SEARCH_TIMEOUT", "7")
    provider = get_search_provider()
    assert isinstance(provider, HttpSearchProvider)
    assert provider.base_url == "http://127.0.0.1:9999/search"
    assert provider.api_key == "k1"
    assert provider.timeout == 7.0


# ── FakeLLM lead_match 与网关切换 ──────────────────────────────────────────


def test_fake_llm_lead_match_builds_grounded_candidates_and_alignment_drops_ghost():
    results = FakeSearchProvider().search("上海 量化研究员 招聘", limit=5)
    features = services.extract_features(
        title="量化研究员",
        description="负责期货、期权量化策略研究与交易模型开发，熟悉 Python。",
        city="上海",
    )
    system, user = prompts.build_prompt(
        {"node": "lead_match", "features": features, "results": results}
    )
    assert "NODE_KEY: lead_match" in user
    raw = FakeLLMClient().chat_json(system, user)
    assert "candidates" in raw
    assert any(c["company"] == "不存在影子公司有限公司" for c in raw["candidates"])
    aligned = align_llm_candidates(raw, results, features)
    assert aligned
    assert all(c["company"] != "不存在影子公司有限公司" for c in aligned)
    assert all(
        e["url"] in {r["url"] for r in results} for c in aligned for e in c["evidence"]
    )


def test_llm_client_switch_and_names(monkeypatch):
    monkeypatch.delenv("HRP_LLM_BASE_URL", raising=False)
    assert isinstance(get_llm_client(), FakeLLMClient)
    assert FakeLLMClient.name == "fake"
    assert OpenAICompatibleClient.name == "gateway"
    monkeypatch.setenv("HRP_LLM_BASE_URL", "http://127.0.0.1:9999/v1")
    assert isinstance(get_llm_client(), OpenAICompatibleClient)


# ── 网关失败无半成品 ──────────────────────────────────────────────────────


def test_match_lead_with_http_gateway_failure_has_no_leftovers(org, monkeypatch):
    monkeypatch.setenv("HRP_LEAD_SEARCH_BASE_URL", "http://127.0.0.1:1/search")
    monkeypatch.setenv("HRP_LEAD_SEARCH_TIMEOUT", "0.5")
    lead = LeadPost.objects.create(
        team=org["team"],
        owner=org["user"],
        title="量化研究员",
        description="负责期货、期权量化策略研究。",
        city="上海",
        dedup_key="gw-fail",
    )
    with pytest.raises(LeadError) as exc:
        services.match_lead(lead=lead, user=org["user"], llm=FakeLLMClient())
    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert LeadMatchRun.objects.count() == 0
    assert EmployerCandidate.objects.count() == 0
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.NEW


def test_match_lead_with_llm_gateway_failure_has_no_leftovers(org, monkeypatch):
    monkeypatch.delenv("HRP_LLM_BASE_URL", raising=False)
    monkeypatch.setenv("HRP_LLM_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("HRP_LLM_TIMEOUT", "0.5")
    lead = LeadPost.objects.create(
        team=org["team"],
        owner=org["user"],
        title="量化研究员",
        description="负责期货、期权量化策略研究。",
        city="上海",
        dedup_key="llm-fail",
    )
    with pytest.raises(LeadError) as exc:
        services.match_lead(
            lead=lead,
            user=org["user"],
            search_provider=FakeSearchProvider(),
        )
    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert LeadMatchRun.objects.count() == 0
    assert EmployerCandidate.objects.count() == 0
