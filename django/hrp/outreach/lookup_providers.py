# ruff: noqa: RUF001, RUF002
"""自动查找 · 第三方数据适配器（Fake / HTTP JSON 网关 / People Data Labs）。"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hrp.integrations.http import ResponseTooLargeError
from hrp.integrations.http import read_limited
from hrp.integrations.runtime import fake_providers_allowed

from .constants import LOOKUP_EVIDENCE_MAX
from .constants import LOOKUP_KINDS
from .constants import LOOKUP_LABEL_MAX
from .constants import LOOKUP_PROVIDER_MAX
from .constants import LOOKUP_VALUE_MAX
from .constants import URL_MAX
from .errors import LookupSourceError

logger = logging.getLogger(__name__)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "lookup_demo.json"
PDL_DEFAULT_BASE_URL = "https://api.peopledatalabs.com"
PDL_SOURCE_URL = "https://www.peopledatalabs.com"
HTTP_NOT_FOUND = 404
HTTP_AUTH_ERRORS = (401, 403)
DEMO_LABEL_PREFIX = "【演示数据】"
UNCONFIGURED_MESSAGE = (
    "未配置第三方数据服务（可设置 HRP_PDL_API_KEY 或 HRP_CONTACT_PROVIDER_BASE_URL；"
    "本地演示可显式设 HRP_CONTACT_PROVIDER=fake）"
)
MAX_PROVIDER_CANDIDATES = 100
MAX_PROVIDER_VALUE_CHARS = LOOKUP_VALUE_MAX + 1
MAX_ERROR_VALUE_CHARS = 80
CONTROL_CHARS_RE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)


def _short_value(value: Any) -> str:
    """截断第三方返回并回显到错误消息的取值（kind 等），清洗控制字符并限制长度。"""
    raw = str(value)
    text = CONTROL_CHARS_RE.sub(" ", raw[:MAX_ERROR_VALUE_CHARS])
    if len(raw) <= MAX_ERROR_VALUE_CHARS:
        return text
    return f"{text}…"


@dataclass(frozen=True)
class LookupCandidateData:
    kind: str
    value: str
    label: str = ""
    source_url: str = ""
    evidence: str = ""
    provider: str = ""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _http_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def _dedupe(items: list[LookupCandidateData]) -> list[LookupCandidateData]:
    """去重并限制单次返回候选数，避免外部响应列出数千条候选拖垮同步写库。"""
    seen: set[tuple[str, str]] = set()
    result: list[LookupCandidateData] = []
    for item in items:
        if len(result) >= MAX_PROVIDER_CANDIDATES:
            break
        key = (item.kind, item.value)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _add_bounded_candidate(  # noqa: PLR0913
    collected: list[LookupCandidateData],
    seen: set[tuple[str, str]],
    *,
    kind: str,
    value: str,
    label: str = "",
    source_url: str = "",
    evidence: str = "",
    provider: str = "",
) -> bool:
    """去重并限制候选字段长度；返回是否仍可继续收集（达到上限返回 False）。"""
    value = value[:MAX_PROVIDER_VALUE_CHARS]
    if not value:
        return True
    key = (kind, value)
    if key in seen:
        return True
    seen.add(key)
    collected.append(
        LookupCandidateData(
            kind=kind,
            value=value,
            label=label[:LOOKUP_LABEL_MAX],
            source_url=source_url[:URL_MAX],
            evidence=evidence[:LOOKUP_EVIDENCE_MAX],
            provider=provider[:LOOKUP_PROVIDER_MAX],
        )
    )
    return len(collected) < MAX_PROVIDER_CANDIDATES


class FakeContactProvider:
    """显式演示用第三方数据夹具；仅当 HRP_CONTACT_PROVIDER=fake 时启用。"""

    name = "fake_demo"

    def __init__(self, fixture_path: Path | None = None) -> None:
        self.fixture_path = fixture_path or FIXTURE_PATH
        self._entries: list[dict[str, Any]] | None = None

    def _load(self) -> list[dict[str, Any]]:
        if self._entries is None:
            try:
                raw = json.loads(self.fixture_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                msg = "演示数据夹具无法读取，请检查 fixtures/lookup_demo.json"
                raise LookupSourceError(msg) from exc
            rows = raw.get("entries") if isinstance(raw, dict) else None
            self._entries = [row for row in (rows or []) if isinstance(row, dict)]
        return self._entries

    def enrich(self, target: Any) -> list[LookupCandidateData]:
        haystack = " ".join(
            part for part in (target.name, target.company, target.position) if part
        ).lower()
        collected: list[LookupCandidateData] = []
        for entry in self._load():
            keywords = [str(kw).lower() for kw in (entry.get("keywords") or [])]
            if not any(kw and kw in haystack for kw in keywords):
                continue
            for row in entry.get("candidates") or []:
                if not isinstance(row, dict):
                    continue
                kind = _text(row.get("kind")).lower()
                value = _text(row.get("value"))
                if kind not in LOOKUP_KINDS or not value:
                    continue
                label = _text(row.get("label"))
                if not label.startswith(DEMO_LABEL_PREFIX):
                    label = f"{DEMO_LABEL_PREFIX}{label}".strip()
                collected.append(
                    LookupCandidateData(
                        kind=kind,
                        value=value,
                        label=label[:LOOKUP_LABEL_MAX],
                        source_url=_text(row.get("source_url"))[:URL_MAX],
                        evidence=_text(row.get("evidence"))[:LOOKUP_EVIDENCE_MAX]
                        or "合成演示数据，仅用于本地演示",
                        provider=self.name,
                    )
                )
        return _dedupe(collected)


class HttpJsonContactProvider:
    """通用第三方 JSON 网关：POST base_url，body 为目标字段，响应 {"results":[...]}。"""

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

    def enrich(  # noqa: C901, PLR0912, PLR0915
        self, target: Any
    ) -> list[LookupCandidateData]:
        scheme = urllib.parse.urlsplit(self.base_url).scheme
        if scheme not in ("http", "https"):
            msg = "第三方数据服务地址必须是 http 或 https"
            raise LookupSourceError(msg)
        body = {
            "name": _text(target.name),
            "company": _text(target.company),
            "position": _text(target.position),
            "email": _text(target.email),
            "linkedin_url": _text(target.linkedin_url),
            "github_url": _text(target.github_url),
        }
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
            msg = "第三方数据服务返回内容过大，已停止读取"
            raise LookupSourceError(msg) from exc
        except urllib.error.HTTPError as exc:
            if exc.code in HTTP_AUTH_ERRORS:
                msg = f"第三方数据服务鉴权失败（HTTP {exc.code}），请检查 API Key 配置"
            else:
                msg = f"第三方数据服务返回错误（HTTP {exc.code}），请稍后重试"
            raise LookupSourceError(msg) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = "第三方数据服务连接失败或超时，请稍后重试"
            raise LookupSourceError(msg) from exc

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            msg = "第三方数据服务返回结构不符合预期"
            raise LookupSourceError(msg) from exc
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            msg = "第三方数据服务返回结构不符合预期（需 results 列表）"
            raise LookupSourceError(msg)

        collected: list[LookupCandidateData] = []
        seen: set[tuple[str, str]] = set()
        for entry in data["results"]:
            if len(collected) >= MAX_PROVIDER_CANDIDATES:
                break
            if not isinstance(entry, dict):
                continue
            kind = _text(entry.get("kind")).lower()
            if kind not in LOOKUP_KINDS:
                msg = (
                    "第三方数据服务返回了不支持的候选类型："
                    f"{_short_value(kind or '空')}"
                )
                raise LookupSourceError(msg)
            value = _text(entry.get("value"))
            if not value:
                msg = "第三方数据服务返回的候选缺少值"
                raise LookupSourceError(msg)
            source_url = _text(entry.get("source_url"))
            if source_url and not _http_url(source_url):
                msg = "第三方数据服务返回的来源链接不是 http/https 地址"
                raise LookupSourceError(msg)
            if not _add_bounded_candidate(
                collected,
                seen,
                kind=kind,
                value=value,
                label=_text(entry.get("label")),
                source_url=source_url,
                evidence=_text(entry.get("evidence")),
                provider=self.name,
            ):
                break
        return collected


class PeopleDataLabsProvider:
    """People Data Labs Person Enrichment 适配器（stdlib urllib）。"""

    name = "people_data_labs"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = PDL_DEFAULT_BASE_URL,
        timeout: float = 10.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.strip().rstrip("/")
        self.timeout = timeout

    def _payload(self, target: Any) -> dict[str, str]:
        payload: dict[str, str] = {}
        name = _text(target.name)
        if name:
            payload["name"] = name
        company = _text(target.company)
        if company:
            payload["company"] = company
        profile = _text(target.linkedin_url) or _text(target.github_url)
        if profile:
            payload["profile"] = profile
        email = _text(target.email)
        if email:
            payload["email"] = email
        return payload

    def _request(self, target: Any) -> Any:
        scheme = urllib.parse.urlsplit(self.base_url).scheme
        if scheme not in ("http", "https"):
            msg = "People Data Labs 服务地址必须是 http 或 https"
            raise LookupSourceError(msg)
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            f"{self.base_url}/v5/person/enrich",
            data=json.dumps(self._payload(target), ensure_ascii=False).encode("utf-8"),
            headers={
                "X-Api-Key": self.api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310 - scheme checked above
                request, timeout=self.timeout
            ) as response:
                raw = read_limited(response)
        except ResponseTooLargeError as exc:
            msg = "People Data Labs 返回内容过大，已停止读取"
            raise LookupSourceError(msg) from exc
        except urllib.error.HTTPError as exc:
            if exc.code == HTTP_NOT_FOUND:
                return None
            if exc.code in HTTP_AUTH_ERRORS:
                msg = (
                    f"People Data Labs 鉴权失败（HTTP {exc.code}），"
                    "请检查 HRP_PDL_API_KEY 配置"
                )
            else:
                msg = f"People Data Labs 返回错误（HTTP {exc.code}），请稍后重试"
            raise LookupSourceError(msg) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = "People Data Labs 连接失败或超时，请稍后重试"
            raise LookupSourceError(msg) from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            msg = "People Data Labs 返回结构不符合预期"
            raise LookupSourceError(msg) from exc

    @staticmethod
    def _profile_kind(url: str, network: str) -> str:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        if host == "linkedin.com" or host.endswith(".linkedin.com"):
            return "linkedin"
        if host == "github.com" or host.endswith(".github.com"):
            return "github"
        lowered = network.lower()
        if lowered == "linkedin":
            return "linkedin"
        if lowered == "github":
            return "github"
        return "social"

    def _profile_label(self, kind: str, network: str) -> str:
        if kind == "linkedin":
            return "领英"
        if kind == "github":
            return "GitHub"
        return network or "社交主页"

    def enrich(self, target: Any) -> list[LookupCandidateData]:  # noqa: C901, PLR0912
        payload = self._request(target)
        if payload is None:
            return []
        if not isinstance(payload, dict):
            msg = "People Data Labs 返回结构不符合预期"
            raise LookupSourceError(msg)
        data = payload.get("data")
        if data is None:
            return []
        if not isinstance(data, dict):
            msg = "People Data Labs 返回结构不符合预期（data 需为对象）"
            raise LookupSourceError(msg)

        evidence = "PDL Person Enrichment（待人工核实）"
        collected: list[LookupCandidateData] = []
        seen: set[tuple[str, str]] = set()

        def add(kind: str, raw_value: Any, label: str, source_url: str) -> bool:
            value = _text(raw_value)
            if not value:
                return True
            return _add_bounded_candidate(
                collected,
                seen,
                kind=kind,
                value=value,
                label=label,
                source_url=source_url,
                evidence=evidence,
                provider=self.name,
            )

        if len(collected) < MAX_PROVIDER_CANDIDATES:
            for entry in data.get("emails") or []:
                address = entry.get("address") if isinstance(entry, dict) else entry
                if not add("email", address, "People Data Labs", PDL_SOURCE_URL):
                    break
        if len(collected) < MAX_PROVIDER_CANDIDATES:
            for entry in data.get("phone_numbers") or []:
                if isinstance(entry, dict):
                    raw_phone = (
                        entry.get("phone")
                        or entry.get("number")
                        or entry.get("sanitized_phone")
                        or ""
                    )
                else:
                    raw_phone = entry
                if not add("phone", raw_phone, "People Data Labs", PDL_SOURCE_URL):
                    break
        if len(collected) < MAX_PROVIDER_CANDIDATES:
            for entry in data.get("profiles") or []:
                if not isinstance(entry, dict):
                    continue
                url = _text(entry.get("url"))
                if not _http_url(url) or len(url) > URL_MAX:
                    continue
                network = _text(entry.get("network"))
                kind = self._profile_kind(url, network)
                if not add(kind, url, self._profile_label(kind, network), url):
                    break
        if len(collected) < MAX_PROVIDER_CANDIDATES:
            for key, kind, label in (
                ("linkedin_url", "linkedin", "领英"),
                ("github_url", "github", "GitHub"),
            ):
                url = _text(data.get(key))
                if (
                    _http_url(url)
                    and len(url) <= URL_MAX
                    and not add(kind, url, label, url)
                ):
                    break
        return collected


def get_contact_provider() -> (
    FakeContactProvider | HttpJsonContactProvider | PeopleDataLabsProvider
):
    """按环境变量构造第三方数据适配器；未配置抛可读错误，绝不回退 fake。"""
    mode = os.environ.get("HRP_CONTACT_PROVIDER", "").strip().lower() or "auto"
    if mode == "fake":
        if not fake_providers_allowed():
            msg = (
                "生产环境已禁用演示数据服务（HRP_CONTACT_PROVIDER=fake）；"
                "如仅本地演示请显式设置 HRP_ALLOW_FAKE=1"
            )
            raise LookupSourceError(msg)
        return FakeContactProvider()
    if mode == "http_json":
        base_url = os.environ.get("HRP_CONTACT_PROVIDER_BASE_URL", "").strip()
        if not base_url:
            msg = (
                "未配置第三方数据服务（HRP_CONTACT_PROVIDER=http_json 需要同时设置 "
                "HRP_CONTACT_PROVIDER_BASE_URL）"
            )
            raise LookupSourceError(msg)
        return HttpJsonContactProvider(
            base_url,
            api_key=os.environ.get("HRP_CONTACT_PROVIDER_API_KEY", ""),
            timeout=_env_float("HRP_CONTACT_PROVIDER_TIMEOUT", 10.0),
        )
    if mode == "pdl":
        api_key = os.environ.get("HRP_PDL_API_KEY", "").strip()
        if not api_key:
            msg = (
                "未配置第三方数据服务（HRP_CONTACT_PROVIDER=pdl 需要同时设置 "
                "HRP_PDL_API_KEY）"
            )
            raise LookupSourceError(msg)
        return PeopleDataLabsProvider(
            api_key,
            base_url=os.environ.get("HRP_PDL_BASE_URL", PDL_DEFAULT_BASE_URL),
            timeout=_env_float("HRP_PDL_TIMEOUT", 10.0),
        )
    if mode != "auto":
        msg = f"不支持的第三方数据服务配置：{mode[:40]}（可选 auto/fake/http_json/pdl）"
        raise LookupSourceError(msg)
    pdl_key = os.environ.get("HRP_PDL_API_KEY", "").strip()
    if pdl_key:
        return PeopleDataLabsProvider(
            pdl_key,
            base_url=os.environ.get("HRP_PDL_BASE_URL", PDL_DEFAULT_BASE_URL),
            timeout=_env_float("HRP_PDL_TIMEOUT", 10.0),
        )
    base_url = os.environ.get("HRP_CONTACT_PROVIDER_BASE_URL", "").strip()
    if base_url:
        return HttpJsonContactProvider(
            base_url,
            api_key=os.environ.get("HRP_CONTACT_PROVIDER_API_KEY", ""),
            timeout=_env_float("HRP_CONTACT_PROVIDER_TIMEOUT", 10.0),
        )
    raise LookupSourceError(UNCONFIGURED_MESSAGE)


def contact_provider_status() -> tuple[bool, str]:
    """返回第三方数据配置状态（不暴露任何密钥），供 UI 提示。"""
    try:
        provider = get_contact_provider()
    except LookupSourceError as exc:
        return False, exc.message
    except Exception as exc:
        logger.warning("读取第三方数据服务配置异常：%s", type(exc).__name__)
        logger.debug("第三方数据服务配置异常详情", exc_info=True)
        return False, "第三方数据服务配置异常，请检查环境变量配置"
    name = str(getattr(provider, "name", "") or "")[:LOOKUP_PROVIDER_MAX]
    return True, f"已配置第三方数据服务：{name}"
