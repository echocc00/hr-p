# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import io
import json
import threading
import urllib.error
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import OpenAICompatibleClient
from hrp.integrations.llm import get_llm_client
from hrp.leads import prompts
from hrp.leads import search_providers
from hrp.leads import services
from hrp.leads.alignment import align_llm_candidates
from hrp.leads.models import EmployerCandidate
from hrp.leads.models import LeadMatchRun
from hrp.leads.models import LeadPost
from hrp.leads.search_providers import BochaSearchProvider
from hrp.leads.search_providers import FakeSearchProvider
from hrp.leads.search_providers import HttpSearchProvider
from hrp.leads.search_providers import SearchError
from hrp.leads.search_providers import get_search_provider
from hrp.leads.search_providers import search_provider_status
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
    for name in (
        "HRP_LEAD_SEARCH_PROVIDER",
        "HRP_LEAD_SEARCH_BASE_URL",
        "HRP_LEAD_SEARCH_API_KEY",
        "HRP_LEAD_SEARCH_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    assert isinstance(get_search_provider(), FakeSearchProvider)

    monkeypatch.setenv("HRP_LEAD_SEARCH_BASE_URL", "http://127.0.0.1:9999/search")
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "k1")
    monkeypatch.setenv("HRP_LEAD_SEARCH_TIMEOUT", "7")
    provider = get_search_provider()
    assert isinstance(provider, HttpSearchProvider)
    assert provider.base_url == "http://127.0.0.1:9999/search"
    assert provider.api_key == "k1"
    assert provider.timeout == 7.0

    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "bocha")
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "bocha-key")
    monkeypatch.setenv("HRP_LEAD_SEARCH_TIMEOUT", "9")
    provider = get_search_provider()
    assert isinstance(provider, BochaSearchProvider)
    assert provider.base_url == "https://api.bocha.cn/v1/web-search"
    assert provider.api_key == "bocha-key"
    assert provider.timeout == 9.0

    monkeypatch.setenv("HRP_LEAD_SEARCH_BASE_URL", "http://127.0.0.1:9999/bocha")
    provider = get_search_provider()
    assert isinstance(provider, BochaSearchProvider)
    assert provider.base_url == "http://127.0.0.1:9999/bocha"

    monkeypatch.delenv("HRP_LEAD_SEARCH_API_KEY", raising=False)
    provider = get_search_provider()
    assert isinstance(provider, BochaSearchProvider)
    assert provider.api_key == ""

    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "unknown")
    assert isinstance(get_search_provider(), HttpSearchProvider)


# ── BochaSearchProvider ────────────────────────────────────────────────────


class _FakeResponse:
    def __init__(self, payload: bytes | str) -> None:
        self._data = payload.encode("utf-8") if isinstance(payload, str) else payload

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            data, self._data = self._data, b""
            return data
        data, self._data = self._data[:size], self._data[size:]
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class _BochaRecorder:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append((request, timeout))
        if self.error is not None:
            raise self.error
        return _FakeResponse(self.response)


def _bocha_payload(items):
    return {
        "code": 200,
        "log_id": "log-1",
        "msg": None,
        "data": {"_type": "SearchResponse", "webPages": {"value": items}},
    }


