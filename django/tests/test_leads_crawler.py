# ruff: noqa: RUF001, RUF003, PLR2004, SLF001
from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.leads import crawler
from hrp.leads.crawler import CrawlError
from hrp.leads.crawler import CrawlResult
from hrp.leads.crawler import crawl_liepin
from hrp.leads.models import LeadCrawlBatch
from hrp.leads.models import LeadPost

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return {"team": team, "user": user}


def _clear_liepin_env(monkeypatch) -> None:
    for name in (
        "HRP_LIEPIN_ENABLED",
        "HRP_LIEPIN_COOKIE",
        "HRP_LIEPIN_DAILY_LIMIT",
        "HRP_LIEPIN_SEARCH_URL",
        "HRP_LIEPIN_INTERVAL_MS",
        "HRP_LIEPIN_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    crawler._THROTTLE_STATE["last"] = 0.0


def _card(  # noqa: PLR0913
    job_id: str,
    *,
    title: str = "私募量化研究员",
    kind: str = "1",
    link: str | None = None,
    recruiter: str = "肖先生",
    salary: str = "50-80k·24薪",
) -> dict:
    return {
        "job": {
            "jobId": job_id,
            "jobKind": kind,
            "title": title,
            "dq": "上海",
            "salary": salary,
            "requireWorkYears": "3-5年",
            "requireEduLevel": "本科",
            "link": link or f"https://www.liepin.com/a/{job_id}.shtml",
            "refreshTime": "20261228110624",
        },
        "comp": {"compName": "某上海基金/证券/期货公司"},
        "recruiter": {"recruiterName": recruiter, "recruiterTitle": "猎头顾问"},
    }


def _search_response(cards: list[dict]) -> dict:
    return {"flag": 1, "data": {"data": {"jobCardList": cards}}}


def _detail_html(
    title: str = "私募量化研究员",
    *,
    description: str = "岗位职责：\n1、负责股票量化策略研究；\n2、熟悉 Python。",
    job_id: str = "83265277",
    recruiter: str = "肖先生",
    salary: str = "50-80k·24薪",
) -> str:
    payload = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": title,
        "description": description,
        "datePosted": "2026-12-28T10:00:00",
        "hiringOrganization": {
            "@type": "Organization",
            "name": "某上海基金/证券/期货公司",
        },
        "jobLocation": {
            "@type": "Place",
            "address": {"addressLocality": "上海"},
        },
        "baseSalary": {
            "@type": "MonetaryAmount",
            "value": {"@type": "QuantitativeValue", "unitText": "MONTH"},
        },
        "url": f"https://www.liepin.com/a/{job_id}.shtml",
        "identifier": {
            "@type": "PropertyValue",
            "propertyID": "liepin.com",
            "value": job_id,
        },
        "experienceRequirements": "3-5年",
        "educationRequirements": "本科",
    }
    ld = json.dumps(payload, ensure_ascii=False)
    return (
        "<html><head>"
        '<meta name="description" '
        f'content="猎头顾问上海招聘{title}岗位，薪资{salary},公司规模1-49人">'
        f'<script type="application/ld+json">{ld}</script>'
        "</head><body>"
        f'<dd data-selector="job-intro-content">{description}</dd>'
        f"<script>var r = {{&quot;recruiterName&quot;:&quot;{recruiter}&quot;,"
        "&quot;recruiterTitle&quot;:&quot;猎头顾问&quot;};</script>"
        "</body></html>"
    )


def _search_fetcher(pages: dict[int, list[dict]], calls: list[dict] | None = None):
    def fetch(payload: dict) -> dict:
        if calls is not None:
            calls.append(payload)
        page = int(payload["data"]["mainSearchPcConditionForm"]["currentPage"])
        return _search_response(pages.get(page, []))

    return fetch


def _detail_fetcher(pages: dict[str, str], calls: list[str] | None = None):
    def fetch(url: str) -> str:
        if calls is not None:
            calls.append(url)
        return pages[url]

    return fetch


# ── 开关与参数 ─────────────────────────────────────────────────────────────


