# ruff: noqa: RUF001, RUF002
"""JD 确定性特征抽取、多查询构造与服务端规则匹配分。"""

from __future__ import annotations

import re
from typing import Any

from .constants import CITY_NAMES
from .constants import DOMAIN_KEYWORDS
from .constants import EDUCATION_LEVELS
from .constants import MAX_SEARCH_QUERIES

ASCII_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#.]{1,}")
QUOTED_RE = re.compile(r"[「“\"]([^」”\"]{2,20})[」”\"]")
YEARS_RE = re.compile(r"(\d{1,2})\s*(?:[-~—至到]\s*\d{1,2})?\s*年")
ASCII_STOPWORDS = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "you", "are", "our"}
)
MIN_ASCII_TOKEN_LEN = 2
PAIR_KEYWORDS = 2
TRIO_KEYWORDS = 3


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def _matched_keywords(text: str) -> list[str]:
    return [keyword for keyword in DOMAIN_KEYWORDS if keyword in text]


def _ascii_tokens(text: str) -> list[str]:
    tokens = [
        match.group(0).strip(".").lower() for match in ASCII_TOKEN_RE.finditer(text)
    ]
    return _dedupe(
        [
            t
            for t in tokens
            if len(t) >= MIN_ASCII_TOKEN_LEN and t not in ASCII_STOPWORDS
        ]
    )


def _title_terms(title: str) -> list[str]:
    hits = _matched_keywords(title)
    hits.extend(_ascii_tokens(title))
    return _dedupe(hits)


def _phrases(title: str, description: str, domain_hits: list[str]) -> list[str]:
    phrases = [
        match.group(1).strip()
        for match in QUOTED_RE.finditer(f"{title}\n{description}")
    ]
    limit = min(len(domain_hits), 4)
    phrases.extend(
        f"{domain_hits[index]} {domain_hits[offset]}"
        for index in range(limit)
        for offset in range(index + 1, limit)
    )
    if not phrases and domain_hits:
        phrases.append(domain_hits[0])
    return _dedupe(phrases)[:4]


def _seniority(title: str) -> str:
    if any(word in title for word in ("总监", "负责人", "主管", "经理", "合伙人")):
        return "lead"
    if any(word in title for word in ("高级", "资深", "专家", "架构师")):
        return "senior"
    if any(word in title for word in ("初级", "助理", "实习", "应届")):
        return "junior"
    return "mid"


def _years(description: str, experience: str) -> int:
    for text in (experience, description):
        match = YEARS_RE.search(text or "")
        if match:
            return int(match.group(1))
    return 0


def _education(description: str, education: str) -> str:
    combined = f"{education}\n{description}"
    for level in EDUCATION_LEVELS:
        if level in combined:
            return level
    return ""


def _city(city: str, title: str, description: str) -> str:
    raw = (city or "").strip()
    if raw:
        for name in CITY_NAMES:
            if name in raw:
                return name
        return raw
    combined = f"{title}\n{description}"
    for name in CITY_NAMES:
        if name in combined:
            return name
    return ""


def extract_features(
    *,
    title: str,
    description: str,
    city: str = "",
    education: str = "",
    experience: str = "",
) -> dict[str, Any]:
    """确定性抽取 JD 特征（无模型、可重复）。"""
    title_text = (title or "").strip()
    desc_text = (description or "").strip()
    combined = f"{title_text}\n{desc_text}"
    domain_hits = _dedupe(_matched_keywords(combined))
    keywords = _dedupe([*domain_hits, *_ascii_tokens(combined)])
    title_terms = _title_terms(title_text)
    return {
        "title": title_text,
        "title_terms": title_terms,
        "keywords": keywords,
        "phrases": _phrases(title_text, desc_text, domain_hits),
        "seniority": _seniority(title_text),
        "years": _years(desc_text, experience),
        "education": _education(desc_text, education),
        "city": _city(city, title_text, desc_text),
    }


def build_search_queries(
    features: dict[str, Any], *, city: str = "", title: str = ""
) -> list[str]:
    """按 JD 特征构造 ≤4 条确定性查询（含城市与职位）。"""
    city_text = (city or features.get("city") or "").strip()
    title_text = (title or features.get("title") or "").strip()
    keywords = list(features.get("keywords") or [])
    extra = [kw for kw in keywords if kw not in title_text.lower()]
    kw_pool = extra or keywords
    candidates: list[str] = []
    if city_text or title_text:
        candidates.append(f"{city_text} {title_text} 招聘".strip())
    if title_text:
        candidates.append(
            f"{title_text} {kw_pool[0]}".strip() if kw_pool else f"{title_text} 招聘"
        )
    if city_text and len(kw_pool) >= PAIR_KEYWORDS:
        candidates.append(f"{city_text} {kw_pool[0]} {kw_pool[1]}")
    elif kw_pool:
        candidates.append(f"{kw_pool[0]} {kw_pool[1] if len(kw_pool) > 1 else '招聘'}")
    if title_text:
        third = (
            kw_pool[2]
            if len(kw_pool) >= TRIO_KEYWORDS
            else (kw_pool[0] if kw_pool else "")
        )
        candidates.append(f"{title_text} {third} 公司".strip())
    queries = _dedupe([re.sub(r"\s+", " ", q).strip() for q in candidates if q.strip()])
    if not queries:
        queries = ["猎头职位 招聘"]
    return queries[:MAX_SEARCH_QUERIES]


