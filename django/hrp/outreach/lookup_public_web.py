# ruff: noqa: RUF001, RUF002, RUF003
"""自动查找 · A 公开网页：安全抓取（复用 link_import 公网校验）与明示信息抽取。"""

from __future__ import annotations

import logging
import re
import urllib.parse
from dataclasses import dataclass
from dataclasses import replace
from html.parser import HTMLParser
from typing import Any

from hrp.leads.importers import LeadImportError
from hrp.leads.link_import import FetchedPage
from hrp.leads.link_import import fetch_public_page
from hrp.leads.link_import import validate_public_url
from hrp.leads.search_providers import SearchError
from hrp.leads.search_providers import get_search_provider

from .constants import EMAIL_MAX
from .constants import EMAIL_RE
from .constants import LOOKUP_EVIDENCE_MAX
from .constants import LOOKUP_KINDS
from .constants import LOOKUP_LABEL_MAX
from .constants import LOOKUP_MAX_PUBLIC_URLS
from .constants import LOOKUP_PROVIDER_MAX
from .constants import LOOKUP_VALUE_MAX
from .constants import PHONE_MAX
from .constants import URL_MAX
from .constants import is_valid_phone_number

logger = logging.getLogger(__name__)
SEARCH_LIMIT = 5
EVIDENCE_SNIPPET_MAX = 200
MAX_EXTRACTED_CANDIDATES = 60
ALLOWED_PAGE_CONTENT_TYPES = ("", "text/html", "application/xhtml+xml", "text/plain")
SHORT_URL_MAX = 90
MIN_TLD_LEN = 2
MIN_DOMAIN_LABELS = 2
MAX_TLD_LEN = 24

SOCIAL_DOMAINS: tuple[str, ...] = (
    "linkedin.com",
    "x.com",
    "twitter.com",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "weibo.com",
    "weibo.cn",
    "zhihu.com",
    "maimai.cn",
    "douyin.com",
    "iesdouyin.com",
    "xiaohongshu.com",
    "xhslink.com",
    "weixin.qq.com",
    "t.me",
    "telegram.me",
    "bilibili.com",
    "b23.tv",
    "douban.com",
    "kuaishou.com",
    "toutiao.com",
)
SOCIAL_HOST_LABELS: tuple[tuple[str, str], ...] = (
    ("x.com", "X（Twitter）"),
    ("twitter.com", "X（Twitter）"),
    ("facebook.com", "Facebook"),
    ("instagram.com", "Instagram"),
    ("youtube.com", "YouTube"),
    ("weibo.com", "微博"),
    ("weibo.cn", "微博"),
    ("zhihu.com", "知乎"),
    ("douban.com", "豆瓣"),
    ("bilibili.com", "哔哩哔哩"),
    ("b23.tv", "哔哩哔哩"),
    ("t.me", "Telegram"),
    ("telegram.me", "Telegram"),
    ("xiaohongshu.com", "小红书"),
    ("xhslink.com", "小红书"),
    ("maimai.cn", "脉脉"),
    ("douyin.com", "抖音"),
    ("iesdouyin.com", "抖音"),
    ("weixin.qq.com", "微信"),
    ("kuaishou.com", "快手"),
    ("toutiao.com", "今日头条"),
)
GITHUB_RESERVED: frozenset[str] = frozenset(
    {
        "about",
        "account",
        "apps",
        "codespaces",
        "collections",
        "contact",
        "copilot",
        "customer-stories",
        "dashboard",
        "enterprise",
        "events",
        "explore",
        "features",
        "issues",
        "join",
        "login",
        "marketplace",
        "models",
        "new",
        "notifications",
        "orgs",
        "organizations",
        "pricing",
        "pulls",
        "readme",
        "resources",
        "search",
        "security",
        "settings",
        "signup",
        "site",
        "solutions",
        "sponsors",
        "team",
        "topics",
        "trending",
        "users",
    }
)
FILE_TLDS = frozenset(
    {
        "png",
        "jpg",
        "jpeg",
        "gif",
        "webp",
        "svg",
        "ico",
        "css",
        "js",
        "mjs",
        "json",
        "pdf",
        "zip",
        "gz",
        "mp3",
        "mp4",
        "mov",
        "woff",
        "woff2",
        "ttf",
    }
)

