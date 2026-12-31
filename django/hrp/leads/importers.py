# ruff: noqa: RUF001, RUF002
"""职位线索四格式导入解析（粘贴 / CSV / JSON / HTML 快照）与去重键。

只做纯解析与校验（不写库）；缺标题或缺 JD 正文一律抛 ``LeadImportError``，
由服务层整批拒绝且不落库。
"""

from __future__ import annotations

import csv
import hashlib
import html as html_lib
import io
import json
import re
import urllib.parse
from html.parser import HTMLParser
from typing import Any

from hrp.integrations.urls import is_http_url

from .constants import SOURCE_KINDS
from .errors import LeadError

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
LINE_KV_RE = re.compile(r"^\s*([^:：]{1,16})\s*[:：]\s*(.*)$")
SEPARATOR_RE = re.compile(r"^\s*---\s*$", re.MULTILINE)
BLANK_SPLIT_RE = re.compile(r"\n\s*\n")
META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
META_ATTR_RE = re.compile(r"""([a-zA-Z_-]+)\s*=\s*["']([^"']*)["']""")
TITLE_TAG_RE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.IGNORECASE)
PAGE_TITLE_RE = re.compile(r"【([^】]+?)招聘】")
JOB_INTRO_RE = re.compile(
    r'<dd[^>]*data-selector=["\']job-intro-content["\'][^>]*>([\s\S]*?)</dd>',
    re.IGNORECASE,
)
RECRUITER_NAME_RE = re.compile(r'"recruiterName"\s*:\s*"([^"]{1,60})"')
RECRUITER_TITLE_RE = re.compile(r'"recruiterTitle"\s*:\s*"([^"]{1,60})"')
SALARY_DESC_RE = re.compile(r"薪资\s*([^,，\s<]+)")
LIEPIN_JOB_ID_RE = re.compile(r"liepin\.com/(?:a|job)/(\d+)\.shtml", re.IGNORECASE)
JSON_CONTROL_ESCAPES = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}
CHALLENGE_PAGE_MAX_LEN = 4096
MAX_IMPORT_ITEMS = 200
MAX_SOURCE_LABEL_LENGTH = 50
SOURCE_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
SOURCE_URL_MARKER_RE = re.compile(r"[:/\\?#@.]")


class LeadImportError(LeadError):
    """导入内容不合法（可读中文，HTTP 400，整批不落库）。"""


_ALIASES: dict[str, str] = {
    "标题": "title",
    "职位": "title",
    "职位名称": "title",
    "岗位": "title",
    "岗位名称": "title",
    "title": "title",
    "发布猎头": "publisher",
    "发布方": "publisher",
    "猎头": "publisher",
    "发布人": "publisher",
    "publisher": "publisher",
    "hiringorganization": "publisher",
    "城市": "city",
    "工作城市": "city",
    "地点": "city",
    "工作地点": "city",
    "city": "city",
    "薪资": "salary",
    "月薪": "salary",
    "薪资范围": "salary",
    "salary": "salary",
    "经验": "experience",
    "经验要求": "experience",
    "年限": "experience",
    "experience": "experience",
    "experienceRequirements": "experience",
    "学历": "education",
    "学历要求": "education",
    "education": "education",
    "educationRequirements": "education",
    "链接": "source_url",
    "来源": "source_url",
    "来源链接": "source_url",
    "url": "source_url",
    "applyurl": "source_url",
    "source_url": "source_url",
    "外部id": "external_id",
    "外部ID": "external_id",
    "职位id": "external_id",
    "职位ID": "external_id",
    "job_id": "external_id",
    "jobid": "external_id",
    "external_id": "external_id",
    "职位描述": "description",
    "描述": "description",
    "正文": "description",
    "jd": "description",
    "jd正文": "description",
    "职责": "description",
    "任职要求": "description",
    "职位详情": "description",
    "description": "description",
    "发布时间": "published_at",
    "发布日期": "published_at",
    "published_at": "published_at",
    "dateposted": "published_at",
}

_FIELDS: tuple[str, ...] = (
    "title",
    "publisher",
    "city",
    "salary",
    "experience",
    "education",
    "source_url",
    "external_id",
    "description",
    "published_at",
)

