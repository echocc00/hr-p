# ruff: noqa: RUF001, RUF002
"""自动查找 · C 社交检索：复用 firstcall.social_search（Maigret），只读不落库。"""

from __future__ import annotations

import logging
import re
import urllib.parse
from dataclasses import dataclass
from typing import Any

from hrp.firstcall.social_search import USERNAME_RE
from hrp.firstcall.social_search import SocialSearchError
from hrp.firstcall.social_search import normalize_query
from hrp.firstcall.social_search import search_accounts

from .constants import LOOKUP_EVIDENCE_MAX
from .constants import LOOKUP_LABEL_MAX
from .constants import LOOKUP_PROVIDER_MAX
from .constants import LOOKUP_VALUE_MAX
from .constants import URL_MAX

logger = logging.getLogger(__name__)
MAX_SOCIAL_USERNAMES = 3
RAW_SPLIT_RE = re.compile(r"[,，;；\s]+")
EVIDENCE_MAX = 200
NO_USERNAME_MESSAGE = (
    "社交检索需要英文用户名或邮箱前缀（中文姓名不能直接检索，"
    "请在「候选用户名」里填写，例如 lin.jia 或 linjia-demo）"
)


@dataclass(frozen=True)
class SocialLookupCandidate:
    kind: str
    value: str
    label: str = ""
    source_url: str = ""
    evidence: str = ""
    provider: str = "maigret"


@dataclass
class SocialLookupResult:
    candidates: list[SocialLookupCandidate]
    errors: list[str]


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _parse_raw_usernames(raw_usernames: str) -> tuple[list[str], list[str]]:
    tokens = [
        tok.strip() for tok in RAW_SPLIT_RE.split(raw_usernames or "") if tok.strip()
    ]
    usernames: list[str] = []
    errors: list[str] = []
    for token in tokens:
        try:
            username, _derived = normalize_query(token)
        except SocialSearchError as exc:
            errors.append(f"已忽略不合法的候选用户名「{token[:32]}」：{exc.message}")
            continue
        if username in usernames:
            continue
        if len(usernames) >= MAX_SOCIAL_USERNAMES:
            errors.append(
                f"最多一次检索 {MAX_SOCIAL_USERNAMES} 个候选用户名，多余项已忽略"
            )
            break
        usernames.append(username)
    return usernames, errors


def _derive_from_target(target: Any) -> list[str]:
    derived: list[str] = []
    email = _clean(getattr(target, "email", ""))
    if "@" in email:
        local = email.split("@", 1)[0].split("+", 1)[0].strip()
        if local and USERNAME_RE.match(local):
            derived.append(local)
    github = _clean(getattr(target, "github_url", ""))
    if github:
        path = urllib.parse.urlsplit(github).path.strip("/")
        segment = path.split("/")[0] if path else ""
        if segment and USERNAME_RE.match(segment):
            derived.append(segment)
    linkedin = _clean(getattr(target, "linkedin_url", ""))
    if linkedin:
        path = urllib.parse.urlsplit(linkedin).path
        if "/in/" in path:
            slug = path.split("/in/", 1)[1].strip("/").split("/")[0]
            slug = urllib.parse.unquote(slug)
            if slug and USERNAME_RE.match(slug):
                derived.append(slug)
    usernames: list[str] = []
    for username in derived:
        if username not in usernames:
            usernames.append(username)
    return usernames[:MAX_SOCIAL_USERNAMES]


def derive_usernames(target: Any, raw_usernames: str = "") -> list[str]:
    """解析输入用户名/邮箱前缀；为空时从目标邮箱前缀/GitHub/领英 slug 推导。"""
    usernames, _errors = _parse_raw_usernames(raw_usernames)
    if usernames:
        return usernames
    return _derive_from_target(target)


def _candidate_kind(url: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        return "linkedin"
    if host == "github.com" or host.endswith(".github.com"):
        return "github"
    return "social"


def collect_social_candidates(  # noqa: C901
    target: Any,
    *,
    raw_usernames: str = "",
    search_fn: Any = None,
) -> SocialLookupResult:
    """按用户名调用 Maigret 适配器，结果映射为待核实候选（不写 FirstCall、不落库）。"""
    usernames, errors = _parse_raw_usernames(raw_usernames)
    if not usernames:
        usernames = _derive_from_target(target)
    if not usernames:
        errors.append(NO_USERNAME_MESSAGE)
        return SocialLookupResult(candidates=[], errors=errors)

    search = search_fn if search_fn is not None else search_accounts
    candidates: list[SocialLookupCandidate] = []
    seen: set[tuple[str, str]] = set()
    for username in usernames:
        try:
            result = search(username)
        except SocialSearchError as exc:
            errors.append(f"社交检索失败（{username}）：{exc.message}")
            continue
        except Exception as exc:
            logger.warning("社交检索异常（%s）：%s", username, type(exc).__name__)
            logger.debug("社交检索异常详情", exc_info=True)
            errors.append(f"社交检索失败（{username}）：请稍后重试")
            continue
        if result is None:
            continue
        for item in getattr(result, "candidates", []) or []:
            url = _clean(getattr(item, "url", ""))
            if not url.lower().startswith(("http://", "https://")):
                continue
            if len(url) > URL_MAX:
                continue
            kind = _candidate_kind(url)
            site = _clean(getattr(item, "site", ""))[:LOOKUP_LABEL_MAX] or "社交平台"
            content = _clean(getattr(item, "material_content", ""))
            evidence = (content or "Maigret 公开主页线索，待人工核实")[:EVIDENCE_MAX]
            key = (kind, url)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                SocialLookupCandidate(
                    kind=kind,
                    value=url[:LOOKUP_VALUE_MAX],
                    label=site,
                    source_url=url[:LOOKUP_VALUE_MAX],
                    evidence=evidence[:LOOKUP_EVIDENCE_MAX],
                    provider="maigret"[:LOOKUP_PROVIDER_MAX],
                )
            )
    if not candidates and not errors:
        errors.append(
            "社交检索未发现公开主页候选（可补充英文用户名或调大检索范围后重试）"
        )
    return SocialLookupResult(candidates=candidates, errors=errors)
