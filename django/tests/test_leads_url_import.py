# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

import http.server
import json
import socket
import threading
import urllib.request
from email.message import Message
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.leads import link_import
from hrp.leads import services
from hrp.leads.importers import LeadImportError
from hrp.leads.importers import parse_html_job_postings
from hrp.leads.importers import parse_liepin_detail_html
from hrp.leads.importers import parse_posts
from hrp.leads.link_import import FetchedPage
from hrp.leads.link_import import fetch_url_posts
from hrp.leads.link_import import validate_public_url
from hrp.leads.models import LeadPost
from hrp.leads.services import LeadError

if TYPE_CHECKING:
    from urllib.request import Request

pytestmark = pytest.mark.django_db

LIVE_STYLE_DETAIL = (
    """<html><head>
<title>【上海 私募量化研究员招聘】-猎头顾问上海招聘信息-猎聘</title>
"""
    '<meta name="description" '
    'content="猎头顾问上海招聘私募量化研究员岗位，薪资50-80k·24薪,公司规模1-49人">\n'
    """<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "JobPosting",
  "title": "私募量化研究员 ",
  "description": "岗位职责：\\n1、负责股票量化策略研究；\\n2、熟悉 Python。",
  "datePosted": "2026-12-28T10:00:00",
  "hiringOrganization": {"@type": "Organization", "name": "某上海基金/证券/期货公司"},
  "jobLocation": {"@type": "Place", "address": {"addressLocality": "上海"}},
  "baseSalary": {
    "@type": "MonetaryAmount",
    "value": {"@type": "QuantitativeValue", "unitText": "MONTH"}
  },
  "url": "https://www.liepin.com/a/83265277.shtml",
  "identifier": {
    "@type": "PropertyValue",
    "propertyID": "liepin.com",
    "value": "83265277"
  },
  "experienceRequirements": "3-5年",
  "educationRequirements": "本科"
}
</script></head><body>
<dd data-selector="job-intro-content">岗位职责：
1、负责股票量化策略研究；</dd>
"""
    "<script>var recruiter = {&quot;recruiterName&quot;:&quot;肖先生&quot;,"
    "&quot;recruiterTitle&quot;:&quot;猎头顾问&quot;};</script>\n"
    "</body></html>"
)

FALLBACK_DETAIL = (
    """<html><head>
<title>【上海 高级量化研究员 招聘】-猎头顾问上海招聘信息-猎聘</title>
"""
    '<meta name="description" '
    'content="猎头顾问上海招聘高级量化研究员岗位，薪资40-60k·15薪,公司规模100-499人">\n'
    """</head><body>
<dd data-selector="job-intro-content">负责衍生品定价模型与策略回测。</dd>
</body></html>"""
)

JOBPOSTING_GENERIC = """<html><head><title>某公司</title>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"JobPosting","title":"期货研究员",
 "description":"负责期货研究与交易支持。",
 "hiringOrganization":{"@type":"Organization","name":"沪东期货有限公司"},
 "jobLocation":{"@type":"Place","address":{"addressLocality":"上海"}},
 "url":"https://example.com/jobs/generic-1"}
</script></head><body></body></html>"""

CHALLENGE_PAGE = "<html><body>请稍候，正在校验访问环境</body></html>"

SOFT404_PAGE = (
    "<html><body>我们找遍了所有地方，此页面似乎不存在，"
    "4s 后将进入猎聘首页</body></html>"
)

PAUSED_PAGE = "<html><body><div>该职位已暂停招聘</div></body></html>"


@pytest.fixture
def org():
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return {"team": team, "user": user}


# ── 解析器：猎聘详情页 / JSON-LD JobPosting ─────────────────────────────────


def test_parse_liepin_detail_uses_jsonld_and_extracts_recruiter_and_salary():
    item = parse_liepin_detail_html(
        LIVE_STYLE_DETAIL, "https://www.liepin.com/a/83265277.shtml"
    )
    assert item is not None
    assert item["title"] == "私募量化研究员"
    assert "负责股票量化策略研究" in item["description"]
    assert item["city"] == "上海"
    assert item["salary"] == "50-80k·24薪"
    assert item["publisher"] == "肖先生"
    assert item["masked_company"] == "某上海基金/证券/期货公司"
    assert item["external_id"] == "83265277"
    assert item["source_url"] == "https://www.liepin.com/a/83265277.shtml"
    assert item["experience"] == "3-5年"
    assert item["education"] == "本科"