def test_bocha_search_provider_contract_mapping_and_filtering(monkeypatch):
    payload = _bocha_payload(
        [
            {
                "name": "沪东期货 招聘 量化研究员",
                "url": "https://example.com/jobs/1",
                "snippet": "沪东期货 量化研究员 片段",
                "summary": "沪东期货 量化研究员 长摘要",
                "siteName": "招聘网站",
                "datePublished": "2026-12-01T00:00:00+08:00",
            },
            {"name": "", "url": "https://example.com/jobs/missing-title"},
            {"name": "非法链接", "url": "ftp://example.com/jobs/x"},
            "not-a-dict",
            {
                "name": "第二条",
                "url": "https://example.com/jobs/2",
                "snippet": "",
                "summary": "仅有摘要",
            },
            {
                "name": "第三条",
                "url": "https://example.com/jobs/3",
                "snippet": "s3",
                "summary": "sum3",
            },
        ]
    )
    recorder = _BochaRecorder(response=json.dumps(payload, ensure_ascii=False))
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    provider = BochaSearchProvider("bocha-secret", timeout=4.0)
    results = provider.search("上海 量化研究员", limit=2)

    assert len(recorder.requests) == 1
    request, timeout = recorder.requests[0]
    assert request.full_url == "https://api.bocha.cn/v1/web-search"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer bocha-secret"
    assert request.get_header("Content-type") == "application/json"
    assert timeout == 4.0
    assert json.loads(request.data.decode("utf-8")) == {
        "query": "上海 量化研究员",
        "freshness": "noLimit",
        "summary": True,
        "count": 2,
    }
    assert results == [
        {
            "title": "沪东期货 招聘 量化研究员",
            "url": "https://example.com/jobs/1",
            "snippet": "沪东期货 量化研究员 片段",
            "content": "沪东期货 量化研究员 长摘要",
            "company": "",
        },
        {
            "title": "第二条",
            "url": "https://example.com/jobs/2",
            "snippet": "",
            "content": "仅有摘要",
            "company": "",
        },
    ]


@pytest.mark.parametrize(
    ("limit", "expected_count"), [(0, 1), (1, 1), (5, 5), (80, 50)]
)
def test_bocha_search_provider_clamps_count(monkeypatch, limit, expected_count):
    payload = _bocha_payload([{"name": "结果", "url": "https://example.com/1"}])
    recorder = _BochaRecorder(response=json.dumps(payload, ensure_ascii=False))
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    results = BochaSearchProvider("bocha-secret").search("查询", limit=limit)
    body = json.loads(recorder.requests[0][0].data.decode("utf-8"))
    assert body["count"] == expected_count
    if limit <= 0:
        assert results == []
    else:
        assert len(results) == 1


@pytest.mark.parametrize(
    ("status_code", "needle"),
    [(401, "鉴权失败"), (403, "鉴权失败"), (429, "请求过于频繁"), (500, "HTTP 500")],
)
def test_bocha_search_provider_maps_http_errors(monkeypatch, status_code, needle):
    error = urllib.error.HTTPError(
        "https://api.bocha.cn/v1/web-search",
        status_code,
        "err",
        {},
        io.BytesIO(b""),
    )
    recorder = _BochaRecorder(error=error)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("bocha-secret").search("查询")
    assert needle in exc.value.message
    assert "bocha-secret" not in exc.value.message
    assert exc.value.status == HTTPStatus.BAD_GATEWAY


@pytest.mark.parametrize(
    "error",
    [urllib.error.URLError("refused"), TimeoutError("timeout")],
    ids=["url-error", "timeout"],
)
def test_bocha_search_provider_maps_network_errors(monkeypatch, error):
    recorder = _BochaRecorder(error=error)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("bocha-secret").search("查询")
    assert "连接失败或超时" in exc.value.message
    assert "bocha-secret" not in exc.value.message


def test_bocha_search_provider_requires_key_and_http_url(monkeypatch):
    recorder = _BochaRecorder(response="{}")
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("  ").search("查询")
    assert "未配置 API Key" in exc.value.message
    assert recorder.requests == []

    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("bocha-secret", base_url="ftp://example.com/search").search(
            "查询"
        )
    assert "http" in exc.value.message
    assert recorder.requests == []


@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ("not json", "返回结构不符合预期"),
        (json.dumps([]), "返回结构不符合预期"),
        (json.dumps({"data": {"webPages": {"value": []}}}), "返回结构不符合预期"),
        (json.dumps({"code": 500, "data": {}}), "业务码 500"),
        (json.dumps({"code": 200}), "缺少 webPages.value 列表"),
        (
            json.dumps({"code": 200, "data": {"webPages": {"value": "oops"}}}),
            "缺少 webPages.value 列表",
        ),
    ],
)
def test_bocha_search_provider_maps_structure_errors(monkeypatch, payload, needle):
    recorder = _BochaRecorder(response=payload)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("bocha-secret").search("查询")
    assert needle in exc.value.message
    assert "bocha-secret" not in exc.value.message


def test_bocha_search_provider_accepts_empty_value_and_string_code(monkeypatch):
    payload = {"code": "200", "data": {"webPages": {"value": []}}}
    recorder = _BochaRecorder(response=json.dumps(payload))
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    assert BochaSearchProvider("bocha-secret").search("查询") == []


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


