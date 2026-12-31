# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.leads.importers import LeadImportError
from hrp.leads.link_import import FetchedPage
from hrp.leads.link_import import _SafeRedirectHandler
from hrp.leads.link_import import validate_public_url
from hrp.leads.search_providers import BochaSearchProvider
from hrp.leads.search_providers import SearchError
from hrp.outreach import lookup_public_web
from hrp.outreach import services
from hrp.outreach.lookup_public_web import collect_public_web_candidates
from hrp.outreach.lookup_public_web import extract_candidates


class _NoopSearch:
    name = "noop"

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        return []


class _StaticSearch:
    name = "static"

    def __init__(self, urls):
        self.urls = urls

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        return [
            {"title": f"result-{index}", "url": url, "snippet": "", "content": ""}
            for index, url in enumerate(self.urls[:limit])
        ]


class _BrokenSearch:
    name = "broken"

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        msg = "搜索网关连接失败或超时，请稍后重试"
        raise SearchError(msg)


pytestmark = pytest.mark.django_db


@pytest.fixture
def target():
    team = Team.objects.create(name="华东一组", code="east-web")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return services.create_target(user=user, name="周明", company="某量化私募")


@pytest.fixture
def patched_validation(monkeypatch):
    monkeypatch.setattr(
        lookup_public_web, "validate_public_url", lambda url: url.strip()
    )


def test_validate_public_url_rejects_unsafe_urls():
    with pytest.raises(LeadImportError) as excinfo:
        validate_public_url("file:///etc/passwd")
    assert "仅支持 http/https 链接" in excinfo.value.message
    with pytest.raises(LeadImportError) as excinfo:
        validate_public_url("http://127.0.0.1:8000/team")
    assert "仅支持公网" in excinfo.value.message
    with pytest.raises(LeadImportError) as excinfo:
        validate_public_url("http://10.0.0.1/internal")
    assert "仅支持公网" in excinfo.value.message
    with pytest.raises(LeadImportError) as excinfo:
        validate_public_url("http://169.254.169.254/latest/meta-data")
    assert "仅支持公网" in excinfo.value.message
    with pytest.raises(LeadImportError) as excinfo:
        validate_public_url("http://user:pass@example.com/team")
    assert "不允许包含账号密码" in excinfo.value.message
    with pytest.raises(LeadImportError) as excinfo:
        validate_public_url("http://example.com:99999/team")
    assert "端口不合法" in excinfo.value.message


def test_redirect_to_internal_address_is_rejected():
    handler = _SafeRedirectHandler()
    request = urllib.request.Request("https://example.com/")
    with pytest.raises(LeadImportError) as excinfo:
        handler.redirect_request(
            request, None, 302, "Found", {}, "http://127.0.0.1/admin"
        )
    assert "仅支持公网" in excinfo.value.message