EMAIL_PATTERN = re.compile(EMAIL_RE)
EMAIL_TEXT_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
CN_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d(?:[-\s]?\d{4}){2}(?!\d)")
LANDLINE_RE = re.compile(r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)")
INTL_PHONE_RE = re.compile(
    r"(?<![\d+])\+\d{1,3}[\s-]?\d{1,4}[\s-]?\d{3,4}[\s-]?\d{3,4}(?!\d)"
)
LINKEDIN_SLUG_RE = re.compile(r"[A-Za-z0-9\-_%]{2,100}")
GITHUB_USER_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
TEXT_URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
URL_TRAILING_CHARS = ".,;:!?)]}>\"'，。；：、）】》"


@dataclass(frozen=True)
class PublicWebCandidate:
    kind: str
    value: str
    label: str = ""
    source_url: str = ""
    evidence: str = ""
    provider: str = "public_web"


@dataclass
class PublicWebResult:
    candidates: list[PublicWebCandidate]
    errors: list[str]


class _PageCollector(HTMLParser):
    """收集标题、可见文本与锚点（跳过 script/style/noscript/template）。"""

    SKIP_TAGS = ("script", "style", "noscript", "template")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.hrefs: list[tuple[str, str]] = []
        self._in_title = False
        self._skip_depth = 0
        self._anchor_href: str | None = None
        self._anchor_text: list[str] = []

    def _flush_anchor(self) -> None:
        if self._anchor_href is None:
            return
        anchor_text = re.sub(r"\s+", " ", "".join(self._anchor_text)).strip()
        self.hrefs.append((self._anchor_href, anchor_text))
        self._anchor_href = None
        self._anchor_text = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if name == "title":
            self._in_title = True
            return
        if name == "a":
            self._flush_anchor()
            for key, value in attrs:
                if key.lower() == "href" and value and value.strip():
                    self._anchor_href = value.strip()
                    self._anchor_text = []
                    break

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in self.SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if name == "title":
            self._in_title = False
            return
        if name == "a":
            self._flush_anchor()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        stripped = data.strip()
        if stripped:
            self.text_parts.append(stripped)
        if self._anchor_href is not None:
            self._anchor_text.append(data)

    def finish(self) -> None:
        self._flush_anchor()