def test_crawl_liepin_disabled_by_default(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    called = {"n": 0}

    def search_fetcher(payload: dict) -> dict:
        called["n"] += 1
        return _search_response([])

    with pytest.raises(CrawlError) as exc:
        crawl_liepin(
            user=org["user"], keyword="量化", city="上海", search_fetcher=search_fetcher
        )
    assert exc.value.status == HTTPStatus.BAD_REQUEST
    assert "默认关闭" in exc.value.message
    assert called["n"] == 0
    assert LeadPost.objects.count() == 0
    assert LeadCrawlBatch.objects.count() == 0


def test_crawl_liepin_requires_keyword_and_known_city(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    with pytest.raises(CrawlError) as exc:
        crawl_liepin(user=org["user"], keyword="", city="上海")
    assert "关键词" in exc.value.message

    with pytest.raises(CrawlError) as exc:
        crawl_liepin(user=org["user"], keyword="量化", city="火星")
    assert "城市" in exc.value.message

    with pytest.raises(CrawlError) as exc:
        crawl_liepin(user=org["user"], keyword="量化", city="")
    assert "城市" in exc.value.message


# ── 真实抓取流程（注入 fetcher，离线）──────────────────────────────────────


def test_crawl_liepin_fetches_headhunter_details_and_filters_other_kinds(
    org, monkeypatch
):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    calls: list[dict] = []
    detail_calls: list[str] = []
    cards = [
        _card("83265277", title="私募量化研究员"),
        _card("90000001", title="企业直招岗位", kind="2"),
    ]
    search = _search_fetcher({0: cards}, calls)
    details = _detail_fetcher(
        {
            "https://www.liepin.com/a/83265277.shtml": _detail_html(
                "私募量化研究员", job_id="83265277"
            )
        },
        detail_calls,
    )

    result = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        search_fetcher=search,
        detail_fetcher=details,
        max_pages=1,
    )
    assert result.fetched == 1
    assert result.imported == 1
    assert result.duplicates == 0
    assert result.skipped == 0
    assert result.limit_reached is False
    assert len(calls) == 1
    form = calls[0]["data"]["mainSearchPcConditionForm"]
    assert form["key"] == "量化"
    assert form["city"] == "020"
    assert form["dq"] == "020"
    assert form["jobKind"] == "1"
    assert form["currentPage"] == 0
    assert form["pageSize"] == 40
    assert calls[0]["data"]["passThroughForm"]["sfrom"] == "search_job_pc"
    assert detail_calls == ["https://www.liepin.com/a/83265277.shtml"]

    lead = LeadPost.objects.get()
    assert lead.source_kind == LeadPost.SourceKind.LIEPIN_CRAWLER
    assert lead.title == "私募量化研究员"
    assert lead.publisher == "肖先生"
    assert lead.city == "上海"
    assert lead.salary == "50-80k·24薪"
    assert lead.experience == "3-5年"
    assert lead.education == "本科"
    assert "负责股票量化策略研究" in lead.description
    assert lead.external_id == "83265277"
    assert lead.source_url == "https://www.liepin.com/a/83265277.shtml"
    assert lead.raw_payload["masked_company"] == "某上海基金/证券/期货公司"
    assert lead.raw_payload["recruiter_title"] == "猎头顾问"

    batch = LeadCrawlBatch.objects.get()
    assert batch.fetched == 1
    assert batch.imported == 1
    assert batch.created_by == org["user"]


def test_crawl_liepin_paginates_and_stops_on_empty_page(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    calls: list[dict] = []
    search = _search_fetcher(
        {0: [_card("10000001")], 1: [_card("10000002")], 2: []}, calls
    )
    details = _detail_fetcher(
        {
            "https://www.liepin.com/a/10000001.shtml": _detail_html(job_id="10000001"),
            "https://www.liepin.com/a/10000002.shtml": _detail_html(job_id="10000002"),
        }
    )
    result = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="020",
        search_fetcher=search,
        detail_fetcher=details,
        max_pages=3,
    )
    assert result.fetched == 2
    assert result.imported == 2
    pages = [c["data"]["mainSearchPcConditionForm"]["currentPage"] for c in calls]
    assert pages == [0, 1, 2]
    assert LeadPost.objects.count() == 2


def test_crawl_liepin_dedupes_and_skips_detail_fetch_for_existing(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    detail_calls: list[str] = []
    search = _search_fetcher({0: [_card("83265277")]})
    details = _detail_fetcher(
        {"https://www.liepin.com/a/83265277.shtml": _detail_html(job_id="83265277")},
        detail_calls,
    )
    first = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        search_fetcher=search,
        detail_fetcher=details,
    )
    assert first.imported == 1
    assert len(detail_calls) == 1

    second = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        search_fetcher=search,
        detail_fetcher=details,
    )
    assert second.fetched == 1
    assert second.imported == 0
    assert second.duplicates == 1
    assert len(detail_calls) == 1
    assert LeadPost.objects.count() == 1
    assert LeadCrawlBatch.objects.count() == 2


