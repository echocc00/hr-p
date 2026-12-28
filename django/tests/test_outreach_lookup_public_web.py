# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import urllib.request

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.leads.importers import LeadImportError
from hrp.leads.link_import import FetchedPage
from hrp.leads.link_import import _SafeRedirectHandler
from hrp.leads.link_import import validate_public_url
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
        raise RuntimeError(msg)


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


def test_collect_skips_social_domains_without_fetching(target):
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
    assert result.candidates == []
    assert len(result.errors) == 2
    assert all("已跳过社交平台站内抓取" in err for err in result.errors)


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
    assert [c.value for c in result.candidates] == ["search@example.com"]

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