def test_parse_jsonld_salary_bounds_are_formatted_readably():
    html = JOBPOSTING_GENERIC.replace(
        '"url":"https://example.com/jobs/generic-1"',
        '"baseSalary":{"@type":"MonetaryAmount","currency":"CNY",'
        '"value":{"@type":"QuantitativeValue","minValue":50000.0,'
        '"maxValue":80000.0,"unitText":"MONTH"}},'
        '"url":"https://example.com/jobs/generic-1"',
    )
    item = parse_liepin_detail_html(html, "https://example.com/jobs/generic-1")
    assert item is not None
    assert item["salary"] == "50000-80000/月"


def test_parse_liepin_detail_falls_back_to_intro_anchor_and_page_title():
    item = parse_liepin_detail_html(
        FALLBACK_DETAIL, "https://www.liepin.com/a/77763361.shtml"
    )
    assert item is not None
    assert item["title"] == "高级量化研究员"
    assert item["description"] == "负责衍生品定价模型与策略回测。"
    assert item["city"] == "上海"
    assert item["salary"] == "40-60k·15薪"
    assert item["external_id"] == "77763361"


def test_parse_html_job_postings_ignores_pages_without_jobposting():
    assert parse_html_job_postings(CHALLENGE_PAGE) == []
    items = parse_html_job_postings(JOBPOSTING_GENERIC)
    assert len(items) == 1
    assert items[0]["title"] == "期货研究员"


def test_parse_posts_rejects_url_kind():
    with pytest.raises(LeadImportError) as exc:
        parse_posts("https://www.liepin.com/a/1.shtml", "url")
    assert "链接" in exc.value.message


# ── 链接导入：注入 fetcher ──────────────────────────────────────────────────


def test_fetch_url_posts_liepin_detail_with_injected_fetcher():
    def fetcher(url: str) -> FetchedPage:
        return FetchedPage(url=url, content_type="text/html", text=LIVE_STYLE_DETAIL)

    items = fetch_url_posts("https://www.liepin.com/a/83265277.shtml", fetcher=fetcher)
    assert len(items) == 1
    assert items[0]["title"] == "私募量化研究员"
    assert items[0]["description"]
    assert items[0]["source_url"] == "https://www.liepin.com/a/83265277.shtml"


def test_fetch_url_posts_generic_jobposting_and_json_content():
    def html_fetcher(url: str) -> FetchedPage:
        return FetchedPage(url=url, content_type="text/html", text=JOBPOSTING_GENERIC)

    items = fetch_url_posts("https://example.com/jobs/generic-1", fetcher=html_fetcher)
    assert len(items) == 1
    assert items[0]["title"] == "期货研究员"
    assert items[0]["publisher"] == "沪东期货有限公司"

    def json_fetcher(url: str) -> FetchedPage:
        payload = json.dumps(
            {
                "jobs": [
                    {
                        "title": "JSON 链接职位",
                        "description": "负责数据分析。",
                        "url": "https://example.com/jobs/json-1",
                    }
                ]
            },
            ensure_ascii=False,
        )
        return FetchedPage(url=url, content_type="application/json", text=payload)

    json_items = fetch_url_posts(
        "https://example.com/api/job.json", fetcher=json_fetcher
    )
    assert json_items[0]["title"] == "JSON 链接职位"


