# ruff: noqa: RUF001, RUF002
"""可插拔搜索适配器：默认 FakeSearchProvider（夹具）+ 通用 HTTP JSON 网关。"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "search_results.json"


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

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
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
                raw = response.read()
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


def get_search_provider() -> FakeSearchProvider | HttpSearchProvider:
    """有 ``HRP_LEAD_SEARCH_BASE_URL`` 走通用 HTTP JSON 网关，否则用本地夹具。"""
    base_url = os.environ.get("HRP_LEAD_SEARCH_BASE_URL", "").strip()
    if not base_url:
        return FakeSearchProvider()
    raw_timeout = os.environ.get("HRP_LEAD_SEARCH_TIMEOUT", "10").strip()
    try:
        timeout = float(raw_timeout)
    except ValueError:
        timeout = 10.0
    return HttpSearchProvider(
        base_url,
        api_key=os.environ.get("HRP_LEAD_SEARCH_API_KEY", ""),
        timeout=timeout,
    )