def test_collect_rejects_private_and_non_http_urls(target):
    called = []

    def fetcher(url):
        called.append(url)
        msg = "不应调用抓取"
        raise AssertionError(msg)

    result = collect_public_web_candidates(
        target,
        urls=[
            "http://127.0.0.1:8000/team",
            "file:///etc/passwd",
            "http://169.254.169.254/latest/meta-data",
        ],
        fetcher=fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.candidates == []
    assert called == []
    joined = "\n".join(result.errors)
    assert "仅支持公网" in joined
    assert "仅支持 http/https 链接" in joined
    assert len(result.errors) == 3


def test_collect_records_social_links_without_fetching(target):
    called = []

    def fetcher(url):
        called.append(url)
        msg = "不应调用抓取"
        raise AssertionError(msg)

    result = collect_public_web_candidates(
        target,
        urls=[
            "https://www.linkedin.com/in/someone",
            "https://x.com/someone",
        ],
        fetcher=fetcher,
        search_provider=_NoopSearch(),
    )
    assert called == []
    assert result.errors == []
    found = {(c.kind, c.value, c.label) for c in result.candidates}
    assert ("linkedin", "https://www.linkedin.com/in/someone", "领英") in found
    assert ("social", "https://x.com/someone", "X（Twitter）") in found

    result = collect_public_web_candidates(
        target,
        urls=["https://www.linkedin.com/company/demo"],
        fetcher=fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.candidates == []
    assert len(result.errors) == 1
    assert "已跳过社交平台站内抓取" in result.errors[0]


def test_extract_candidates_domestic_social_platforms():
    html = """
    <html><head><title>团队主页</title></head><body>
      <a href="https://weibo.com/u/123456">微博</a>
      <a href="https://m.weibo.cn/u/123456">微博移动</a>
      <a href="https://www.zhihu.com/people/zhang-san">知乎</a>
      <a href="https://www.xiaohongshu.com/user/profile/xhs123">小红书</a>
      <a href="https://xhslink.com/a/abc">小红书短链</a>
      <a href="https://www.douyin.com/user/dy123">抖音</a>
      <a href="https://v.douyin.com/xyz/">抖音短链</a>
      <a href="https://maimai.cn/profile/detail?dstu=abc">脉脉</a>
      <a href="https://mp.weixin.qq.com/s/abc">微信文章</a>
      <a href="https://space.bilibili.com/123">B站</a>
      <a href="https://b23.tv/abc">B站短链</a>
      <a href="https://www.douban.com/people/abc/">豆瓣</a>
      <a href="https://www.kuaishou.com/profile/abc">快手</a>
      <a href="https://www.toutiao.com/c/user/token/abc/">头条</a>
      <a href="https://www.youtube.com/@someone">YouTube</a>
      <p>文中链接：https://www.zhihu.com/people/plain-text-demo。</p>
      <a href="https://example.com/other">官网</a>
    </body></html>
    """
    candidates = extract_candidates(html, "https://example.com/team")
    social = {c.value: c.label for c in candidates if c.kind == "social"}
    assert social == {
        "https://weibo.com/u/123456": "微博",
        "https://m.weibo.cn/u/123456": "微博",
        "https://www.zhihu.com/people/zhang-san": "知乎",
        "https://www.xiaohongshu.com/user/profile/xhs123": "小红书",
        "https://xhslink.com/a/abc": "小红书",
        "https://www.douyin.com/user/dy123": "抖音",
        "https://v.douyin.com/xyz/": "抖音",
        "https://maimai.cn/profile/detail?dstu=abc": "脉脉",
        "https://mp.weixin.qq.com/s/abc": "微信",
        "https://space.bilibili.com/123": "哔哩哔哩",
        "https://b23.tv/abc": "哔哩哔哩",
        "https://www.douban.com/people/abc/": "豆瓣",
        "https://www.kuaishou.com/profile/abc": "快手",
        "https://www.toutiao.com/c/user/token/abc/": "今日头条",
        "https://www.youtube.com/@someone": "YouTube",
        "https://www.zhihu.com/people/plain-text-demo": "知乎",
    }


def test_collect_records_domestic_social_links_from_paste_and_search(target):
    called = []

    def fetcher(url):
        called.append(url)
        msg = "不应抓取社交平台"
        raise AssertionError(msg)

    result = collect_public_web_candidates(
        target,
        urls=[
            "https://www.zhihu.com/people/zhouming",
            "https://weibo.cn/u/123456",
        ],
        fetcher=fetcher,
        search_provider=_StaticSearch(
            [
                "https://www.xiaohongshu.com/user/profile/xhs123",
                "https://b23.tv/xyz",
                "https://www.douyin.com/user/dy123",
            ]
        ),
    )
    assert called == []
    assert result.errors == []
    labels = {c.value: c.label for c in result.candidates}
    assert labels == {
        "https://www.zhihu.com/people/zhouming": "知乎",
        "https://weibo.cn/u/123456": "微博",
        "https://www.xiaohongshu.com/user/profile/xhs123": "小红书",
        "https://b23.tv/xyz": "哔哩哔哩",
        "https://www.douyin.com/user/dy123": "抖音",
    }


def test_extract_candidates_emails_phones_and_links():
    page_url = "https://example.com/team/zhouming"
    html = """
    <html>
      <head><title>周明 · 团队页</title><style>.x{color:red}</style></head>
      <body>
        <p>联系邮箱：<a href="mailto:zhou.ming@example.com">邮件</a></p>
        <p>备用邮箱：zhou.ming@example.com，图片 logo@2x.png，不完整 lin.jia@</p>
        <p>电话：<a href="tel:+86 138 0000 1234">+86 138 0000 1234</a></p>
        <p>手机：138-0000-1234 座机：021-12345678</p>
        <a href="https://www.linkedin.com/in/zhouming-demo">领英主页</a>
        <a href="https://github.com/zhouming/repo">GitHub 项目</a>
        <a href="https://github.com/features">功能页</a>
        <a href="https://x.com/zhouming_demo">X 主页</a>
        <a href="javascript:void(0)">脚本链接</a>
        <script>var mail = "secret@example.com";</script>
      </body>
    </html>
    """
    candidates = extract_candidates(html, page_url)
    by_kind: dict[str, list] = {}
    for item in candidates:
        by_kind.setdefault(item.kind, []).append(item)

    emails = [c.value for c in by_kind.get("email", [])]
    assert emails == ["zhou.ming@example.com"]
    assert "secret@example.com" not in emails
    assert all("logo@2x.png" not in c.value for c in candidates)

    phones = [c.value for c in by_kind.get("phone", [])]
    assert set(phones) == {
        "+86 138 0000 1234",
        "138-0000-1234",
        "021-12345678",
    }

    linkedin = by_kind["linkedin"][0]
    assert linkedin.value == "https://www.linkedin.com/in/zhouming-demo"
    assert linkedin.label == "领英"
    github_values = [c.value for c in by_kind.get("github", [])]
    assert github_values == ["https://github.com/zhouming"]
    assert by_kind["github"][0].label == "GitHub"
    social = by_kind["social"][0]
    assert social.value == "https://x.com/zhouming_demo"
    assert social.label == "X（Twitter）"

    for item in candidates:
        assert item.source_url == page_url
        assert "周明 · 团队页" in item.evidence
        assert len(item.evidence) <= 200


def test_extract_candidates_strips_mailto_query():
    html = '<a href="mailto:a@example.com?subject=hi">邮件</a>'
    items = extract_candidates(html, "https://example.com/team")
    assert [item.value for item in items] == ["a@example.com"]


def test_extract_candidates_does_not_guess_incomplete_values():
    html = "<html><body><p>联系方式：lin.jia@</p><p>电话：123456</p></body></html>"
    assert extract_candidates(html, "https://example.com/team") == []


def test_collect_public_web_with_injected_fetcher_extracts_and_dedupes(
    target, patched_validation
):
    pages = {
        "https://example.com/team": FetchedPage(
            url="https://example.com/team",
            content_type="text/html; charset=utf-8",
            text=(
                "<html><title>团队</title><body>"
                "<p>邮箱：a@example.com</p>"
                "<a href='https://www.linkedin.com/in/zhouming'>领英</a>"
                "</body></html>"
            ),
        ),
        "https://example.com/about": FetchedPage(
            url="https://example.com/about",
            content_type="text/html",
            text=(
                "<html><body><p>联系 a@example.com</p>"
                "<a href='https://github.com/zhouming'>GitHub</a></body></html>"
            ),
        ),
    }
    calls = []

    def fetcher(url):
        calls.append(url)
        return pages[url]

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/team", "https://example.com/about"],
        fetcher=fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.errors == []
    assert calls == ["https://example.com/team", "https://example.com/about"]
    emails = [c for c in result.candidates if c.kind == "email"]
    assert len(emails) == 1
    assert emails[0].value == "a@example.com"
    assert emails[0].source_url == "https://example.com/team"
    kinds = {c.kind for c in result.candidates}
    assert {"email", "linkedin", "github"} <= kinds


def test_collect_rejects_unexpected_content_type_and_maps_fetch_errors(
    target, patched_validation
):
    def pdf_fetcher(url):
        return FetchedPage(url=url, content_type="application/pdf", text="%PDF")

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/report.pdf"],
        fetcher=pdf_fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.candidates == []
    assert any("不是网页内容" in err for err in result.errors)

    def timeout_fetcher(url):
        msg = "链接抓取超时，请稍后再试"
        raise LeadImportError(msg)

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/slow"],
        fetcher=timeout_fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.candidates == []
    assert any("链接抓取超时" in err for err in result.errors)


def test_collect_limits_to_five_urls(target, patched_validation):
    calls = []

    def fetcher(url):
        calls.append(url)
        return FetchedPage(url=url, content_type="text/html", text="<p>无联系方式</p>")

    urls = [f"https://example.com/page-{i}" for i in range(7)]
    result = collect_public_web_candidates(
        target,
        urls=urls,
        fetcher=fetcher,
        search_provider=_NoopSearch(),
    )
    assert len(calls) == 5
    assert any("一次最多填写 5 条公开链接" in err for err in result.errors)


def test_collect_uses_search_provider_and_isolates_failure(target, patched_validation):
    calls = []

    def fetcher(url):
        calls.append(url)
        return FetchedPage(
            url=url,
            content_type="text/html",
            text="<p>邮箱：search@example.com</p>",
        )

    result = collect_public_web_candidates(
        target,
        urls=[],
        fetcher=fetcher,
        search_provider=_StaticSearch(
            [
                "https://example.com/hit",
                "https://www.linkedin.com/in/ignored",
            ]
        ),
    )
    assert calls == ["https://example.com/hit"]
    assert [c.value for c in result.candidates] == [
        "https://www.linkedin.com/in/ignored",
        "search@example.com",
    ]
    assert result.candidates[0].kind == "linkedin"
    assert all(c.provider == "static" for c in result.candidates)

    result = collect_public_web_candidates(
        target,
        urls=[],
        fetcher=fetcher,
        search_provider=_BrokenSearch(),
    )
    assert result.candidates == []
    assert any(
        "公开搜索失败" in err and "连接失败或超时" in err for err in result.errors
    )


def test_fetched_page_without_links_yields_no_candidates(target, patched_validation):
    def fetcher(url):
        return FetchedPage(url=url, content_type="text/html", text="<p>暂无信息</p>")

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/empty"],
        fetcher=fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.candidates == []
    assert result.errors == []


# ── Bocha A 路集成检查 (4 项) ─────────────────────────────────────────────


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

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
    def __init__(self, payload=None, error=None) -> None:
        self.payload = payload
        self.error = error
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append((request, timeout))
        if self.error is not None:
            raise self.error
        return _FakeResponse(self.payload)


def _bocha_payload(items: list[dict]) -> dict:
    return {"code": 200, "data": {"webPages": {"value": items}}}


def _collect_with_bocha_error(target, monkeypatch, error):
    recorder = _BochaRecorder(error=error)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    fetched = []

    def fetcher(url):
        fetched.append(url)
        return FetchedPage(
            url=url,
            content_type="text/html",
            text="<p>邮箱：pasted@example.com</p>",
        )

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/pasted"],
        fetcher=fetcher,
        search_provider=BochaSearchProvider("bocha-secret"),
    )
    return result, fetched


def test_bocha_a_path_check1_query_and_limit(target, patched_validation, monkeypatch):
    bocha_target = services.create_target(
        user=target.owner,
        name="周明",
        company="某量化私募",
        position="量化研究员",
    )
    payload = _bocha_payload(
        [
            {
                "name": "周明 团队页",
                "url": "https://example.com/profile/zhouming",
                "snippet": "量化研究员",
                "summary": "量化研究摘要",
            }
        ]
    )
    recorder = _BochaRecorder(payload=payload)
    monkeypatch.setenv("HRP_LEAD_SEARCH_PROVIDER", "bocha")
    monkeypatch.setenv("HRP_LEAD_SEARCH_API_KEY", "bocha-secret")
    monkeypatch.delenv("HRP_LEAD_SEARCH_BASE_URL", raising=False)
    monkeypatch.delenv("HRP_LEAD_SEARCH_TIMEOUT", raising=False)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    fetched = []

    def fetcher(url):
        fetched.append(url)
        return FetchedPage(
            url=url,
            content_type="text/html",
            text="<p>邮箱：bocha@example.com</p>",
        )

    result = collect_public_web_candidates(
        bocha_target,
        urls=[],
        fetcher=fetcher,
    )

    assert len(recorder.requests) == 1
    request, timeout = recorder.requests[0]
    assert request.full_url == "https://api.bocha.cn/v1/web-search"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer bocha-secret"
    assert timeout == 10.0
    body = json.loads(request.data.decode("utf-8"))
    assert body == {
        "query": "周明 某量化私募 量化研究员",
        "freshness": "noLimit",
        "summary": True,
        "count": 5,
    }
    assert fetched == ["https://example.com/profile/zhouming"]
    assert result.errors == []
    assert [c.value for c in result.candidates] == ["bocha@example.com"]
    assert result.candidates[0].provider == "bocha"


def test_bocha_a_path_check2_social_results_not_fetched(
    target, patched_validation, monkeypatch
):
    payload = _bocha_payload(
        [
            {
                "name": "领英主页",
                "url": "https://www.linkedin.com/in/zhouming-bocha",
                "snippet": "领英片段",
                "summary": "",
            },
            {
                "name": "微博主页",
                "url": "https://weibo.com/u/123456",
                "snippet": "微博片段",
                "summary": "",
            },
            {
                "name": "团队页",
                "url": "https://example.com/team",
                "snippet": "官网片段",
                "summary": "",
            },
            {
                "name": "知乎主页",
                "url": "https://www.zhihu.com/people/zhouming",
                "snippet": "知乎片段",
                "summary": "",
            },
        ]
    )
    recorder = _BochaRecorder(payload=payload)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    fetched = []

    def fetcher(url):
        fetched.append(url)
        return FetchedPage(url=url, content_type="text/html", text="<p>无</p>")

    result = collect_public_web_candidates(
        target,
        urls=[],
        fetcher=fetcher,
        search_provider=BochaSearchProvider("bocha-secret"),
    )

    assert fetched == ["https://example.com/team"]
    assert result.errors == []
    candidates = {(c.kind, c.value): c for c in result.candidates}
    assert (
        candidates[("linkedin", "https://www.linkedin.com/in/zhouming-bocha")].label
        == "领英"
    )
    assert candidates[("social", "https://weibo.com/u/123456")].label == "微博"
    assert (
        candidates[("social", "https://www.zhihu.com/people/zhouming")].label == "知乎"
    )
    assert all(
        "linkedin.com" not in url and "weibo.com" not in url and "zhihu.com" not in url
        for url in fetched
    )
    assert all(c.provider == "bocha" for c in result.candidates)


def test_bocha_a_path_check3_fetch_cap_and_pasted_priority(
    target, patched_validation, monkeypatch
):
    payload = _bocha_payload(
        [
            {
                "name": f"搜索页 {index}",
                "url": f"https://search.example.com/{index}",
                "snippet": "",
                "summary": "",
            }
            for index in range(1, 7)
        ]
    )
    recorder = _BochaRecorder(payload=payload)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)
    fetched = []

    def fetcher(url):
        fetched.append(url)
        return FetchedPage(url=url, content_type="text/html", text="<p>无</p>")

    result = collect_public_web_candidates(
        target,
        urls=[
            "https://pasted.example.com/1",
            "https://pasted.example.com/2",
        ],
        fetcher=fetcher,
        search_provider=BochaSearchProvider("bocha-secret"),
    )

    assert result.errors == []
    assert fetched == [
        "https://pasted.example.com/1",
        "https://pasted.example.com/2",
        "https://search.example.com/1",
        "https://search.example.com/2",
        "https://search.example.com/3",
    ]
    assert len(fetched) == 5
    body = json.loads(recorder.requests[0][0].data.decode("utf-8"))
    assert body["count"] == 5