def test_fetch_url_posts_supports_multiple_links_and_all_or_nothing():
    pages = {
        "https://www.liepin.com/a/83265277.shtml": LIVE_STYLE_DETAIL,
        "https://www.liepin.com/a/77763361.shtml": FALLBACK_DETAIL,
    }

    def fetcher(url: str) -> FetchedPage:
        return FetchedPage(url=url, content_type="text/html", text=pages[url])

    raw = "\n".join(pages.keys())
    items = fetch_url_posts(raw, fetcher=fetcher)
    assert [item["title"] for item in items] == ["私募量化研究员", "高级量化研究员"]

    def failing_fetcher(url: str) -> FetchedPage:
        if url.endswith("77763361.shtml"):
            msg = "链接抓取失败（HTTP 404）"
            raise LeadImportError(msg)
        return FetchedPage(url=url, content_type="text/html", text=LIVE_STYLE_DETAIL)

    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts(raw, fetcher=failing_fetcher)
    assert "第 2 条链接" in exc.value.message
    assert "404" in exc.value.message


def test_fetch_url_posts_rejects_empty_missing_fields_and_bad_scheme():
    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("  \n ", fetcher=lambda url: FetchedPage(url, "text/html", ""))
    assert "至少一条" in exc.value.message

    def fetcher(url: str) -> FetchedPage:
        return FetchedPage(
            url=url, content_type="text/html", text="<html><body>无职位</body></html>"
        )

    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("https://example.com/no-job", fetcher=fetcher)
    assert "未找到" in exc.value.message

    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("ftp://example.com/job", fetcher=fetcher)
    assert "http" in exc.value.message


def test_fetch_url_posts_missing_title_or_description_rejected_whole_batch():
    no_desc_html = """<html><head><script type="application/ld+json">
    {"@context":"https://schema.org","@type":"JobPosting","title":"缺正文职位",
     "description":"","url":"https://example.com/jobs/no-desc"}
    </script></head><body></body></html>"""

    def fetcher(url: str) -> FetchedPage:
        return FetchedPage(url=url, content_type="text/html", text=no_desc_html)

    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("https://example.com/jobs/no-desc", fetcher=fetcher)
    assert "JD 正文" in exc.value.message


def test_fetch_url_posts_liepin_challenge_soft404_and_paused_are_readable():
    challenge = CHALLENGE_PAGE

    def challenge_fetcher(url: str) -> FetchedPage:
        return FetchedPage(
            url="https://wow.liepin.com/t1012695/transit.html",
            content_type="text/html",
            text=challenge,
        )

    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts(
            "https://www.liepin.com/a/83265277.shtml", fetcher=challenge_fetcher
        )
    assert "风控" in exc.value.message or "验证" in exc.value.message

    for html, needle in [(SOFT404_PAGE, "不存在"), (PAUSED_PAGE, "暂停")]:
        with pytest.raises(LeadImportError) as exc:
            fetch_url_posts(
                "https://www.liepin.com/a/83265277.shtml",
                fetcher=lambda url, h=html: FetchedPage(url, "text/html", h),
            )
        assert needle in exc.value.message


# ── SSRF 防护与默认 fetcher 边界 ────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/job",
        "http://localhost/job",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/job",
        "http://192.168.1.10/job",
        "http://[::1]/job",
        "file:///etc/passwd",
        "ftp://example.com/job",
        "javascript:alert(1)",
    ],
)
def test_public_url_validation_rejects_non_public_and_non_http(url):
    with pytest.raises(LeadImportError) as exc:
        validate_public_url(url)
    assert exc.value.message


def test_default_fetcher_rejects_private_ip_without_opening_connection(monkeypatch):
    called = {"n": 0}

    def fake_open(request: Request, timeout: float):
        called["n"] += 1
        msg = "should not open"
        raise AssertionError(msg)

    monkeypatch.setattr(link_import, "_open_url", fake_open)
    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("http://127.0.0.1/job")
    assert "公网" in exc.value.message or "内网" in exc.value.message
    assert called["n"] == 0