def test_crawl_liepin_daily_limit_stops_and_marks_limit_reached(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    monkeypatch.setenv("HRP_LIEPIN_DAILY_LIMIT", "2")
    cards = [_card("20000001"), _card("20000002"), _card("20000003")]
    detail_calls: list[str] = []
    search = _search_fetcher({0: cards})
    details = _detail_fetcher(
        {
            "https://www.liepin.com/a/20000001.shtml": _detail_html(job_id="20000001"),
            "https://www.liepin.com/a/20000002.shtml": _detail_html(job_id="20000002"),
            "https://www.liepin.com/a/20000003.shtml": _detail_html(job_id="20000003"),
        },
        detail_calls,
    )
    result = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        search_fetcher=search,
        detail_fetcher=details,
    )
    assert result.fetched == 2
    assert result.imported == 2
    assert result.limit_reached is True
    assert len(detail_calls) == 2
    assert LeadPost.objects.count() == 2
    batch = LeadCrawlBatch.objects.get()
    assert batch.fetched == 2
    assert batch.limit_reached is True

    with pytest.raises(CrawlError) as exc:
        crawl_liepin(
            user=org["user"],
            keyword="量化",
            city="上海",
            search_fetcher=search,
            detail_fetcher=details,
        )
    assert exc.value.status == HTTPStatus.TOO_MANY_REQUESTS
    assert "上限" in exc.value.message
    assert LeadCrawlBatch.objects.count() == 1
    assert LeadPost.objects.count() == 2


