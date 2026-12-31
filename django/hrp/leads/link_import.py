# ruff: noqa: RUF001, RUF002, RUF003
"""职位链接导入：安全 HTTP 抓取（SSRF 防护、超时、大小上限）与页面解析。"""

from __future__ import annotations

import functools
import http.client
import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING
from typing import Any

from hrp.integrations.urls import CONTROL_CHAR_LIMIT
from hrp.integrations.urls import MAX_URL_LENGTH

from .importers import MAX_IMPORT_ITEMS
from .importers import LeadImportError
from .importers import detect_liepin_page_problem
from .importers import parse_html_job_postings
from .importers import parse_liepin_detail_html
from .importers import parse_posts
from .importers import validate_items

if TYPE_CHECKING:
    from collections.abc import Callable

MAX_IMPORT_URLS = 20
MAX_LINK_BYTES = 2 * 1024 * 1024
DEFAULT_TIMEOUT = 10.0
ALLOWED_CONTENT_TYPES: tuple[str, ...] = (
    "text/html",
    "application/xhtml+xml",
    "application/json",
    "text/plain",
)
PAGE_PROBLEM_MESSAGES: dict[str, str] = {
    "challenge": "链接触发猎聘验证/风控挑战页，已停止抓取，请稍后再试或改用粘贴导入",
    "not_found": "链接职位不存在或已下线",
    "paused": "链接职位已暂停招聘",
}


@dataclass
class FetchedPage:
    url: str
    content_type: str
    text: str


def validate_link_url(url: str) -> str:
    """校验链接语法（http/https + 域名 + 长度/控制字符），不发起网络请求。"""
    text = (url or "").strip()
    if not text:
        msg = "链接不能为空"
        raise LeadImportError(msg)
    if len(text) > MAX_URL_LENGTH or any(
        ord(ch) < CONTROL_CHAR_LIMIT or ch.isspace() for ch in text
    ):
        msg = "链接格式不合法（长度超限或包含空白/控制字符）"
        raise LeadImportError(msg)
    try:
        parsed = urllib.parse.urlsplit(text)
        _ = parsed.port
    except ValueError as exc:
        msg = "链接端口不合法"
        raise LeadImportError(msg) from exc
    if parsed.scheme not in ("http", "https"):
        msg = "仅支持 http/https 链接"
        raise LeadImportError(msg)
    if not parsed.hostname:
        msg = "链接格式不合法（缺少域名）"
        raise LeadImportError(msg)
    if parsed.username or parsed.password:
        msg = "链接不允许包含账号密码"
        raise LeadImportError(msg)
    return text