class _FakeResponse:
    def __init__(
        self, body: bytes, url: str, content_type: str = "text/html; charset=utf-8"
    ):
        self._body = body
        self.url = url
        self.status = HTTPStatus.OK
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def geturl(self) -> str:
        return self.url

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_default_fetcher_size_limit_and_content_type(monkeypatch):
    monkeypatch.setattr(link_import, "validate_public_url", lambda url: None)
    monkeypatch.setattr(
        link_import,
        "_open_url",
        lambda request, timeout: _FakeResponse(
            LIVE_STYLE_DETAIL.encode("utf-8"), request.full_url
        ),
    )
    monkeypatch.setattr(link_import, "MAX_LINK_BYTES", 100)
    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("https://www.liepin.com/a/83265277.shtml")
    assert "过大" in exc.value.message

    monkeypatch.setattr(link_import, "MAX_LINK_BYTES", 2 * 1024 * 1024)
    monkeypatch.setattr(
        link_import,
        "_open_url",
        lambda request, timeout: _FakeResponse(
            b"%PDF-1.4", request.full_url, content_type="application/pdf"
        ),
    )
    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("https://www.liepin.com/a/83265277.shtml")
    assert "网页" in exc.value.message or "JSON" in exc.value.message


def test_default_fetcher_http_error_message(monkeypatch):
    monkeypatch.setattr(link_import, "validate_public_url", lambda url: None)

    def fake_open(request: Request, timeout: float):
        raise link_import.urllib.error.HTTPError(
            request.full_url,
            HTTPStatus.TOO_MANY_REQUESTS,
            "Too Many Requests",
            {},
            None,
        )

    monkeypatch.setattr(link_import, "_open_url", fake_open)
    with pytest.raises(LeadImportError) as exc:
        fetch_url_posts("https://www.liepin.com/a/83265277.shtml")
    assert "429" in exc.value.message or "风控" in exc.value.message


# ── 服务层：source_kind=url 入库与去重 ─────────────────────────────────────


def test_import_posts_url_persists_source_kind_and_dedupes(org):
    def fetcher(url: str) -> FetchedPage:
        return FetchedPage(url=url, content_type="text/html", text=LIVE_STYLE_DETAIL)

    first = services.import_posts(
        raw_text="https://www.liepin.com/a/83265277.shtml",
        source_kind="url",
        user=org["user"],
        fetcher=fetcher,
    )
    assert first.imported == 1
    assert first.duplicates == 0
    lead = LeadPost.objects.get()
    assert lead.source_kind == LeadPost.SourceKind.URL
    assert lead.source_kind == "url"
    assert lead.title == "私募量化研究员"
    assert lead.publisher == "肖先生"
    assert lead.salary == "50-80k·24薪"
    assert lead.external_id == "83265277"
    assert lead.source_url == "https://www.liepin.com/a/83265277.shtml"
    assert lead.raw_text == "https://www.liepin.com/a/83265277.shtml"
    assert lead.raw_payload["masked_company"] == "某上海基金/证券/期货公司"

    second = services.import_posts(
        raw_text="https://www.liepin.com/a/83265277.shtml",
        source_kind="url",
        user=org["user"],
        fetcher=fetcher,
    )
    assert second.imported == 0
    assert second.duplicates == 1
    assert LeadPost.objects.count() == 1


def test_import_posts_url_failure_raises_400_and_writes_nothing(org):
    with pytest.raises(LeadError) as exc:
        services.import_posts(
            raw_text="http://127.0.0.1/job",
            source_kind="url",
            user=org["user"],
        )
    assert exc.value.status == HTTPStatus.BAD_REQUEST
    assert LeadPost.objects.count() == 0


def test_source_kind_choices_include_url():
    values = [value for value, _ in LeadPost.SourceKind.choices]
    assert "url" in values
    assert "liepin_crawler" in values


# ── DNS pinning 与重定向边界 ────────────────────────────────────────────────


