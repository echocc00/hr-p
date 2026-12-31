# ruff: noqa: RUF001, RUF002
"""猎聘「猎头发布」低频抓取适配器（默认关闭）。

使用猎聘 PC 公开搜索接口（jobKind=1 猎头发布）+ 详情页 JSON-LD/正文锚点：
- 默认关闭，需 ``HRP_LIEPIN_ENABLED=1``；Cookie 可选；
- 每日上限默认 50 条（按当日 ``LeadCrawlBatch.fetched`` 聚合）；
- 请求最小间隔默认 1500ms；详情请求仅限 liepin.com 域名；
- 遇验证/风控挑战页立即停止且不落半成品；不绕过验证码、不使用代理池。
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from hrp.audit.services import log_event

from .errors import LeadError
from .importers import compute_dedup_key
from .importers import detect_liepin_page_problem
from .importers import parse_liepin_detail_html
from .models import LeadCrawlBatch
from .models import LeadPost

DEFAULT_DAILY_LIMIT = 50
DEFAULT_INTERVAL_MS = 1500
DEFAULT_TIMEOUT = 15.0
DEFAULT_PAGE_SIZE = 40
DEFAULT_MAX_PAGES = 1
MAX_SEARCH_BYTES = 5 * 1024 * 1024
MAX_DETAIL_BYTES = 3 * 1024 * 1024
TRUE_VALUES = ("1", "true", "yes", "on")
LIEPIN_SEARCH_API_URL = (
    "https://api-c.liepin.com/api/com.liepin.searchfront4c.pc-search-job"
)
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
CITY_CODES: dict[str, str] = {
    "北京": "010",
    "上海": "020",
    "天津": "030",
    "广州": "050020",
    "深圳": "050090",
    "南京": "060020",
    "杭州": "070020",
    "合肥": "080020",
    "福州": "090020",
    "成都": "280020",
}
_THROTTLE_LOCK = threading.Lock()
_THROTTLE_STATE = {"last": 0.0}
_DATE_DIGITS_LEN = 8


class CrawlError(LeadError):
    """抓取适配器可读错误（默认关闭 400 / 超每日上限或风控 429）。"""


@dataclass
class CrawlResult:
    fetched: int
    imported: int
    duplicates: int
    skipped: int
    limit_reached: bool


def _enabled() -> bool:
    return os.environ.get("HRP_LIEPIN_ENABLED", "").strip().lower() in TRUE_VALUES


def _daily_limit() -> int:
    raw = os.environ.get("HRP_LIEPIN_DAILY_LIMIT", str(DEFAULT_DAILY_LIMIT)).strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_DAILY_LIMIT
    return max(0, value)


def _interval_ms() -> int:
    raw = os.environ.get("HRP_LIEPIN_INTERVAL_MS", str(DEFAULT_INTERVAL_MS)).strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_INTERVAL_MS
    return max(0, value)


def _timeout_seconds() -> float:
    raw = os.environ.get("HRP_LIEPIN_TIMEOUT", str(DEFAULT_TIMEOUT)).strip()
    try:
        return max(1.0, float(raw))
    except ValueError:
        return DEFAULT_TIMEOUT


def _today_used() -> int:
    total = LeadCrawlBatch.objects.filter(
        created_at__date=timezone.localdate()
    ).aggregate(total=Sum("fetched"))["total"]
    return int(total or 0)


def _wait_for_interval() -> None:
    interval = _interval_ms() / 1000.0
    if interval <= 0:
        return
    with _THROTTLE_LOCK:
        now = time.monotonic()
        last = _THROTTLE_STATE["last"]
        if last > 0:
            wait = interval - (now - last)
            if wait > 0:
                time.sleep(wait)
        _THROTTLE_STATE["last"] = time.monotonic()


def _require_enabled() -> str:
    if not _enabled():
        msg = (
            "猎聘抓取适配器默认关闭：请设置 HRP_LIEPIN_ENABLED=1 后重试，或改用导入功能"
        )
        raise CrawlError(msg)
    return os.environ.get("HRP_LIEPIN_COOKIE", "").strip()


def _resolve_city(city: str) -> str:
    text = (city or "").strip()
    if not text:
        msg = "请提供城市（--city，如 上海 或猎聘城市码 020）"
        raise CrawlError(msg)
    if text.isdigit():
        return text
    name = text[:-1] if text.endswith("市") else text
    code = CITY_CODES.get(name)
    if not code:
        supported = "、".join(CITY_CODES)
        msg = f"未收录的城市：{text}；支持 {supported}，或直接传猎聘城市码"
        raise CrawlError(msg)
    return code


def _build_search_payload(
    keyword: str, city_code: str, *, page_index: int, page_size: int
) -> dict[str, Any]:
    return {
        "data": {
            "mainSearchPcConditionForm": {
                "city": city_code,
                "dq": city_code,
                "pubTime": "",
                "currentPage": page_index,
                "pageSize": page_size,
                "key": keyword,
                "suggestTag": "",
                "workYearCode": "0",
                "compId": "",
                "compName": "",
                "compTag": "",
                "industry": "",
                "salary": "",
                "jobKind": "1",
                "compScale": "",
                "compKind": "",
                "compStage": "",
                "eduLevel": "",
            },
            "passThroughForm": {
                "scene": "init",
                "skeyword": keyword,
                "sfrom": "search_job_pc",
            },
        }
    }


def _search_headers(cookie: str) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Origin": "https://www.liepin.com",
        "Referer": "https://www.liepin.com/",
        "X-Client-Type": "web",
        "X-Fscp-Version": "1.1",
        "X-Requested-With": "XMLHttpRequest",
        "X-Fscp-Std-Info": '{"client_id": "40108"}',
        "X-Fscp-Trace-Id": str(uuid.uuid4()),
        "User-Agent": USER_AGENT,
    }
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _http_search_fetcher(payload: dict[str, Any]) -> dict[str, Any]:
    search_url = os.environ.get("HRP_LIEPIN_SEARCH_URL", "").strip()
    search_url = search_url or LIEPIN_SEARCH_API_URL
    scheme = urllib.parse.urlsplit(search_url).scheme
    if scheme not in ("http", "https"):
        msg = "猎聘搜索接口地址必须是 http 或 https"
        raise CrawlError(msg)
    cookie = os.environ.get("HRP_LIEPIN_COOKIE", "").strip()
    request = urllib.request.Request(  # noqa: S310 - scheme checked above
        search_url,
        data=json.dumps(payload).encode("utf-8"),
        headers=_search_headers(cookie),
        method="POST",
    )
    _wait_for_interval()
    try:
        with urllib.request.urlopen(  # noqa: S310
            request, timeout=_timeout_seconds()
        ) as response:
            raw = response.read(MAX_SEARCH_BYTES)
    except urllib.error.HTTPError as exc:
        msg = f"猎聘搜索接口请求失败（HTTP {exc.code}）"
        raise CrawlError(msg) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        msg = "猎聘搜索接口连接失败或超时"
        raise CrawlError(msg) from exc
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        msg = "猎聘搜索接口返回非 JSON（可能触发风控），已停止抓取"
        raise CrawlError(msg) from exc
    if not isinstance(data, dict):
        msg = "猎聘搜索接口返回异常"
        raise CrawlError(msg)
    return data


def _detail_host_allowed(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url or "")
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https"):
        return False
    return host == "liepin.com" or host.endswith(".liepin.com")


def _http_detail_fetcher(url: str) -> str:
    if not _detail_host_allowed(url):
        msg = "猎聘详情链接必须为 liepin.com 域名"
        raise CrawlError(msg)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    cookie = os.environ.get("HRP_LIEPIN_COOKIE", "").strip()
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(url, headers=headers, method="GET")  # noqa: S310
    _wait_for_interval()
    try:
        with urllib.request.urlopen(  # noqa: S310
            request, timeout=_timeout_seconds()
        ) as response:
            final_url = response.geturl() or url
            html = response.read(MAX_DETAIL_BYTES).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        msg = f"猎聘详情页请求失败（HTTP {exc.code}）"
        raise CrawlError(msg) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        msg = "猎聘详情页连接失败或超时"
        raise CrawlError(msg) from exc
    if detect_liepin_page_problem(final_url, html) == "challenge":
        msg = "猎聘详情页返回验证/风控挑战页，已停止抓取；请降低频率、稍后再试"
        raise CrawlError(msg, status=429)
    return html


def _is_headhunter_card(card: dict[str, Any]) -> bool:
    job = card.get("job")
    return isinstance(job, dict) and str(job.get("jobKind") or "") == "1"


def _extract_cards(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            msg = "猎聘搜索接口返回非 JSON"
            raise CrawlError(msg) from exc
    if not isinstance(data, dict) or str(data.get("flag") or "") != "1":
        msg = "猎聘搜索接口返回异常（flag 非 1，可能触发风控）"
        raise CrawlError(msg)
    outer = data.get("data")
    inner = outer.get("data") if isinstance(outer, dict) else None
    cards = inner.get("jobCardList") if isinstance(inner, dict) else None
    if not isinstance(cards, list):
        msg = "猎聘搜索接口返回异常（缺少 jobCardList）"
        raise CrawlError(msg)
    return [card for card in cards if isinstance(card, dict)]


def _format_date(raw: str) -> str:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if len(digits) >= _DATE_DIGITS_LEN:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return (raw or "")[:50]


def _card_to_item(card: dict[str, Any]) -> dict[str, Any] | None:
    raw_job = card.get("job")
    raw_comp = card.get("comp")
    raw_recruiter = card.get("recruiter")
    job: dict[str, Any] = raw_job if isinstance(raw_job, dict) else {}
    comp: dict[str, Any] = raw_comp if isinstance(raw_comp, dict) else {}
    recruiter: dict[str, Any] = raw_recruiter if isinstance(raw_recruiter, dict) else {}
    title = str(job.get("title") or "").strip()
    link = str(job.get("link") or "").strip()
    if not title or not link:
        return None
    return {
        "title": title[:200],
        "publisher": str(recruiter.get("recruiterName") or "").strip()[:100],
        "city": str(job.get("dq") or "").strip()[:50],
        "salary": str(job.get("salary") or "").strip()[:100],
        "experience": str(job.get("requireWorkYears") or "").strip()[:50],
        "education": str(job.get("requireEduLevel") or "").strip()[:50],
        "source_url": link[:500],
        "external_id": str(job.get("jobId") or "").strip()[:100],
        "published_at": _format_date(str(job.get("refreshTime") or "")),
        "description": "",
        "masked_company": str(comp.get("compName") or "").strip()[:200],
        "recruiter_title": str(recruiter.get("recruiterTitle") or "").strip()[:100],
    }


def _collect_cards(  # noqa: PLR0913, PLR0917
    keyword: str,
    city_code: str,
    search_fetcher: Any,
    max_pages: int,
    page_size: int,
    remaining: int,
) -> tuple[list[dict[str, Any]], bool]:
    collected: list[dict[str, Any]] = []
    limit_reached = False
    seen: set[str] = set()
    for page_index in range(max_pages):
        payload = _build_search_payload(
            keyword, city_code, page_index=page_index, page_size=page_size
        )
        cards = _extract_cards(search_fetcher(payload))
        if not cards:
            break
        for card in cards:
            if not _is_headhunter_card(card):
                continue
            item = _card_to_item(card)
            if item is None:
                continue
            key = item["external_id"] or item["source_url"]
            if key in seen:
                continue
            seen.add(key)
            if len(collected) >= remaining:
                limit_reached = True
                break
            collected.append(card)
        if limit_reached or len(collected) >= remaining:
            break
    return collected, limit_reached


def _parse_detail_page(url: str, html: str) -> dict[str, Any] | None:
    problem = detect_liepin_page_problem(url, html)
    if problem == "challenge":
        msg = "猎聘详情页返回验证/风控挑战页，已停止抓取；请降低频率、稍后再试"
        raise CrawlError(msg, status=429)
    if problem in ("not_found", "paused"):
        return None
    item = parse_liepin_detail_html(html, source_url=url)
    if item is None or not (item.get("description") or "").strip():
        if any(
            hint in html
            for hint in ("该职位已暂停招聘", "此页面似乎不存在", "我们找遍了所有地方")
        ):
            return None
        msg = "猎聘详情页解析失败（未找到 JD 正文），可能页面结构变化，请检查解析锚点"
        raise CrawlError(msg)
    return item


def _merge_item(
    card_item: dict[str, Any], detail_item: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(card_item)
    merged.update(
        {
            "title": (detail_item.get("title") or card_item.get("title") or "").strip()[
                :200
            ],
            "publisher": (
                card_item.get("publisher") or detail_item.get("publisher") or ""
            )[:100],
            "city": (card_item.get("city") or detail_item.get("city") or "")[:50],
            "salary": (card_item.get("salary") or detail_item.get("salary") or "")[
                :100
            ],
            "experience": (
                card_item.get("experience") or detail_item.get("experience") or ""
            )[:50],
            "education": (
                card_item.get("education") or detail_item.get("education") or ""
            )[:50],
            "description": detail_item.get("description") or "",
            "source_url": (
                card_item.get("source_url") or detail_item.get("source_url") or ""
            )[:500],
            "external_id": (
                card_item.get("external_id") or detail_item.get("external_id") or ""
            )[:100],
            "published_at": (
                detail_item.get("published_at") or card_item.get("published_at") or ""
            )[:50],
            "masked_company": (
                detail_item.get("masked_company")
                or card_item.get("masked_company")
                or ""
            )[:200],
            "recruiter_title": (
                card_item.get("recruiter_title")
                or detail_item.get("recruiter_title")
                or ""
            )[:100],
        }
    )
    return merged


def _existing_dedup_keys(*, team: Any, owner: Any, keys: list[str]) -> set[str]:
    if not keys:
        return set()
    queryset = LeadPost.objects.filter(dedup_key__in=keys)
    if team is not None:
        queryset = queryset.filter(team=team)
    else:
        queryset = queryset.filter(team__isnull=True, owner=owner)
    return set(queryset.values_list("dedup_key", flat=True))


def _create_lead_post(item: dict[str, Any], *, key: str, team: Any, owner: Any) -> None:
    LeadPost.objects.create(
        team=team,
        owner=owner,
        created_by=owner,
        source_kind=LeadPost.SourceKind.LIEPIN_CRAWLER,
        source_url=item.get("source_url", ""),
        external_id=item.get("external_id", ""),
        title=item.get("title", ""),
        publisher=item.get("publisher", ""),
        city=item.get("city", ""),
        salary=item.get("salary", ""),
        experience=item.get("experience", ""),
        education=item.get("education", ""),
        description=item.get("description", ""),
        published_at=item.get("published_at", ""),
        raw_text="",
        raw_payload=item,
        dedup_key=key,
        status=LeadPost.Status.NEW,
        priority=LeadPost.Priority.MEDIUM,
    )


def _persist_items(  # noqa: PLR0913
    items: list[dict[str, Any]],
    user: Any,
    *,
    fetched: int,
    duplicates: int,
    skipped: int,
    limit_reached: bool,
    keyword: str,
    city_code: str,
) -> tuple[int, int]:
    owner = user if getattr(user, "is_authenticated", False) else None
    resolved_team = getattr(user, "team", None)
    imported = 0
    with transaction.atomic():
        keys = [compute_dedup_key(item) for item in items]
        existing = _existing_dedup_keys(team=resolved_team, owner=owner, keys=keys)
        seen: set[str] = set()
        for item, key in zip(items, keys, strict=True):
            if key in existing or key in seen:
                duplicates += 1
                continue
            seen.add(key)
            _create_lead_post(item, key=key, team=resolved_team, owner=owner)
            imported += 1
        LeadCrawlBatch.objects.create(
            created_by=owner,
            fetched=fetched,
            imported=imported,
            duplicates=duplicates,
            skipped=skipped,
            limit_reached=limit_reached,
        )
        log_event(
            actor=owner,
            action="lead_crawl",
            after={
                "fetched": fetched,
                "imported": imported,
                "duplicates": duplicates,
                "skipped": skipped,
                "limit_reached": limit_reached,
                "keyword": keyword,
                "city_code": city_code,
            },
        )
    return imported, duplicates


def crawl_liepin(  # noqa: PLR0913
    *,
    user: Any,
    keyword: str,
    city: str,
    search_fetcher: Any = None,
    detail_fetcher: Any = None,
    max_pages: int = DEFAULT_MAX_PAGES,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> CrawlResult:
    """按关键词+城市低频抓取猎聘「猎头发布」职位（默认关闭；可注入 fetcher）。"""
    _require_enabled()
    keyword_text = (keyword or "").strip()
    if not keyword_text:
        msg = "请提供搜索关键词（--keyword）"
        raise CrawlError(msg)
    city_code = _resolve_city(city)
    limit = _daily_limit()
    remaining = limit - _today_used()
    if remaining <= 0:
        msg = f"今日猎聘抓取已达每日上限（{limit} 条），请明天再试或改用导入"
        raise CrawlError(msg, status=429)
    search = search_fetcher or _http_search_fetcher
    detail = detail_fetcher or _http_detail_fetcher
    cards, limit_reached = _collect_cards(
        keyword_text,
        city_code,
        search,
        max(1, int(max_pages)),
        max(1, int(page_size)),
        remaining,
    )
    owner = user if getattr(user, "is_authenticated", False) else None
    team = getattr(user, "team", None)
    card_items: list[tuple[dict[str, Any], str]] = []
    duplicates = 0
    skipped = 0
    seen: set[str] = set()
    for card in cards:
        card_item = _card_to_item(card)
        if card_item is None:
            skipped += 1
            continue
        key = compute_dedup_key(card_item)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        card_items.append((card_item, key))
    existing = _existing_dedup_keys(
        team=team, owner=owner, keys=[key for _, key in card_items]
    )
    items: list[dict[str, Any]] = []
    for card_item, key in card_items:
        if key in existing:
            duplicates += 1
            continue
        url = card_item["source_url"]
        if not _detail_host_allowed(url):
            msg = "猎聘搜索返回了非猎聘域名的详情链接，已停止抓取"
            raise CrawlError(msg)
        detail_item = _parse_detail_page(url, str(detail(url)))
        if detail_item is None:
            skipped += 1
            continue
        items.append(_merge_item(card_item, detail_item))
    imported, duplicates = _persist_items(
        items,
        user,
        fetched=len(cards),
        duplicates=duplicates,
        skipped=skipped,
        limit_reached=limit_reached,
        keyword=keyword_text,
        city_code=city_code,
    )
    return CrawlResult(
        fetched=len(cards),
        imported=imported,
        duplicates=duplicates,
        skipped=skipped,
        limit_reached=limit_reached,
    )