def test_bocha_a_path_check4_evidence_snippet_with_summary_fallback(
    target, patched_validation, monkeypatch
):
    payload = _bocha_payload(
        [
            {
                "name": "微博主页",
                "url": "https://weibo.com/u/123",
                "snippet": "短片段证据",
                "summary": "长摘要不应优先",
            },
            {
                "name": "知乎主页",
                "url": "https://www.zhihu.com/people/zhouming",
                "snippet": "",
                "summary": "仅长摘要证据",
            },
        ]
    )
    recorder = _BochaRecorder(payload=payload)
    monkeypatch.setattr("hrp.leads.search_providers.urllib.request.urlopen", recorder)

    def fetcher(url):
        msg = "不应抓取社交平台"
        raise AssertionError(msg)

    result = collect_public_web_candidates(
        target,
        urls=[],
        fetcher=fetcher,
        search_provider=BochaSearchProvider("bocha-secret"),
    )

    assert result.errors == []
    candidates = {c.value: c for c in result.candidates}
    assert candidates["https://weibo.com/u/123"].evidence == "微博主页｜短片段证据"
    assert (
        candidates["https://www.zhihu.com/people/zhouming"].evidence
        == "知乎主页｜仅长摘要证据"
    )
    assert all(c.provider == "bocha" for c in result.candidates)