_LIMITS: dict[str, int] = {
    "title": 200,
    "publisher": 100,
    "city": 50,
    "salary": 100,
    "experience": 50,
    "education": 50,
    "source_url": 500,
    "external_id": 100,
    "published_at": 50,
}


def _alias(key: str) -> str | None:
    text = str(key or "").strip()
    if not text:
        return None
    return (
        _ALIASES.get(text) or _ALIASES.get(text.lower()) or _ALIASES.get(text.upper())
    )


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        return _text(value.get("name") or value.get("value") or "")
    if isinstance(value, list):
        parts = [_text(v) for v in value]
        return "、".join(p for p in parts if p)
    return WS_RE.sub(" ", str(value)).strip()


def _clean_description(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        value = value.get("description") or value.get("value") or ""
    text = str(value)
    if "<" in text and ">" in text:
        text = html_lib.unescape(TAG_RE.sub(" ", text))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _normalize_item(raw: dict[str, Any]) -> dict[str, Any]:
    item: dict[str, Any] = {}
    for field in _FIELDS:
        value = raw.get(field, "")
        if field == "description":
            item[field] = _clean_description(value)
        else:
            text = _text(value)
            limit = _LIMITS.get(field)
            item[field] = text[:limit] if limit else text
    return item


def _is_plain_source_label(value: str) -> bool:
    """是否为平台/渠道纯文本来源标签（如「猎聘」），而非链接或疑似链接。"""
    text = value.strip()
    if not text or len(text) > MAX_SOURCE_LABEL_LENGTH:
        return False
    if SOURCE_SCHEME_RE.match(text):
        return False
    return SOURCE_URL_MARKER_RE.search(text) is None


def _validate_items(
    items: list[dict[str, Any]], *, allow_plain_source_label: bool = False
) -> list[dict[str, Any]]:
    if not items:
        msg = "未解析到任何职位线索，请检查导入内容"
        raise LeadImportError(msg)
    if len(items) > MAX_IMPORT_ITEMS:
        msg = f"单次导入最多 {MAX_IMPORT_ITEMS} 条职位线索，请分批导入"
        raise LeadImportError(msg)
    for item in items:
        if not item.get("title"):
            msg = "导入内容缺少职位标题"
            raise LeadImportError(msg)
        if not item.get("description"):
            msg = "导入内容缺少 JD 正文"
            raise LeadImportError(msg)
        source_url = item.get("source_url") or ""
        if source_url and not is_http_url(
            source_url, max_length=_LIMITS.get("source_url", 500)
        ):
            if allow_plain_source_label and _is_plain_source_label(source_url):
                item["source_url"] = ""
                continue
            msg = (
                "来源链接不合法（仅支持 http:// 或 https:// 链接；"
                "平台名请填「发布猎头」或删除来源行）"
            )
            raise LeadImportError(msg)
    return items


def _from_mapping(raw: dict[str, Any]) -> dict[str, Any]:
    mapped: dict[str, Any] = {}
    for key, value in raw.items():
        field = _alias(key)
        if field is None:
            continue
        if mapped.get(field) in (None, "") or field == "description":
            mapped[field] = value
    return _normalize_item(mapped)


def _apply_kv_line(
    mapped: dict[str, Any], field: str, value: str, desc_lines: list[str]
) -> None:
    if field == "description":
        if value:
            desc_lines.append(value)
        return
    if value:
        mapped[field] = (
            f"{mapped[field]} {value}".strip() if mapped.get(field) else value
        )


def _append_continuation(
    line: str, current: str | None, mapped: dict[str, Any], desc_lines: list[str]
) -> None:
    stripped = line.strip()
    if not stripped:
        return
    if current == "description":
        desc_lines.append(stripped)
    elif current is not None and mapped.get(current):
        mapped[current] = f"{mapped[current]} {stripped}".strip()


def _split_paste_lines(
    lines: list[str],
) -> tuple[dict[str, Any], list[str], list[str], bool]:
    mapped: dict[str, Any] = {}
    preamble: list[str] = []
    desc_lines: list[str] = []
    current: str | None = None
    has_key = False
    for line in lines:
        match = LINE_KV_RE.match(line)
        field = _alias(match.group(1)) if match else None
        if match is not None and field is not None:
            has_key = True
            current = field
            _apply_kv_line(mapped, field, match.group(2).strip(), desc_lines)
            continue
        if current is None:
            if line.strip():
                preamble.append(line.strip())
            continue
        _append_continuation(line, current, mapped, desc_lines)
    return mapped, preamble, desc_lines, has_key


def _parse_paste_block(block: str) -> dict[str, Any]:
    mapped, preamble, desc_lines, has_key = _split_paste_lines(block.splitlines())
    if not has_key:
        if not preamble:
            return {}
        return _normalize_item(
            {"title": preamble[0], "description": "\n".join(preamble[1:])}
        )
    if desc_lines:
        mapped["description"] = "\n".join(desc_lines)
    if "title" not in mapped and preamble:
        mapped["title"] = preamble[0]
        rest = preamble[1:]
        if rest:
            mapped["description"] = "\n".join(
                [mapped.get("description", ""), *rest]
            ).strip()
    return _normalize_item(mapped)


def _parse_paste(
    raw: str, *, allow_plain_source_label: bool = False
) -> list[dict[str, Any]]:
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if SEPARATOR_RE.search(text):
        blocks = [b for b in SEPARATOR_RE.split(text) if b.strip()]
    else:
        candidates = [b for b in BLANK_SPLIT_RE.split(text) if b.strip()]
        if len(candidates) > 1 and all(
            "标题" in b or "title" in b.lower() for b in candidates
        ):
            blocks = candidates
        else:
            blocks = [text] if text else []
    if len(blocks) > MAX_IMPORT_ITEMS:
        msg = f"单次导入最多 {MAX_IMPORT_ITEMS} 条职位线索，请分批导入"
        raise LeadImportError(msg)
    items = [_parse_paste_block(block) for block in blocks]
    return _validate_items(
        [item for item in items if item],
        allow_plain_source_label=allow_plain_source_label,
    )


def _parse_csv(
    raw: str, *, allow_plain_source_label: bool = False
) -> list[dict[str, Any]]:
    text = raw.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        msg = "CSV 缺少表头"
        raise LeadImportError(msg)
    items: list[dict[str, Any]] = []
    for row in reader:
        if not any((value or "").strip() for value in row.values()):
            continue
        items.append(_from_mapping(dict(row)))
        if len(items) > MAX_IMPORT_ITEMS:
            msg = f"单次导入最多 {MAX_IMPORT_ITEMS} 条职位线索，请分批导入"
            raise LeadImportError(msg)
    return _validate_items(items, allow_plain_source_label=allow_plain_source_label)


def _parse_json(
    raw: str, *, allow_plain_source_label: bool = False
) -> list[dict[str, Any]]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        msg = "JSON 格式不合法"
        raise LeadImportError(msg) from exc
    if isinstance(data, dict):
        for wrapper in ("jobs", "items", "data", "posts"):
            if wrapper in data:
                inner = data[wrapper]
                if not isinstance(inner, list):
                    msg = "JSON 中的职位列表结构不合法"
                    raise LeadImportError(msg)
                data = inner
                break
        else:
            data = [data]
    if not isinstance(data, list):
        msg = "JSON 顶层必须是对象或数组"
        raise LeadImportError(msg)
    if len(data) > MAX_IMPORT_ITEMS:
        msg = f"单次导入最多 {MAX_IMPORT_ITEMS} 条职位线索，请分批导入"
        raise LeadImportError(msg)
    items: list[dict[str, Any]] = []
    for entry in data:
        if not isinstance(entry, dict):
            msg = "JSON 条目结构不合法"
            raise LeadImportError(msg)
        items.append(_from_mapping(entry))
    return _validate_items(items, allow_plain_source_label=allow_plain_source_label)


class _SnapshotHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.jsonld_blocks: list[str] = []
        self.title_parts: list[str] = []
        self.body_parts: list[str] = []
        self._in_jsonld = False
        self._in_title = False
        self._skip_depth = 0
        self._jsonld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name == "script":
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            if "ld+json" in attr_map.get("type", "").lower():
                self._in_jsonld = True
                self._jsonld_buf = []
            else:
                self._skip_depth += 1
        elif name == "style":
            self._skip_depth += 1
        elif name == "title":
            self._in_title = True
        elif name in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4"):
            self.body_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name == "script":
            if self._in_jsonld:
                self.jsonld_blocks.append("".join(self._jsonld_buf))
                self._in_jsonld = False
                self._jsonld_buf = []
            elif self._skip_depth > 0:
                self._skip_depth -= 1
        elif name == "style" and self._skip_depth > 0:
            self._skip_depth -= 1
        elif name == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._jsonld_buf.append(data)
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._skip_depth > 0:
            return
        self.body_parts.append(data)


def _iter_jsonld_nodes(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, list):
        for item in node:
            found.extend(_iter_jsonld_nodes(item))
    elif isinstance(node, dict):
        graph = node.get("@graph")
        if graph is not None:
            found.extend(_iter_jsonld_nodes(graph))
        node_type = node.get("@type")
        types = node_type if isinstance(node_type, list) else [node_type]
        if any(str(t).lower() == "jobposting" for t in types if t):
            found.append(node)
        for key, value in node.items():
            if key == "@graph":
                continue
            if isinstance(value, (dict, list)):
                found.extend(_iter_jsonld_nodes(value))
    return found


_SALARY_UNIT_SUFFIX = {
    "MONTH": "/月",
    "YEAR": "/年",
    "DAY": "/天",
    "HOUR": "/小时",
}


def _format_salary_number(raw: Any) -> str:
    text = _text(raw)
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return text
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def _format_salary_value(value: dict[str, Any]) -> str:
    low = _format_salary_number(value.get("minValue"))
    high = _format_salary_number(value.get("maxValue"))
    if not low and not high:
        return ""
    amount = f"{low}-{high}" if low and high else (low or high)
    unit = _text(value.get("unitText")).upper()
    suffix = _SALARY_UNIT_SUFFIX.get(unit, f" {unit}" if unit else "")
    return f"{amount}{suffix}"


def _jobposting_to_item(node: dict[str, Any]) -> dict[str, Any]:
    location = node.get("jobLocation")
    if isinstance(location, list):
        location = location[0] if location else {}
    city = ""
    if isinstance(location, dict):
        address = location.get("address")
        if isinstance(address, dict):
            city = _text(address.get("addressLocality") or address.get("addressRegion"))
        else:
            city = _text(address)
    org = node.get("hiringOrganization")
    publisher = _text(org.get("name") if isinstance(org, dict) else org)
    salary_raw = node.get("baseSalary")
    if isinstance(salary_raw, dict):
        value = salary_raw.get("value")
        if isinstance(value, dict):
            salary = _format_salary_value(value)
            if not salary:
                salary = _text(salary_raw.get("name"))
        else:
            salary = _text(value or salary_raw.get("name"))
    else:
        salary = _text(salary_raw)
    identifier = node.get("identifier")
    external_id = _text(
        identifier.get("value") if isinstance(identifier, dict) else identifier
    )
    source_url = _text(node.get("url")) or _text(node.get("sameAs"))
    return _normalize_item(
        {
            "title": node.get("title"),
            "description": node.get("description"),
            "city": city,
            "publisher": publisher,
            "salary": salary,
            "experience": node.get("experienceRequirements"),
            "education": node.get("educationRequirements"),
            "published_at": node.get("datePosted"),
            "source_url": source_url,
            "external_id": external_id,
        }
    )


def _parse_jsonld_block(block: str) -> Any | None:
    try:
        return json.loads(block)
    except json.JSONDecodeError:
        pass
    sanitized = _escape_json_control_chars(block)
    try:
        return json.loads(sanitized)
    except json.JSONDecodeError:
        return None


def _escape_json_control_chars(text: str) -> str:
    out: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                out.append(char)
                escaped = False
                continue
            if char == "\\":
                out.append(char)
                escaped = True
                continue
            if char == '"':
                out.append(char)
                in_string = False
                continue
            out.append(JSON_CONTROL_ESCAPES.get(char, char))
            continue
        if char == '"':
            in_string = True
        out.append(char)
    return "".join(out)


def _jsonld_jobposting_nodes(raw_html: str) -> list[dict[str, Any]]:
    parser = _SnapshotHTMLParser()
    parser.feed(raw_html or "")
    parser.close()
    nodes: list[dict[str, Any]] = []
    for block in parser.jsonld_blocks:
        data = _parse_jsonld_block(block)
        if data is not None:
            nodes.extend(_iter_jsonld_nodes(data))
    return nodes


def parse_html_job_postings(raw_html: str) -> list[dict[str, Any]]:
    """只提取 JSON-LD JobPosting 节点；页面没有结构化职位时返回空列表。"""
    items = [_jobposting_to_item(node) for node in _jsonld_jobposting_nodes(raw_html)]
    return [item for item in items if item.get("title") or item.get("description")]


def _meta_description(raw: str) -> str:
    for tag in META_TAG_RE.findall(raw):
        attrs = {key.lower(): value for key, value in META_ATTR_RE.findall(tag)}
        if attrs.get("name", "").lower() == "description":
            return _text(html_lib.unescape(attrs.get("content", "")))
    return ""


def _title_from_page(raw: str) -> tuple[str, str]:
    match = TITLE_TAG_RE.search(raw)
    if not match:
        return "", ""
    text = _text(html_lib.unescape(TAG_RE.sub("", match.group(1))))
    bracket = PAGE_TITLE_RE.search(text)
    if not bracket:
        return text, ""
    inner = bracket.group(1).strip()
    prefix_match = re.match(r"^(\S{1,4})\s+(.+)$", inner)
    if prefix_match and not re.search(r"[a-zA-Z0-9]", prefix_match.group(1)):
        return prefix_match.group(2).strip(), prefix_match.group(1)
    return inner, ""


def _recruiter_from_html(raw: str) -> tuple[str, str]:
    text = html_lib.unescape(raw)
    name_match = RECRUITER_NAME_RE.search(text)
    title_match = RECRUITER_TITLE_RE.search(text)
    name = _text(name_match.group(1)) if name_match else ""
    title = _text(title_match.group(1)) if title_match else ""
    return name, title


def _salary_from_meta(raw: str) -> str:
    match = SALARY_DESC_RE.search(_meta_description(raw))
    return match.group(1).strip() if match else ""


def _liepin_job_id(url: str) -> str:
    match = LIEPIN_JOB_ID_RE.search(url or "")
    return match.group(1) if match else ""


def _intro_from_html(raw: str) -> str:
    match = JOB_INTRO_RE.search(raw or "")
    if not match:
        return ""
    return _clean_description(html_lib.unescape(match.group(1)))


def detect_liepin_page_problem(page_url: str, raw_html: str) -> str:
    """识别猎聘详情页的验证挑战页/软 404/停招页；正常页返回空串。"""
    parsed = urllib.parse.urlsplit(page_url or "")
    host = parsed.hostname or ""
    if "wow.liepin.com" in host or "transit.html" in (parsed.path or ""):
        return "challenge"
    text = raw_html or ""
    has_anchors = "job-intro-content" in text or (
        "JobPosting" in text and "ld+json" in text
    )
    if "此页面似乎不存在" in text or "我们找遍了所有地方" in text:
        if not has_anchors:
            return "not_found"
    if "该职位已暂停招聘" in text and "job-intro-content" not in text:
        return "paused"
    if not has_anchors and len(text) < CHALLENGE_PAGE_MAX_LEN:
        return "challenge"
    return ""


def parse_liepin_detail_html(
    raw_html: str, source_url: str = ""
) -> dict[str, Any] | None:
    """解析猎聘详情页（JSON-LD JobPosting 优先，回退 job-intro-content 正文）。"""
    raw = raw_html or ""
    nodes = _jsonld_jobposting_nodes(raw)
    item: dict[str, Any] | None = None
    for node in nodes:
        candidate = _jobposting_to_item(node)
        if candidate.get("title") or candidate.get("description"):
            item = candidate
            break
    intro = _intro_from_html(raw)
    if item is None and not intro:
        return None
    if item is None:
        item = _normalize_item({})
    page_title, page_city = _title_from_page(raw)
    item["title"] = item.get("title") or page_title
    item["description"] = item.get("description") or intro
    item["city"] = item.get("city") or page_city
    item["salary"] = item.get("salary") or _salary_from_meta(raw)
    source = item.get("source_url") or ""
    job_id = (
        item.get("external_id") or _liepin_job_id(source) or _liepin_job_id(source_url)
    )
    if job_id:
        item["external_id"] = job_id
    if not source.startswith(("http://", "https://")):
        item["source_url"] = source_url
    recruiter_name, recruiter_title = _recruiter_from_html(raw)
    masked_company = item.get("publisher", "")
    detail_url = source_url or item.get("source_url") or ""
    is_headhunter = "/a/" in detail_url
    item["publisher"] = (
        recruiter_name if is_headhunter else (recruiter_name or masked_company)
    )
    normalized = _normalize_item(item)
    normalized["masked_company"] = masked_company
    normalized["recruiter_title"] = recruiter_title
    return normalized


def _parse_html(
    raw: str, *, allow_plain_source_label: bool = False
) -> list[dict[str, Any]]:
    items = parse_html_job_postings(raw)
    if items:
        return _validate_items(items, allow_plain_source_label=allow_plain_source_label)
    parser = _SnapshotHTMLParser()
    parser.feed(raw)
    parser.close()
    title = _text("".join(parser.title_parts))
    body = _clean_description("".join(parser.body_parts))
    return _validate_items(
        [_normalize_item({"title": title, "description": body})],
        allow_plain_source_label=allow_plain_source_label,
    )


def validate_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """公开的整批校验入口：缺标题或缺 JD 正文抛 ``LeadImportError``。"""
    return _validate_items(items)


def parse_posts(
    raw_text: str,
    source_kind: str,
    *,
    allow_plain_source_label: bool = True,
) -> list[dict[str, Any]]:
    """把四格式导入内容解析为规范职位字段列表；不合法抛 ``LeadImportError``。

    手动导入默认允许纯文本平台来源标签（D46 方案 B）；抓取路径传
    ``allow_plain_source_label=False`` 保持严格校验。
    """
    if source_kind not in SOURCE_KINDS:
        msg = "不支持的导入格式"
        raise LeadImportError(msg)
    raw = (raw_text or "").strip()
    if not raw:
        msg = "请粘贴或上传职位内容"
        raise LeadImportError(msg)
    if source_kind == "url":
        msg = "链接导入需粘贴 http/https 职位链接并由抓取服务解析"
        raise LeadImportError(msg)
    if source_kind == "csv":
        return _parse_csv(raw, allow_plain_source_label=allow_plain_source_label)
    if source_kind == "json":
        return _parse_json(raw, allow_plain_source_label=allow_plain_source_label)
    if source_kind == "html":
        return _parse_html(raw, allow_plain_source_label=allow_plain_source_label)
    if source_kind == "liepin_crawler":
        return _parse_html(raw)
    return _parse_paste(raw, allow_plain_source_label=allow_plain_source_label)


def parse_html_posts(raw_html: str) -> list[dict[str, Any]]:
    """HTML 快照解析入口（抓取适配器复用）。"""
    return _parse_html((raw_html or "").strip())


def _norm_url(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _norm_text(value: str) -> str:
    return WS_RE.sub(" ", str(value or "")).strip().lower()


def compute_dedup_key(item: dict[str, Any]) -> str:
    """去重键优先级：external_id > source_url > 规范化指纹（sha256）。"""
    external_id = _text(item.get("external_id"))
    if external_id:
        basis = f"ext:{external_id}"
    else:
        source_url = _text(item.get("source_url"))
        if source_url:
            basis = f"url:{_norm_url(source_url)}"
        else:
            fingerprint = "|".join(
                [
                    _norm_text(item.get("title", "")),
                    _norm_text(item.get("city", "")),
                    _norm_text(item.get("publisher", "")),
                    _norm_text(item.get("description", "")),
                ]
            )
            basis = f"fp:{fingerprint}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()
