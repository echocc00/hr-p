# ruff: noqa: RUF001, RUF002
"""社交平台公开主页线索检索（外部 Maigret 子进程，不落库）。

- 只在进程外调用 Maigret（不 import、不新增 Django 依赖），固定安全参数；
- 结果只作为人工确认候选，由既有材料添加接口落库，不在本模块写数据库；
- 未安装/超时/退出码非零/报告缺失/格式异常都映射为可读中文错误，不阻断手工录入。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .constants import MATERIAL_CONTENT_MAX_CHARS
from .constants import MATERIAL_TITLE_MAX_CHARS

MAX_CANDIDATES = 50
SITE_MAX_CHARS = 80
URL_MAX_CHARS = 500
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
MAX_RANK = 10**18
DEFAULT_BIN = "maigret"
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_SITE_TIMEOUT_SECONDS = 6
DEFAULT_TOP_SITES = 500
EXCLUDED_TAGS = "porn,dating"


class SocialSearchError(Exception):
    """社交账号检索的可读错误（不落库、不影响手工材料录入）。"""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass(frozen=True)
class SocialCandidate:
    site: str
    url: str
    material_title: str
    material_content: str


@dataclass(frozen=True)
class SocialSearchResult:
    raw_input: str
    username: str
    derived_from_email: bool
    candidates: list[SocialCandidate]


@dataclass(frozen=True)
class _SearchInput:
    raw_input: str
    username: str
    derived_from_email: bool


def normalize_query(raw: str) -> tuple[str, bool]:
    """把输入归一为 Maigret 候选用户名；邮箱只取 ``@`` 前前缀（非按邮箱直查）。"""
    text = (raw or "").strip()
    if not text:
        msg = "请输入要检索的用户名或邮箱前缀"
        raise SocialSearchError(msg)
    if "@" in text:
        if not EMAIL_RE.match(text):
            msg = "邮箱格式不合法，请输入完整邮箱地址"
            raise SocialSearchError(msg)
        local = text.split("@", 1)[0]
        username = local.split("+", 1)[0].strip()
        if not username:
            msg = "邮箱前缀为空，无法推导候选用户名"
            raise SocialSearchError(msg)
        if not USERNAME_RE.match(username):
            msg = (
                "用户名格式不合法：只支持字母、数字、点、下划线、连字符，"
                "且以字母或数字开头"
            )
            raise SocialSearchError(msg)
        return username, True
    if not USERNAME_RE.match(text):
        msg = (
            "用户名格式不合法：只支持字母、数字、点、下划线、连字符，且以字母或数字开头"
        )
        raise SocialSearchError(msg)
    return text, False


def _env_bin() -> str:
    return os.environ.get("HRP_MAIGRET_BIN", "").strip() or DEFAULT_BIN


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _material_title(site: str, username: str) -> str:
    return f"社交平台·{site}：{username}"[:MATERIAL_TITLE_MAX_CHARS]


def _material_content(query: _SearchInput, *, site: str, url: str) -> str:
    source_note = (
        "（由邮箱前缀推导，不是按邮箱直查）" if query.derived_from_email else ""
    )
    lines = [
        "候选社交账号线索（待人工核实）",
        f"站点：{site}",
        f"主页链接：{url}",
        f"检索输入：{query.raw_input}",
        f"实际检索用户名：{query.username}{source_note}",
        "请打开链接确认是否同一人后再用于后续分析。",
    ]
    return "\n".join(lines)[:MATERIAL_CONTENT_MAX_CHARS]


def _rank_key(entry: dict[str, Any]) -> int:
    """按 Maigret 站点热度（Alexa rank）排序；缺失或哨兵值排最后。"""
    raw_rank = entry.get("rank")
    if isinstance(raw_rank, int) and 0 < raw_rank < MAX_RANK:
        return raw_rank
    site = entry.get("site")
    if isinstance(site, dict):
        raw_alexa = site.get("alexaRank")
        if isinstance(raw_alexa, int) and 0 < raw_alexa < MAX_RANK:
            return raw_alexa
    return MAX_RANK


def _parse_report(raw_text: str, query: _SearchInput) -> list[SocialCandidate]:
    try:
        payload = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError) as exc:
        msg = "检索结果格式不符合预期"
        raise SocialSearchError(msg, status=502) from exc
    if not isinstance(payload, dict):
        msg = "检索结果格式不符合预期"
        raise SocialSearchError(msg, status=502)

    ranked: list[tuple[int, SocialCandidate]] = []
    for site_key, entry in payload.items():
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        if not isinstance(status, dict):
            status = entry
        raw_status = str(status.get("status") or "").strip().lower()
        if raw_status and raw_status != "claimed":
            continue
        site = str(status.get("site_name") or site_key or "").strip()[:SITE_MAX_CHARS]
        if not site:
            continue
        url = str(status.get("url") or entry.get("url_main") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        if len(url) > URL_MAX_CHARS:
            continue
        ranked.append(
            (
                _rank_key(entry),
                SocialCandidate(
                    site=site,
                    url=url,
                    material_title=_material_title(site, query.username),
                    material_content=_material_content(query, site=site, url=url),
                ),
            )
        )
    ranked.sort(key=lambda item: (item[0], item[1].site.lower(), item[1].url))
    return [candidate for _rank, candidate in ranked[:MAX_CANDIDATES]]


MAIGRET_ENV_ALLOWLIST: tuple[str, ...] = (
    "PATH",
    "HOME",
    "TMPDIR",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "PYTHONIOENCODING",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "SYSTEMROOT",
    "WINDIR",
    "USERPROFILE",
)


def _maigret_env() -> dict[str, str]:
    """最小子进程环境：不把应用密钥/数据库连接串/API Key 泄漏给外部 Maigret。"""
    return {key: os.environ[key] for key in MAIGRET_ENV_ALLOWLIST if key in os.environ}


def search_accounts(raw_query: str) -> SocialSearchResult:
    """调用外部 Maigret 检索公开主页线索；只读，不写数据库。"""
    raw_input = (raw_query or "").strip()
    username, derived_from_email = normalize_query(raw_input)
    query = _SearchInput(
        raw_input=raw_input,
        username=username,
        derived_from_email=derived_from_email,
    )
    binary = _env_bin()
    timeout = _env_float("HRP_MAIGRET_TIMEOUT", DEFAULT_TIMEOUT_SECONDS)
    site_timeout = _env_int("HRP_MAIGRET_SITE_TIMEOUT", DEFAULT_SITE_TIMEOUT_SECONDS)
    top_sites = _env_int("HRP_MAIGRET_TOP_SITES", DEFAULT_TOP_SITES)

    with tempfile.TemporaryDirectory(prefix="hrp-maigret-") as tmpdir:
        cmd = [
            binary,
            username,
            "--json",
            "simple",
            "--folderoutput",
            tmpdir,
            "--no-autoupdate",
            "--no-recursion",
            "--no-color",
            "--no-progressbar",
            "--timeout",
            str(site_timeout),
            "--top-sites",
            str(top_sites),
            "--exclude-tags",
            EXCLUDED_TAGS,
        ]
        try:
            completed = subprocess.run(  # noqa: S603
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
                cwd=tmpdir,
                env=_maigret_env(),
            )
        except FileNotFoundError as exc:
            msg = "未找到 Maigret 检索命令（请安装 maigret 或配置 HRP_MAIGRET_BIN）"
            raise SocialSearchError(msg, status=503) from exc
        except subprocess.TimeoutExpired as exc:
            msg = f"社交账号检索超时（超过 {timeout:g} 秒），请稍后重试或调小检索范围"
            raise SocialSearchError(msg, status=504) from exc
        except OSError as exc:
            msg = "社交账号检索命令无法执行，请检查 HRP_MAIGRET_BIN 配置"
            raise SocialSearchError(msg, status=503) from exc
        if completed.returncode != 0:
            msg = f"社交账号检索失败（退出码 {completed.returncode}），请稍后重试"
            raise SocialSearchError(msg, status=502)

        reports = sorted(Path(tmpdir).glob("report_*_simple.json"))
        if not reports:
            msg = "检索结果文件缺失"
            raise SocialSearchError(msg, status=502)
        try:
            raw_text = reports[0].read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            msg = "检索结果格式不符合预期"
            raise SocialSearchError(msg, status=502) from exc
        candidates = _parse_report(raw_text, query)

    return SocialSearchResult(
        raw_input=raw_input,
        username=username,
        derived_from_email=derived_from_email,
        candidates=candidates,
    )