@pytest.mark.parametrize(
    ("status_code", "needle"),
    [(401, "鉴权失败"), (429, "请求过于频繁")],
)
def test_bocha_a_path_check4_http_errors_do_not_block_pasted_link(
    target, patched_validation, monkeypatch, status_code, needle
):
    error = urllib.error.HTTPError(
        "https://api.bocha.cn/v1/web-search",
        status_code,
        "err",
        {},
        io.BytesIO(b""),
    )
    result, fetched = _collect_with_bocha_error(target, monkeypatch, error)

    assert fetched == ["https://example.com/pasted"]
    assert [c.value for c in result.candidates if c.kind == "email"] == [
        "pasted@example.com"
    ]
    assert all(c.provider == "public_web" for c in result.candidates)
    assert any("公开搜索失败" in err and needle in err for err in result.errors)
    assert all("bocha-secret" not in err for err in result.errors)


@pytest.mark.parametrize(
    "error",
    [urllib.error.URLError("refused"), TimeoutError("timeout")],
    ids=["url-error", "timeout"],
)
def test_bocha_a_path_check4_network_errors_do_not_block_pasted_link(
    target, patched_validation, monkeypatch, error
):
    result, fetched = _collect_with_bocha_error(target, monkeypatch, error)

    assert fetched == ["https://example.com/pasted"]
    assert [c.value for c in result.candidates if c.kind == "email"] == [
        "pasted@example.com"
    ]
    assert all(c.provider == "public_web" for c in result.candidates)
    assert any(
        "公开搜索失败" in err and "连接失败或超时" in err for err in result.errors
    )
    assert all("bocha-secret" not in err for err in result.errors)


def test_search_and_fetch_unexpected_errors_are_sanitized(target, patched_validation):
    class _LeakySearch:
        name = "leaky"

        def search(self, query: str, limit: int = 5):
            msg = "internal-token=abc123 database=postgres://secret"
            raise RuntimeError(msg)

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/ok"],
        fetcher=lambda url: FetchedPage(url=url, content_type="text/html", text=""),
        search_provider=_LeakySearch(),
    )
    assert any("公开搜索失败，请稍后重试" in err for err in result.errors)
    assert all(
        "internal-token" not in err and "secret" not in err for err in result.errors
    )

    def leaky_fetcher(url):
        msg = "internal-token=abc123"
        raise RuntimeError(msg)

    result = collect_public_web_candidates(
        target,
        urls=["https://example.com/leak"],
        fetcher=leaky_fetcher,
        search_provider=_NoopSearch(),
    )
    assert result.candidates == []
    assert any("抓取失败，请稍后重试" in err for err in result.errors)
    assert all("internal-token" not in err for err in result.errors)