def _normalize_host(url: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def is_social_domain(url: str) -> bool:
    """是否属于不抓取站内页面的社交平台域名（仅作为外链候选）。"""
    host = _normalize_host(url)
    if not host:
        return False
    for domain in SOCIAL_DOMAINS:
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


def _social_platform(host: str) -> str:
    for domain, label in SOCIAL_HOST_LABELS:
        if host == domain or host.endswith(f".{domain}"):
            return label
    return ""


def _candidate_from_url(url: str) -> tuple[str, str, str] | None:  # noqa: PLR0911
    """把社交平台 URL 归一为 (kind, value, label)；仅产候选，不抓取站内页。"""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = _normalize_host(url)
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        path = parsed.path or ""
        if "/in/" not in path:
            return None
        slug = path.split("/in/", 1)[1].strip("/").split("/")[0]
        if not slug or not LINKEDIN_SLUG_RE.fullmatch(slug):
            return None
        return "linkedin", f"https://www.linkedin.com/in/{slug}", "领英"
    if host == "github.com":
        segments = [seg for seg in (parsed.path or "").split("/") if seg]
        if not segments:
            return None
        first = segments[0]
        if first.lower() in GITHUB_RESERVED or not GITHUB_USER_RE.fullmatch(first):
            return None
        return "github", f"https://github.com/{first}", "GitHub"
    platform = _social_platform(host)
    if not platform:
        return None
    clean_url = url.split("#", 1)[0]
    if len(clean_url) > URL_MAX:
        return None
    return "social", clean_url, platform


def _valid_email(raw: str) -> str:  # noqa: PLR0911
    email = raw.strip().strip("<>()[]\"'.,;:，。；：")
    if not email or len(email) > EMAIL_MAX:
        return ""
    if not EMAIL_PATTERN.fullmatch(email):
        return ""
    if not EMAIL_TEXT_RE.fullmatch(email):
        return ""
    domain = email.rsplit("@", 1)[1]
    labels = domain.split(".")
    if len(labels) < MIN_DOMAIN_LABELS or any(not label for label in labels):
        return ""
    tld = labels[-1].lower()
    if not (MIN_TLD_LEN <= len(tld) <= MAX_TLD_LEN and tld.isalpha()):
        return ""
    if tld in FILE_TLDS:
        return ""
    return email


def _valid_phone(raw: str) -> str:
    phone = re.sub(r"\s+", " ", raw or "").strip().strip(",;，。；")
    if not phone or len(phone) > PHONE_MAX or not is_valid_phone_number(phone):
        return ""
    return phone


def _evidence(title: str, snippet: str) -> str:
    clean = re.sub(r"\s+", " ", snippet or "").strip()
    text = f"{title}｜{clean}" if title and clean else (title or clean)
    return text[:EVIDENCE_SNIPPET_MAX]


def extract_candidates(  # noqa: C901, PLR0912, PLR0915
    html: str, page_url: str
) -> list[PublicWebCandidate]:
    """从公开页面明示内容抽取邮箱/电话/领英/GitHub/其他社交外链；不猜测/不拼接。"""
    collector = _PageCollector()
    collector.feed(html or "")
    collector.close()
    collector.finish()

    title = re.sub(r"\s+", " ", "".join(collector.title_parts)).strip()[:80]
    text = re.sub(r"\s+", " ", " ".join(collector.text_parts)).strip()

    items: list[PublicWebCandidate] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, value: str, label: str, snippet: str) -> None:
        if len(items) >= MAX_EXTRACTED_CANDIDATES:
            return
        if kind not in LOOKUP_KINDS:
            return
        key = (kind, value)
        if key in seen:
            return
        seen.add(key)
        items.append(
            PublicWebCandidate(
                kind=kind,
                value=value[:LOOKUP_VALUE_MAX],
                label=label[:LOOKUP_LABEL_MAX],
                source_url=page_url[:LOOKUP_VALUE_MAX],
                evidence=_evidence(title, snippet)[:LOOKUP_EVIDENCE_MAX],
            )
        )

    # 1) 外链：mailto / tel / 社交主页
    for href, anchor in collector.hrefs:
        lowered = href.lower()
        if lowered.startswith("mailto:"):
            raw_email = urllib.parse.unquote(href[7:].split("?", 1)[0])
            email = _valid_email(raw_email)
            if email:
                add("email", email, "公开网页", f"mailto:{email}")
            continue
        if lowered.startswith("tel:"):
            raw_phone = urllib.parse.unquote(href[4:].split("?", 1)[0])
            phone = _valid_phone(raw_phone)
            if phone:
                add("phone", phone, "公开网页", f"tel:{phone}")
            continue
        if lowered.startswith(("javascript:", "#", "data:")):
            continue
        absolute = urllib.parse.urljoin(page_url, href)
        found = _candidate_from_url(absolute)
        if found is not None:
            kind, value, label = found
            add(kind, value, label, anchor or f"{label} 主页链接")

    # 1b) 文本中明示的社交平台链接（仅作候选，不抓取）
    for match in TEXT_URL_RE.finditer(text):
        raw_url = match.group(0).rstrip(URL_TRAILING_CHARS)
        found = _candidate_from_url(raw_url)
        if found is None:
            continue
        kind, value, label = found
        add(kind, value, label, raw_url[:EVIDENCE_SNIPPET_MAX])

    # 2) 文本邮箱（要求完整明示地址，缺域名不产出）
    for match in EMAIL_TEXT_RE.finditer(text):
        email = _valid_email(match.group(0))
        if not email:
            continue
        start = max(0, match.start() - 30)
        end = min(len(text), match.end() + 30)
        add("email", email, "公开网页", text[start:end])

    # 3) 文本电话（国际号优先，避免被国内手机号规则重复命中）
    intl_spans: list[tuple[int, int]] = []
    for match in INTL_PHONE_RE.finditer(text):
        phone = _valid_phone(match.group(0))
        if not phone:
            continue
        intl_spans.append((match.start(), match.end()))
        start = max(0, match.start() - 30)
        end = min(len(text), match.end() + 30)
        add("phone", phone, "公开网页", text[start:end])
    for pattern in (CN_MOBILE_RE, LANDLINE_RE):
        for match in pattern.finditer(text):
            overlaps = any(
                s <= match.start() < e or s < match.end() <= e for s, e in intl_spans
            )
            if overlaps:
                continue
            phone = _valid_phone(match.group(0))
            if not phone:
                continue
            start = max(0, match.start() - 30)
            end = min(len(text), match.end() + 30)
            add("phone", phone, "公开网页", text[start:end])

    return items


