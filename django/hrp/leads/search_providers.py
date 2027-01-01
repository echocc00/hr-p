# ruff: noqa: RUF001, RUF002
"""可插拔搜索适配器：默认 FakeSearchProvider（夹具）+ 通用 HTTP JSON 网关。"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from pathlib import Path
from typing import Any

from hrp.integrations.http import ResponseTooLargeError
from hrp.integrations.http import read_limited
from hrp.integrations.runtime import fake_providers_allowed

logger = logging.getLogger(__name__)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "search_results.json"
BOCHA_DEFAULT_BASE_URL = "https://api.bocha.cn/v1/web-search"
MAX_ERROR_VALUE_CHARS = 80
CONTROL_CHARS_RE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)


def _short_value(value: Any) -> str:
    """截断第三方返回并写进错误消息的取值，清洗 Control 字符避免放大错误文本。"""
    raw = str(value)
    text = CONTROL_CHARS_RE.sub(" ", raw[:MAX_ERROR_VALUE_CHARS])
    if len(raw) <= MAX_ERROR_VALUE_CHARS:
        return text
    return f"{text}…"


class SearchError(Exception):
    """搜索适配器失败（可读中文消息，对应 HTTP 502）。"""

    def __init__(self, message: str, *, status: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _item(result: dict[str, Any]) -> dict[str, str]:
    return {
        "title": str(result.get("title") or "").strip(),
        "url": str(result.get("url") or "").strip(),
        "snippet": str(result.get("snippet") or "").strip(),
        "content": str(result.get("content") or "").strip(),
        "company": str(result.get("company") or "").strip(),
    }


def _valid_url(url: str) -> bool:
    scheme = urllib.parse.urlsplit(url).scheme
    return scheme in ("http", "https")


class FakeSearchProvider:
    """本地夹具搜索：按查询词与夹具 keywords 的重合度排序返回。"""

    name = "fake"

    def __init__(self, fixture_path: Path | None = None) -> None:
        self.fixture_path = fixture_path or FIXTURE_PATH
        self._results: list[dict[str, Any]] | None = None

    def _load(self) -> list[dict[str, Any]]:
        if self._results is None:
            data = json.loads(self.fixture_path.read_text(encoding="utf-8"))
            rows = data.get("results") if isinstance(data, dict) else data
            self._results = [r for r in (rows or []) if isinstance(r, dict)]
        return self._results

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        text = (query or "").lower()
        scored: list[tuple[int, int, dict[str, str]]] = []
        for index, row in enumerate(self._load()):
            keywords = [str(kw).lower() for kw in (row.get("keywords") or [])]
            score = sum(1 for kw in keywords if kw and kw in text)
            if score > 0:
                scored.append((score, index, _item(row)))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [item for _score, _index, item in scored[: max(0, limit)]]


class HttpSearchProvider:
    """通用 HTTP JSON 搜索网关：POST base_url，body {"query","limit"}。"""

    name = "http_json"

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str = "",
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:  # noqa: C901
        scheme = urllib.parse.urlsplit(self.base_url).scheme
        if scheme not in ("http", "https"):
            msg = "搜索网关地址必须是 http 或 https"
            raise SearchError(msg)
        body = {"query": query, "limit": limit}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            self.base_url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310 - scheme checked above
                request, timeout=self.timeout
            ) as response:
                raw = read_limited(response)
        except ResponseTooLargeError as exc:
            msg = "搜索网关返回内容过大，已停止读取"
            raise SearchError(msg) from exc
        except urllib.error.HTTPError as exc:
            msg = f"搜索网关返回错误（HTTP {exc.code}），请稍后重试"
            raise SearchError(msg) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = "搜索网关连接失败或超时，请稍后重试"
            raise SearchError(msg) from exc

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            msg = "搜索网关返回结构不符合预期"
            raise SearchError(msg) from exc
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            msg = "搜索网关返回结构不符合预期（需 results 列表）"
            raise SearchError(msg)

        items: list[dict[str, str]] = []
        for entry in data["results"]:
            if not isinstance(entry, dict):
                continue
            item = _item(entry)
            if not item["title"] or not _valid_url(item["url"]):
                continue
            items.append(item)
        return items[: max(0, limit)]


def _bocha_request_body(query: str, limit: int) -> dict[str, Any]:
    return {
        "query": query,
        "freshness": "noLimit",
        "summary": True,
        "count": min(max(limit, 1), 50),
    }


def _bocha_error_message(exc: urllib.error.HTTPError) -> str:
    if exc.code in (401, 403):
        return "搜索网关鉴权失败，请检查 API Key 配置"
    if exc.code == HTTPStatus.TOO_MANY_REQUESTS:
        return "搜索网关请求过于频繁，请稍后重试"
    return f"搜索网关返回错误（HTTP {exc.code}），请稍后重试"


def _bocha_web_results(data: Any) -> list[Any]:
    if not isinstance(data, dict) or "code" not in data:
        msg = "搜索网关返回结构不符合预期"
        raise SearchError(msg)
    code = data.get("code")
    if code not in (200, "200"):
        msg = f"搜索网关返回错误（业务码 {_short_value(code)}），请稍后重试"
        raise SearchError(msg)
    payload = data.get("data")
    if not isinstance(payload, dict):
        msg = "搜索网关返回结构不符合预期（缺少 webPages.value 列表）"
        raise SearchError(msg)
    web_pages = payload.get("webPages")
    if not isinstance(web_pages, dict) or not isinstance(web_pages.get("value"), list):
        msg = "搜索网关返回结构不符合预期（缺少 webPages.value 列表）"
        raise SearchError(msg)
    return web_pages["value"]


class BochaSearchProvider:
    """博查 Web Search：POST /v1/web-search，映射为内部搜索契约。"""

    name = "bocha"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = BOCHA_DEFAULT_BASE_URL,
        timeout: float = 10.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.base_url = base_url.strip().rstrip("/")
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        scheme = urllib.parse.urlsplit(self.base_url).scheme
        if scheme not in ("http", "https"):
            msg = "搜索网关地址必须是 http 或 https"
            raise SearchError(msg)
        if not self.api_key:
            msg = "搜索网关未配置 API Key，请检查配置"
            raise SearchError(msg)
        body = _bocha_request_body(query, limit)
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            self.base_url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310 - scheme checked above
                request, timeout=self.timeout
            ) as response:
                raw = read_limited(response)
        except ResponseTooLargeError as exc:
            msg = "搜索网关返回内容过大，已停止读取"
            raise SearchError(msg) from exc
        except urllib.error.HTTPError as exc:
            raise SearchError(_bocha_error_message(exc)) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = "搜索网关连接失败或超时，请稍后重试"
            raise SearchError(msg) from exc

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            msg = "搜索网关返回结构不符合预期"
            raise SearchError(msg) from exc

        items: list[dict[str, str]] = []
        for entry in _bocha_web_results(data):
            if not isinstance(entry, dict):
                continue
            item = _item(
                {
                    "title": entry.get("name"),
                    "url": entry.get("url"),
                    "snippet": entry.get("snippet"),
                    "content": entry.get("summary"),
                    "company": "",
                }
            )
            if not item["title"] or not _valid_url(item["url"]):
                continue
            items.append(item)
        return items[: max(0, limit)]


def _search_timeout_from_env() -> float:
    raw_timeout = os.environ.get("HRP_LEAD_SEARCH_TIMEOUT", "10").strip()
    try:
        return float(raw_timeout)
    except ValueError:
        return 10.0


def get_search_provider() -> (
    FakeSearchProvider | HttpSearchProvider | BochaSearchProvider
):
    """``HRP_LEAD_SEARCH_PROVIDER=bocha`` 走博查，否则保持原网关/夹具行为。"""
    provider_name = os.environ.get("HRP_LEAD_SEARCH_PROVIDER", "").strip().lower()
    if provider_name == "bocha":
        base_url = os.environ.get("HRP_LEAD_SEARCH_BASE_URL", "").strip()
        return BochaSearchProvider(
            os.environ.get("HRP_LEAD_SEARCH_API_KEY", ""),
            base_url=base_url or BOCHA_DEFAULT_BASE_URL,
            timeout=_search_timeout_from_env(),
        )
    base_url = os.environ.get("HRP_LEAD_SEARCH_BASE_URL", "").strip()
    if not base_url:
        if not fake_providers_allowed():
            msg = (
                "未配置真实公开搜索服务（可设 HRP_LEAD_SEARCH_PROVIDER=bocha + "
                "HRP_LEAD_SEARCH_API_KEY 或 HRP_LEAD_SEARCH_BASE_URL）；"
                "如仅本地演示请显式设置 HRP_ALLOW_FAKE=1"
            )
            raise SearchError(msg)
        return FakeSearchProvider()
    return HttpSearchProvider(
        base_url,
        api_key=os.environ.get("HRP_LEAD_SEARCH_API_KEY", ""),
        timeout=_search_timeout_from_env(),
    )


def search_provider_status() -> tuple[bool, str]:  # noqa: PLR0911
    """返回当前公开搜索 provider 状态（不暴露任何密钥），供 UI 提示。"""
    try:
        provider = get_search_provider()
    except SearchError as exc:
        return False, exc.message
    except Exception as exc:
        logger.warning("读取搜索服务配置异常：%s", type(exc).__name__)
        logger.debug("搜索服务配置异常详情", exc_info=True)
        return False, "搜索服务配置异常，请检查环境变量配置"
    name = str(getattr(provider, "name", "") or "unknown")[:40]
    if name == "bocha":
        if not str(getattr(provider, "api_key", "") or "").strip():
            return False, "已选择博查（bocha），但未配置 HRP_LEAD_SEARCH_API_KEY"
        return True, "博查（bocha）"
    if name == "http_json":
        return True, "通用 HTTP 网关（http_json）"
    if name == "fake":
        return False, "本地夹具（fake，未配置真实搜索）"
    return True, name