# ── 线索比对走 get_search_provider() 的博查回归 ────────────────────────────


class _GroundedLLM:
    name = "stub"

    def chat_json(self, system: str, user: str) -> dict:
        payload = json.loads(user.split("INPUT_JSON: ", 1)[1])
        result = payload["results"][0]
        return {
            "candidates": [
                {
                    "company": "沪东期货有限公司",
                    "confidence": "高",
                    "evidence": [
                        {
                            "url": result["url"],
                            "title": result["title"],
                            "snippet": result["snippet"],
                        }
                    ],
                }
            ]
        }


def test_match_lead_uses_bocha_provider_when_env_enabled(org, monkeypatch):
    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "bocha")
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "bocha-secret")
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    monkeypatch.setenv("HRP_LEAD_SEARCH_TIMEOUT", "3.5")
    payload = _bocha_payload(
        [
            {
                "name": "沪东期货有限公司 招聘 量化研究员",
                "url": "https://example.com/jobs/hudong-quant",
                "snippet": "沪东期货有限公司招聘量化研究员",
                "summary": "负责期货、期权量化策略研究与交易模型开发。",
            },
            {
                "name": "",
                "url": "https://example.com/jobs/bad-title",
                "snippet": "空标题应被丢弃",
                "summary": "",
            },
            {
                "name": "非法链接",
                "url": "ftp://example.com/jobs/bad-url",
                "snippet": "非法协议应被丢弃",
                "summary": "",
            },
        ]
    )
    recorder = _BochaRecorder(response=json.dumps(payload, ensure_ascii=False))
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    lead = LeadPost.objects.create(
        team=org["team"],
        owner=org["user"],
        title="量化研究员",
        description="负责期货、期权量化策略研究，熟悉 Python。",
        city="上海",
        dedup_key="bocha-match",
    )

    run = services.match_lead(lead=lead, user=org["user"], llm=_GroundedLLM())

    assert run.provider == "bocha"
    assert run.llm_provider == "stub"
    assert run.result_count == 1
    assert run.candidate_count == 1
    assert run.queries
    assert len(recorder.requests) == len(run.queries)
    for (request, timeout), query in zip(recorder.requests, run.queries, strict=True):
        assert request.full_url == "https://api.bocha.cn/v1/web-search"
        assert request.get_method() == "POST"
        assert request.get_header("Authorization") == "Bearer bocha-secret"
        assert timeout == 3.5
        assert json.loads(request.data.decode("utf-8")) == {
            "query": query,
            "freshness": "noLimit",
            "summary": True,
            "count": 5,
        }
    expected_result = {
        "title": "沪东期货有限公司 招聘 量化研究员",
        "url": "https://example.com/jobs/hudong-quant",
        "snippet": "沪东期货有限公司招聘量化研究员",
        "content": "负责期货、期权量化策略研究与交易模型开发。",
        "company": "",
    }
    assert run.input_snapshot["results"] == [expected_result]
    assert "bocha-secret" not in json.dumps(run.input_snapshot, ensure_ascii=False)
    candidate = run.candidates.get()
    assert candidate.status == EmployerCandidate.Status.PENDING
    assert candidate.company == "沪东期货有限公司"
    assert candidate.evidence == [
        {
            "title": "沪东期货有限公司 招聘 量化研究员",
            "url": "https://example.com/jobs/hudong-quant",
            "snippet": "沪东期货有限公司招聘量化研究员",
        }
    ]
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.PENDING_CONFIRM
    audit = AuditLog.objects.get(action="lead_match")
    assert audit.after["provider"] == "bocha"
    assert audit.after["result_count"] == 1
    assert "bocha-secret" not in json.dumps(audit.after, ensure_ascii=False)