def _short_url(url: str) -> str:
    clean = url.strip()
    if len(clean) <= SHORT_URL_MAX:
        return clean
    return f"{clean[:SHORT_URL_MAX]}…"


def _coerce_page(result: Any, url: str) -> FetchedPage:
    if isinstance(result, FetchedPage):
        return result
    if isinstance(result, str):
        return FetchedPage(url=url, content_type="text/html", text=result)
    if isinstance(result, dict):
        return FetchedPage(
            url=str(result.get("url") or url),
            content_type=str(result.get("content_type") or ""),
            text=str(result.get("text") or ""),
        )
    msg = "链接抓取返回结构不合法"
    raise LeadImportError(msg)


def _collect_search_hits(
    target: Any,
    *,
    existing: list[str],
    errors: list[str],
    search_provider: Any = None,
) -> list[dict[str, str]]:
    query = " ".join(
        str(part).strip()
        for part in (target.name, target.company, target.position)
        if str(part or "").strip()
    )
    if not query:
        return []
    try:
        provider = (
            search_provider if search_provider is not None else get_search_provider()
        )
        provider_name = (
            str(getattr(provider, "name", "") or "public_web")[:LOOKUP_PROVIDER_MAX]
            or "public_web"
        )
        results = provider.search(query, limit=SEARCH_LIMIT)
    except SearchError as exc:
        message = str(exc.message or "").strip() or "请稍后重试"
        errors.append(f"公开搜索失败：{message}")
        return []
    except Exception as exc:
        logger.warning("公开搜索执行异常：%s", type(exc).__name__)
        logger.debug("公开搜索异常详情", exc_info=True)
        errors.append("公开搜索失败，请稍后重试")
        return []
    hits: list[dict[str, str]] = []
    seen_urls = set(existing)
    for item in results or []:
        if not isinstance(item, dict):
            continue
        raw_url = str(item.get("url") or "").strip()
        if not raw_url.lower().startswith(("http://", "https://")):
            continue
        if raw_url in seen_urls:
            continue
        seen_urls.add(raw_url)
        hits.append(
            {
                "url": raw_url,
                "title": str(item.get("title") or "").strip(),
                "snippet": str(
                    item.get("snippet") or item.get("content") or ""
                ).strip(),
                "provider": provider_name,
            }
        )
    return hits