def test_crawl_liepin_challenge_page_stops_without_partial_writes(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    cards = [_card("30000001"), _card("30000002")]
    search = _search_fetcher({0: cards})
    challenge = "<html><body>请稍候，正在校验访问环境</body></html>"
    details = _detail_fetcher(
        {
            "https://www.liepin.com/a/30000001.shtml": _detail_html(job_id="30000001"),
            "https://www.liepin.com/a/30000002.shtml": challenge,
        }
    )
    with pytest.raises(CrawlError) as exc:
        crawl_liepin(
            user=org["user"],
            keyword="量化",
            city="上海",
            search_fetcher=search,
            detail_fetcher=details,
        )
    assert "风控" in exc.value.message or "验证" in exc.value.message
    assert exc.value.status == HTTPStatus.TOO_MANY_REQUESTS
    assert LeadPost.objects.count() == 0
    assert LeadCrawlBatch.objects.count() == 0


def test_crawl_liepin_skips_soft404_and_paused_jobs(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    cards = [_card("40000001"), _card("40000002"), _card("40000003")]
    search = _search_fetcher({0: cards})
    soft404 = (
        "<html><body>我们找遍了所有地方，此页面似乎不存在，"
        "4s 后将进入猎聘首页</body></html>"
    )
    paused = "<html><body><div>该职位已暂停招聘</div></body></html>"
    details = _detail_fetcher(
        {
            "https://www.liepin.com/a/40000001.shtml": soft404,
            "https://www.liepin.com/a/40000002.shtml": paused,
            "https://www.liepin.com/a/40000003.shtml": _detail_html(job_id="40000003"),
        }
    )
    result = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        search_fetcher=search,
        detail_fetcher=details,
    )
    assert result.fetched == 3
    assert result.imported == 1
    assert result.skipped == 2
    lead = LeadPost.objects.get()
    assert lead.external_id == "40000003"
    assert LeadCrawlBatch.objects.get().skipped == 2


def test_crawl_liepin_rejects_non_liepin_detail_links(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    called = {"n": 0}

    def detail_fetcher(url: str) -> str:
        called["n"] += 1
        return _detail_html()

    search = _search_fetcher(
        {0: [_card("50000001", link="https://evil.example.com/a/50000001.shtml")]}
    )
    with pytest.raises(CrawlError) as exc:
        crawl_liepin(
            user=org["user"],
            keyword="量化",
            city="上海",
            search_fetcher=search,
            detail_fetcher=detail_fetcher,
        )
    assert "猎聘" in exc.value.message
    assert called["n"] == 0
    assert LeadPost.objects.count() == 0


def test_crawl_liepin_bad_search_shape_raises_readable_error(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")

    def bad_search(payload: dict) -> dict:
        return {"flag": 0, "msg": "风控"}

    with pytest.raises(CrawlError) as exc:
        crawl_liepin(
            user=org["user"],
            keyword="量化",
            city="上海",
            search_fetcher=bad_search,
            detail_fetcher=lambda url: _detail_html(),
        )
    assert "返回异常" in exc.value.message or "风控" in exc.value.message
    assert LeadPost.objects.count() == 0


# ── 最小间隔 ───────────────────────────────────────────────────────────────


def test_min_interval_default_and_env(monkeypatch):
    _clear_liepin_env(monkeypatch)
    assert crawler.DEFAULT_INTERVAL_MS == 1500
    assert crawler._interval_ms() == 1500
    monkeypatch.setenv("HRP_LIEPIN_INTERVAL_MS", "0")
    assert crawler._interval_ms() == 0
    monkeypatch.setenv("HRP_LIEPIN_INTERVAL_MS", "abc")
    assert crawler._interval_ms() == 1500


def test_wait_for_interval_sleeps_between_requests(monkeypatch):
    _clear_liepin_env(monkeypatch)
    sleeps: list[float] = []
    monkeypatch.setattr(crawler.time, "sleep", sleeps.append)
    now = {"t": 50.0}
    monkeypatch.setattr(crawler.time, "monotonic", lambda: now["t"])
    crawler._wait_for_interval()
    assert sleeps == []
    now["t"] = 50.5
    crawler._wait_for_interval()
    assert len(sleeps) == 1
    assert sleeps[0] == pytest.approx(1.0, abs=0.01)


# ── 默认 HTTP 搜索 fetcher 契约（本地服务端，离线）─────────────────────────


class _SearchServerState:
    def __init__(self) -> None:
        self.requests: list[dict] = []


@pytest.fixture
def search_api():
    state = _SearchServerState()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            state.requests.append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
            )
            payload = _search_response([_card("83265277")])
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
    state.base_url = f"http://127.0.0.1:{server.server_address[1]}/api/search"  # type: ignore[attr-defined]
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


def test_default_http_search_fetcher_headers_payload_and_optional_cookie(
    org, monkeypatch, search_api
):
    _clear_liepin_env(monkeypatch)
    monkeypatch.setenv("HRP_LIEPIN_ENABLED", "1")
    monkeypatch.setenv("HRP_LIEPIN_INTERVAL_MS", "0")
    monkeypatch.setenv("HRP_LIEPIN_SEARCH_URL", search_api.base_url)
    monkeypatch.setenv("HRP_LIEPIN_COOKIE", "sid=demo-cookie")
    details = _detail_fetcher(
        {"https://www.liepin.com/a/83265277.shtml": _detail_html(job_id="83265277")}
    )
    result = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        detail_fetcher=details,
        max_pages=1,
    )
    assert result.imported == 1
    request = search_api.requests[0]
    assert request["path"] == "/api/search"
    headers = request["headers"]
    assert headers["content-type"].startswith("application/json")
    assert headers["origin"] == "https://www.liepin.com"
    assert headers["referer"] == "https://www.liepin.com/"
    assert headers["x-client-type"] == "web"
    assert headers["x-fscp-version"] == "1.1"
    assert headers["x-requested-with"] == "XMLHttpRequest"
    assert headers["x-fscp-std-info"] == '{"client_id": "40108"}'
    assert headers["x-fscp-trace-id"]
    assert "Mozilla" in headers["user-agent"]
    assert headers["cookie"] == "sid=demo-cookie"
    form = request["body"]["data"]["mainSearchPcConditionForm"]
    assert form["jobKind"] == "1"
    assert form["key"] == "量化"
    assert form["city"] == "020"
    assert form["currentPage"] == 0

    monkeypatch.delenv("HRP_LIEPIN_COOKIE", raising=False)
    second = crawl_liepin(
        user=org["user"],
        keyword="量化",
        city="上海",
        detail_fetcher=details,
        max_pages=1,
    )
    assert second.imported == 0
    assert second.duplicates == 1
    assert search_api.requests[1]["headers"].get("cookie", "") == ""


# ── 管理命令 ───────────────────────────────────────────────────────────────


def test_crawl_liepin_command_disabled_raises_readable_error(org, monkeypatch):
    _clear_liepin_env(monkeypatch)
    User.objects.filter(pk=org["user"].pk).update(username="demo_consultant")
    with pytest.raises(CommandError) as exc:
        call_command("crawl_liepin_leads", "--keyword", "量化", "--city", "上海")
    assert "默认关闭" in str(exc.value)
    assert LeadCrawlBatch.objects.count() == 0


def test_crawl_liepin_command_prints_result(org, monkeypatch):
    User.objects.filter(pk=org["user"].pk).update(username="demo_consultant")

    def fake_crawl(**kwargs) -> CrawlResult:
        assert kwargs["keyword"] == "量化"
        assert kwargs["city"] == "上海"
        return CrawlResult(
            fetched=2, imported=1, duplicates=1, skipped=0, limit_reached=False
        )

    monkeypatch.setattr(
        "hrp.leads.management.commands.crawl_liepin_leads.crawl_liepin", fake_crawl
    )
    out = []
    call_command(
        "crawl_liepin_leads",
        "--keyword",
        "量化",
        "--city",
        "上海",
        "--max-pages",
        "1",
        stdout=type("Out", (), {"write": staticmethod(out.append)})(),
    )
    assert any("抓取完成" in line and "imported=1" in line for line in out)