def test_validate_public_url_rejects_mixed_private_dns_result(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):  # noqa: A002
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ]

    monkeypatch.setattr(link_import.socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(LeadImportError) as exc:
        validate_public_url("https://mixed.example.com/job")
    assert "公网" in exc.value.message or "内网" in exc.value.message


def _start_http_server(handler_cls):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def test_pinned_connection_uses_validated_ip_and_original_host(monkeypatch):
    hits: list[tuple[str, str]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append((self.path, self.headers.get("Host", "")))
            body = b"<html>ok</html>"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002
            return

    server, thread = _start_http_server(Handler)
    try:
        port = server.server_port
        resolves: list[tuple[str, int]] = []

        def fake_resolve(host: str, resolved_port: int) -> str:
            resolves.append((host, resolved_port))
            assert host == "public.example.test"
            return "127.0.0.1"

        monkeypatch.setattr(link_import, "_resolve_public_address", fake_resolve)
        request = urllib.request.Request(f"http://public.example.test:{port}/ok")
        with link_import._open_url(request, 5.0) as response:  # noqa: SLF001
            assert response.read() == b"<html>ok</html>"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert resolves == [("public.example.test", port)]
    assert hits == [("/ok", f"public.example.test:{port}")]


def test_open_url_rejects_redirect_to_internal_address(monkeypatch):
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(HTTPStatus.FOUND)
            self.send_header(
                "Location", f"http://127.0.0.1:{self.server.server_port}/secret"
            )
            self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    server, thread = _start_http_server(Handler)
    original_resolve = link_import._resolve_public_address  # noqa: SLF001
    try:
        port = server.server_port

        def fake_resolve(host: str, resolved_port: int) -> str:
            if host == "public.example.test":
                return "127.0.0.1"
            return original_resolve(host, resolved_port)

        monkeypatch.setattr(link_import, "_resolve_public_address", fake_resolve)
        request = urllib.request.Request(f"http://public.example.test:{port}/start")
        with pytest.raises(LeadImportError) as exc:
            link_import._open_url(request, 5.0)  # noqa: SLF001
        assert "公网" in exc.value.message or "内网" in exc.value.message
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert hits == ["/start"]


def test_validate_link_url_rejects_overlong_and_control_characters():
    with pytest.raises(LeadImportError) as exc:
        link_import.validate_link_url("https://example.com/" + "a" * 600)
    assert "长度超限" in exc.value.message

    for bad in (
        "https://example.com/job 1",
        "https://example.com/job\n1",
        "https://example.com/\x00job",
    ):
        with pytest.raises(LeadImportError) as exc:
            link_import.validate_link_url(bad)
        assert "控制字符" in exc.value.message


def test_fetch_url_posts_stops_early_when_items_exceed_limit():
    calls = []

    def fetcher(url: str) -> FetchedPage:
        calls.append(url)
        page_idx = len(calls)
        jobs = [
            {
                "title": f"职位{page_idx}-{i}",
                "description": f"负责研究 {page_idx}-{i}。",
            }
            for i in range(120)
        ]
        return FetchedPage(
            url=url,
            content_type="application/json",
            text=json.dumps({"jobs": jobs}, ensure_ascii=False),
        )

    urls = "\n".join(f"https://example.com/jobs/{i}.json" for i in range(3))
    with pytest.raises(LeadImportError) as excinfo:
        fetch_url_posts(urls, fetcher=fetcher)
    assert "单次导入最多 200 条" in excinfo.value.message
    assert len(calls) == 2


def test_fetch_url_posts_json_plain_source_label_rejected_strictly():
    def fetcher(url: str) -> FetchedPage:
        payload = json.dumps(
            {
                "jobs": [
                    {
                        "title": "JSON 职位",
                        "description": "负责研究。",
                        "source_url": "猎聘",
                    }
                ]
            },
            ensure_ascii=False,
        )
        return FetchedPage(url=url, content_type="application/json", text=payload)

    with pytest.raises(LeadImportError) as excinfo:
        fetch_url_posts("https://example.com/jobs/plain.json", fetcher=fetcher)
    assert "第 1 条链接" in excinfo.value.message
    assert "来源链接不合法" in excinfo.value.message


def test_fetch_url_posts_json_missing_source_backfills_page_url():
    def fetcher(url: str) -> FetchedPage:
        payload = json.dumps(
            {"jobs": [{"title": "JSON 职位", "description": "负责研究。"}]},
            ensure_ascii=False,
        )
        return FetchedPage(url=url, content_type="application/json", text=payload)

    items = fetch_url_posts("https://example.com/jobs/page.json", fetcher=fetcher)
    assert items[0]["source_url"] == "https://example.com/jobs/page.json"