def collect_public_web_candidates(  # noqa: C901, PLR0912, PLR0915
    target: Any,
    *,
    urls: list[str] | None = None,
    fetcher: Any = None,
    search_provider: Any = None,
) -> PublicWebResult:
    """抓取公开链接（贴入/搜索返回）并抽取候选；社交平台链接只作候选不抓取。"""
    errors: list[str] = []
    candidates: list[PublicWebCandidate] = []
    seen: set[tuple[str, str]] = set()

    def add_candidate(cand: PublicWebCandidate) -> None:
        key = (cand.kind, cand.value)
        if key in seen:
            return
        seen.add(key)
        candidates.append(cand)

    def add_social_candidate(
        url: str,
        *,
        title: str = "",
        snippet: str = "",
        fallback: str = "",
        provider: str = "public_web",
    ) -> bool:
        found = _candidate_from_url(url)
        if found is None:
            return False
        kind, value, label = found
        evidence = _evidence(title, snippet) if (title or snippet) else fallback
        provider_name = provider[:LOOKUP_PROVIDER_MAX].strip() or "public_web"
        add_candidate(
            PublicWebCandidate(
                kind=kind,
                value=value[:LOOKUP_VALUE_MAX],
                label=label[:LOOKUP_LABEL_MAX],
                source_url=url[:LOOKUP_VALUE_MAX],
                evidence=(evidence or f"{label} 主页链接")[:LOOKUP_EVIDENCE_MAX],
                provider=provider_name,
            )
        )
        return True

    raw_urls = [str(item).strip() for item in (urls or []) if str(item).strip()]
    if len(raw_urls) > LOOKUP_MAX_PUBLIC_URLS:
        errors.append(
            f"一次最多填写 {LOOKUP_MAX_PUBLIC_URLS} 条公开链接，已忽略多余链接"
        )
        raw_urls = raw_urls[:LOOKUP_MAX_PUBLIC_URLS]
    pasted_urls: list[str] = []
    for raw_url in raw_urls:
        if raw_url not in pasted_urls:
            pasted_urls.append(raw_url)

    fetch_urls: list[str] = []
    fetch_providers: dict[str, str] = {}
    for raw_url in pasted_urls:
        if is_social_domain(raw_url):
            if not add_social_candidate(
                raw_url, fallback="顾问贴入公开链接（未抓取站内页）"
            ):
                errors.append(
                    f"已跳过社交平台站内抓取（{_short_url(raw_url)}）："
                    "该链接不是可识别的个人主页"
                )
            continue
        fetch_urls.append(raw_url)
        fetch_providers[raw_url] = "public_web"

    if len(fetch_urls) < LOOKUP_MAX_PUBLIC_URLS:
        for hit in _collect_search_hits(
            target,
            existing=pasted_urls,
            errors=errors,
            search_provider=search_provider,
        ):
            hit_url = hit["url"]
            hit_provider = (
                str(hit.get("provider") or "public_web")[:LOOKUP_PROVIDER_MAX].strip()
                or "public_web"
            )
            if is_social_domain(hit_url):
                add_social_candidate(
                    hit_url,
                    title=hit["title"],
                    snippet=hit["snippet"],
                    fallback="公开搜索返回的社交平台链接（未抓取站内页）",
                    provider=hit_provider,
                )
                continue
            if len(fetch_urls) >= LOOKUP_MAX_PUBLIC_URLS:
                continue
            fetch_urls.append(hit_url)
            fetch_providers.setdefault(hit_url, hit_provider)

    fetch = fetcher or fetch_public_page
    for raw_url in fetch_urls:
        try:
            safe_url = validate_public_url(raw_url)
        except LeadImportError as exc:
            errors.append(f"{_short_url(raw_url)}：{exc.message}")
            continue
        try:
            page = _coerce_page(fetch(safe_url), safe_url)
        except LeadImportError as exc:
            errors.append(f"{_short_url(safe_url)}：{exc.message}")
            continue
        except Exception as exc:
            logger.warning("公开网页抓取异常：%s", type(exc).__name__)
            logger.debug("公开网页抓取异常详情", exc_info=True)
            errors.append(f"{_short_url(safe_url)}：抓取失败，请稍后重试")
            continue
        content_type = (page.content_type or "").split(";")[0].strip().lower()
        if content_type not in ALLOWED_PAGE_CONTENT_TYPES:
            errors.append(
                f"{_short_url(safe_url)}：链接返回的不是网页内容"
                f"（{content_type}），已跳过"
            )
            continue
        page_url = page.url or safe_url
        page_provider = fetch_providers.get(raw_url, "public_web")
        for cand in extract_candidates(page.text, page_url):
            add_candidate(replace(cand, provider=page_provider))

    return PublicWebResult(candidates=candidates, errors=errors)