def _hit_texts(company: str, evidence_texts: list[str]) -> str:
    return "\n".join([company, *evidence_texts])


def _score_company(
    company_text: str, evidence_joined: str
) -> tuple[int, list[str], list[str]]:
    if company_text and company_text.replace(
        " ", ""
    ).lower() in evidence_joined.replace(" ", ""):
        return 0, [f"公司名称出现在搜索结果：{company_text}"], []
    return 0, [], [f"搜索结果正文未见公司名称：{company_text}"]


def _score_title_terms(
    features: dict[str, Any], lower: str
) -> tuple[int, list[str], list[str]]:
    title_terms = list(features.get("title_terms") or [])
    if not title_terms:
        return 0, [], []
    hits = [term for term in title_terms if term.lower() in lower]
    missing = [term for term in title_terms if term not in hits]
    matched = [f"命中职位词：{'、'.join(hits[:6])}"] if hits else []
    mismatched = [f"未覆盖职位词：{'、'.join(missing[:6])}"] if missing else []
    return round(30 * len(hits) / len(title_terms)), matched, mismatched


def _score_title_full(
    features: dict[str, Any], lower: str
) -> tuple[int, list[str], list[str]]:
    title_text = str(features.get("title") or "").strip()
    if title_text and title_text.lower() in lower:
        return 15, [f"命中职位全称：{title_text}"], []
    return 0, [], []


def _score_city(
    features: dict[str, Any], joined: str
) -> tuple[int, list[str], list[str]]:
    city = str(features.get("city") or "").strip()
    if not city:
        return 0, [], []
    if city in joined:
        return 10, [f"城市匹配：{city}"], []
    return 0, [], [f"未见城市：{city}"]


def _score_keywords(
    features: dict[str, Any], lower: str
) -> tuple[int, list[str], list[str]]:
    keywords = list(features.get("keywords") or [])
    if not keywords:
        return 0, [], []
    hits = [kw for kw in keywords if kw.lower() in lower]
    missing = [kw for kw in keywords if kw not in hits]
    matched = [f"覆盖关键词：{'、'.join(hits[:8])}"] if hits else []
    mismatched = [f"未覆盖关键词：{'、'.join(missing[:6])}"] if missing else []
    return round(30 * min(len(hits), 6) / 6), matched, mismatched


def _score_phrases(
    features: dict[str, Any], lower: str
) -> tuple[int, list[str], list[str]]:
    phrases = list(features.get("phrases") or [])
    hits = [phrase for phrase in phrases if phrase.lower() in lower]
    if hits:
        return 10, [f"命中短语：{hits[0]}"], []
    return 0, [], []


def _score_education(
    features: dict[str, Any], joined: str
) -> tuple[int, list[str], list[str]]:
    education = str(features.get("education") or "").strip()
    if not education:
        return 0, [], []
    if education in joined:
        return 3, [f"学历要求匹配：{education}"], []
    return 0, [], [f"未见学历要求：{education}"]


def _score_years(
    features: dict[str, Any], joined: str
) -> tuple[int, list[str], list[str]]:
    years = int(features.get("years") or 0)
    if not years:
        return 0, [], []
    if f"{years}" in joined:
        return 2, [f"年限提及：{years} 年"], []
    return 0, [], [f"未见年限要求：{years} 年"]


def score_candidate(
    features: dict[str, Any], company: str, evidence_texts: list[str]
) -> tuple[int, list[str], list[str]]:
    """服务端确定性规则分（0–100）+ 命中点/存疑点；不采用模型给的分值。"""
    company_text = (company or "").strip()
    joined = _hit_texts(company_text, evidence_texts)
    lower = joined.lower()
    evidence_joined = "\n".join(evidence_texts).lower()
    parts = [
        _score_company(company_text, evidence_joined),
        _score_title_terms(features, lower),
        _score_title_full(features, lower),
        _score_city(features, joined),
        _score_keywords(features, lower),
        _score_phrases(features, lower),
        _score_education(features, joined),
        _score_years(features, joined),
    ]
    score = sum(part[0] for part in parts)
    matched = [point for part in parts for point in part[1]]
    mismatched = [point for part in parts for point in part[2]]
    return max(0, min(100, score)), matched, mismatched