@pytest.mark.parametrize(
    ("status_code", "needle"),
    [
        (401, "搜索网关鉴权失败"),
        (429, "搜索网关请求过于频繁"),
        (None, "搜索网关连接失败或超时"),
    ],
)
def test_match_lead_bocha_errors_return_502_without_leftovers(
    org, monkeypatch, status_code, needle
):
    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "bocha")
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "bocha-secret")
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    if status_code is None:
        error = urllib.error.URLError("refused")
    else:
        error = urllib.error.HTTPError(
            "https://api.bocha.cn/v1/web-search",
            status_code,
            "err",
            {},
            io.BytesIO(b""),
        )
    recorder = _BochaRecorder(error=error)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    lead = LeadPost.objects.create(
        team=org["team"],
        owner=org["user"],
        title="量化研究员",
        description="负责期货、期权量化策略研究。",
        city="上海",
        dedup_key=f"bocha-fail-{status_code or 'network'}",
    )

    with pytest.raises(LeadError) as exc:
        services.match_lead(lead=lead, user=org["user"], llm=_GroundedLLM())

    assert exc.value.status == HTTPStatus.BAD_GATEWAY
    assert needle in exc.value.message
    assert "bocha-secret" not in exc.value.message
    assert len(recorder.requests) == 1
    assert LeadMatchRun.objects.count() == 0
    assert EmployerCandidate.objects.count() == 0
    lead.refresh_from_db()
    assert lead.status == LeadPost.Status.NEW
    assert not AuditLog.objects.filter(action="lead_match").exists()


def test_search_provider_status_reports_configured_provider(monkeypatch):
    monkeypatch.delenv("HRP_LEAD_SEARCH_PROVIDER", raising=False)
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    monkeypatch.delenv("HRP_LEAD_SEARCH_API_KEY", raising=False)
    configured, hint = search_provider_status()
    assert configured is False
    assert hint == "本地夹具（fake，未配置真实搜索）"

    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "bocha")
    configured, hint = search_provider_status()
    assert configured is False
    assert "未配置 HRP_LEAD_SEARCH_API_KEY" in hint
    assert "bocha-secret" not in hint

    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "bocha-secret")
    configured, hint = search_provider_status()
    assert configured is True
    assert hint == "博查（bocha）"
    assert "bocha-secret" not in hint

    monkeypatch.delenv("HRP_LEAD_SEARCH_PROVIDER", raising=False)
    monkeypatch.setenv("HRP_LEAD_SEARCH_BASE_URL", "https://search.example.com/api")
    configured, hint = search_provider_status()
    assert configured is True
    assert hint == "通用 HTTP 网关（http_json）"
    assert "bocha-secret" not in hint


def test_search_provider_status_sanitizes_unexpected_exception(monkeypatch):
    def boom():
        msg = "secret-config-detail"
        raise RuntimeError(msg)

    monkeypatch.setattr("hrp.leads.search_providers.get_search_provider", boom)
    configured, hint = search_provider_status()
    assert configured is False
    assert hint == "搜索服务配置异常，请检查环境变量配置"
    assert "secret-config-detail" not in hint


def test_bocha_search_provider_truncates_overlong_error_code(monkeypatch):
    payload = json.dumps({"code": "x" * 300, "data": {}})
    recorder = _BochaRecorder(response=payload)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("bocha-secret").search("查询")
    message = exc.value.message
    assert f"业务码 {'x' * 80}…" in message
    assert "x" * 81 not in message


def test_bocha_error_code_sanitizes_control_chars(monkeypatch):
    recorder = _BochaRecorder(response=json.dumps({"code": "500\nforged\r\tline"}))
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    with pytest.raises(SearchError) as exc:
        BochaSearchProvider("bocha-secret").search("查询")
    message = exc.value.message
    assert "\n" not in message
    assert "\r" not in message
    assert "\t" not in message
    assert "500 forged  line" in message


@pytest.mark.parametrize(
    "control",
    [
        "\x85",
        "\x9f",
        "\u2028",
        "\u2029",
        "\u061c",
        "\u200e",
        "\u200f",
        "\u202e",
        "\u2066",
        "\u2069",
    ],
)
def test_search_short_value_sanitizes_extended_control_characters(control):
    assert search_providers._short_value(f"ok{control}value") == "ok value"  # noqa: SLF001


def test_search_short_value_sanitizes_only_bounded_prefix():
    raw = "a" * 79 + "\u202e" + "b" * 100_000
    assert search_providers._short_value(raw) == "a" * 79 + " " + "…"  # noqa: SLF001