def _is_public_ip(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return not (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _resolve_public_address(host: str, port: int) -> str:
    """解析域名并确认全部解析结果均为公网地址；返回固定用于连接的单个公网 IP。"""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        msg = f"链接域名无法解析：{host}"
        raise LeadImportError(msg) from exc
    addresses: list[str] = []
    for info in infos:
        address = str(info[4][0])
        if address not in addresses:
            addresses.append(address)
    if not addresses or any(not _is_public_ip(address) for address in addresses):
        msg = "仅支持公网 http/https 地址（已拒绝内网/本机/元数据地址）"
        raise LeadImportError(msg)
    return addresses[0]


def validate_public_url(url: str) -> str:
    """校验链接为公网 http/https 地址（防 SSRF），解析域名并检查全部 IP。"""
    text = validate_link_url(url)
    parsed = urllib.parse.urlsplit(text)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    _resolve_public_address(host, port)
    return text


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 2

    def redirect_request(  # noqa: PLR0913, PLR0917
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _PinnedConnectionMixin:
    """把 TCP 连接固定到已校验的公网 IP，避免校验后再次解析造成 DNS rebinding。"""

    _pinned_address: str

    def _init_pinned(self, pinned_address: str) -> None:
        self._pinned_address = pinned_address
        # Python 3.14 的 HTTPConnection/HTTPSConnection 通过实例属性
        # _create_connection 建连; 保留原 hostname 用于 Host 头/TLS SNI/证书校验,
        # 仅把目标地址换成固定 IP。
        self._create_connection = self._create_pinned_connection

    def _create_pinned_connection(
        self,
        address: tuple[str, int],
        timeout: float | None = None,
        source_address: tuple[str, int] | None = None,
    ) -> socket.socket:
        _host, port = address
        return socket.create_connection(
            (self._pinned_address, port),
            timeout,
            source_address,
        )


class _PinnedHTTPConnection(_PinnedConnectionMixin, http.client.HTTPConnection):
    def __init__(self, host: str, **kwargs: Any) -> None:
        pinned_address = kwargs.pop("pinned_address")
        super().__init__(host, **kwargs)
        self._init_pinned(pinned_address)


class _PinnedHTTPSConnection(_PinnedConnectionMixin, http.client.HTTPSConnection):
    def __init__(self, host: str, **kwargs: Any) -> None:
        pinned_address = kwargs.pop("pinned_address")
        super().__init__(host, **kwargs)
        self._init_pinned(pinned_address)


def _resolve_request_target(req: urllib.request.Request) -> str:
    parsed = urllib.parse.urlsplit(validate_link_url(req.full_url))
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return _resolve_public_address(parsed.hostname or "", port)


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> Any:
        pinned_address = _resolve_request_target(req)
        return self.do_open(
            functools.partial(_PinnedHTTPConnection, pinned_address=pinned_address),
            req,
        )


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    _context: Any

    def https_open(self, req: urllib.request.Request) -> Any:
        pinned_address = _resolve_request_target(req)
        return self.do_open(
            functools.partial(_PinnedHTTPSConnection, pinned_address=pinned_address),
            req,
            context=self._context,
        )


def _open_url(request: urllib.request.Request, timeout: float) -> Any:
    # 显式禁用环境代理：抓取必须直连已校验的公网 IP（每跳重定向都会重新解析并固定）。
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _PinnedHTTPHandler(),
        _PinnedHTTPSHandler(),
        _SafeRedirectHandler(),
    )
    return opener.open(request, timeout=timeout)


def _decode_response(response: Any, safe_url: str) -> tuple[str, str, str]:
    final_url = response.geturl() or safe_url
    validate_public_url(final_url)
    content_type = ""
    charset = "utf-8"
    if hasattr(response.headers, "get_content_type"):
        content_type = response.headers.get_content_type() or ""
        charset = response.headers.get_content_charset() or "utf-8"
    raw = response.read(MAX_LINK_BYTES + 1)
    if len(raw) > MAX_LINK_BYTES:
        msg = "链接页面内容过大（超过大小上限），请改用粘贴或 HTML 快照导入"
        raise LeadImportError(msg)
    return final_url, content_type, raw.decode(charset, errors="replace")


def _default_fetch(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> FetchedPage:
    safe_url = validate_link_url(url)
    validate_public_url(safe_url)
    request = urllib.request.Request(  # noqa: S310 - scheme checked above
        safe_url,
        headers={
            "User-Agent": "HRP-LeadImport/1.0 (single URL import)",
            "Accept": (
                "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.5"
            ),
        },
        method="GET",
    )
    try:
        with _open_url(request, timeout) as response:
            final_url, content_type, text = _decode_response(response, safe_url)
            return FetchedPage(url=final_url, content_type=content_type, text=text)
    except LeadImportError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            msg = f"链接访问被拒绝（HTTP {exc.code}），可能触发站点风控，请稍后再试"
        else:
            msg = f"链接抓取失败（HTTP {exc.code}）"
        raise LeadImportError(msg) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if isinstance(exc, TimeoutError) or "timed out" in str(exc):
            msg = "链接抓取超时，请稍后再试"
        else:
            msg = "链接抓取连接失败，请检查链接或网络"
        raise LeadImportError(msg) from exc


def fetch_public_page(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> FetchedPage:
    """公开网页安全抓取入口（自动查找复用；与职位导入共用 SSRF 防护与大小上限）。"""
    return _default_fetch(url, timeout=timeout)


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


def _is_liepin_host(url: str) -> bool:
    host = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    return host == "liepin.com" or host.endswith(".liepin.com")


def _raise_page_problem(problem: str) -> None:
    msg = PAGE_PROBLEM_MESSAGES.get(problem, "链接页面无法解析")
    raise LeadImportError(msg)


def _normalize_content_type(content_type: str) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def _parse_liepin_page(url: str, page: FetchedPage) -> list[dict[str, Any]]:
    problem = detect_liepin_page_problem(page.url, page.text)
    if problem:
        _raise_page_problem(problem)
    item = parse_liepin_detail_html(page.text, source_url=url)
    if item is not None:
        return [item]
    items = parse_html_job_postings(page.text)
    if items:
        for entry in items:
            entry["source_url"] = entry.get("source_url") or url
        return items
    msg = "链接页面未找到职位信息（JSON-LD JobPosting 或猎聘职位正文）"
    raise LeadImportError(msg)


def _parse_page(url: str, page: FetchedPage) -> list[dict[str, Any]]:
    content_type = _normalize_content_type(page.content_type)
    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
        msg = "链接返回的不是网页或 JSON 内容，暂不支持解析"
        raise LeadImportError(msg)
    stripped = page.text.lstrip()
    if "json" in content_type or (not content_type and stripped.startswith(("{", "["))):
        items = parse_posts(page.text, "json", allow_plain_source_label=False)
        for entry in items:
            entry["source_url"] = entry.get("source_url") or url
        return items
    if _is_liepin_host(url) or _is_liepin_host(page.url):
        return _parse_liepin_page(url, page)
    items = parse_html_job_postings(page.text)
    if not items:
        msg = (
            "链接页面未找到职位结构化信息（JSON-LD JobPosting），"
            "请改用粘贴或 HTML 快照导入"
        )
        raise LeadImportError(msg)
    for entry in items:
        entry["source_url"] = entry.get("source_url") or url
    return items


def fetch_url_posts(
    raw_urls: str,
    *,
    fetcher: Callable[[str], Any] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[dict[str, Any]]:
    """抓取一条或多条职位链接并解析为规范职位字段；整批校验不通过抛错。"""
    urls = [line.strip() for line in (raw_urls or "").splitlines() if line.strip()]
    if not urls:
        msg = "请粘贴至少一条职位链接（每行一条）"
        raise LeadImportError(msg)
    if len(urls) > MAX_IMPORT_URLS:
        msg = f"一次最多导入 {MAX_IMPORT_URLS} 条链接"
        raise LeadImportError(msg)
    fetch = fetcher or (lambda link: _default_fetch(link, timeout=timeout))
    collected: list[dict[str, Any]] = []
    for index, raw_url in enumerate(urls, start=1):
        try:
            safe_url = validate_link_url(raw_url)
            page = _coerce_page(fetch(safe_url), safe_url)
            items = _parse_page(safe_url, page)
            for item in items:
                item["source_url"] = item.get("source_url") or page.url or safe_url
            collected.extend(items)
        except LeadImportError as exc:
            msg = f"第 {index} 条链接：{exc.message}"
            raise LeadImportError(msg) from exc
        if len(collected) > MAX_IMPORT_ITEMS:
            msg = (
                f"第 {index} 条链接：单次导入最多 {MAX_IMPORT_ITEMS} 条职位线索，"
                "请分批导入"
            )
            raise LeadImportError(msg)
    return validate_items(collected)
