# ruff: noqa: RUF001, RUF002
"""LLM 候选雇主的服务端强制对齐（信任边界）。

- 公司名必须（归一化后）出现在本次搜索结果文本中，否则丢弃；
- 证据 URL 必须属于本次搜索结果白名单，否则丢弃；无有效证据的候选丢弃；
- 置信度仅允许 高/中/低（或 high/medium/low），非法降级为 low；
- 分值/命中点/存疑点由服务端按证据文本重算，不采用模型分值；
- 候选状态初始恒为 pending，模型无法自动确认线索。
"""

from __future__ import annotations

import re
from typing import Any

from hrp.integrations.llm import ModelOutputError

from .constants import CONFIDENCE_ALIASES
from .constants import MAX_CANDIDATES
from .features import score_candidate

WS_RE = re.compile(r"\s+")
RESULT_ID_RE = re.compile(r"^(?:R|r)?(\d{1,3})$")
CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}


def _norm(value: Any) -> str:
    return WS_RE.sub("", str(value or "")).lower()


def _text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_result(result: dict[str, Any]) -> dict[str, str]:
    return {
        "title": _text(result.get("title")),
        "url": _text(result.get("url")),
        "snippet": _text(result.get("snippet")),
        "content": _text(result.get("content")),
        "company": _text(result.get("company")),
    }


def _confidence(value: Any) -> str:
    raw = _text(value)
    return CONFIDENCE_ALIASES.get(raw) or CONFIDENCE_ALIASES.get(raw.lower()) or "low"


def _evidence_item_url(item: Any) -> str:
    if isinstance(item, dict):
        return _text(item.get("url"))
    if isinstance(item, str):
        return _text(item)
    return ""


def _resolve_result_ref(
    text: str, allowed: set[str], results: list[dict[str, str]]
) -> str:
    if text in allowed:
        return text
    match = RESULT_ID_RE.match(text)
    if not match:
        return ""
    index = int(match.group(1)) - 1
    if 0 <= index < len(results):
        return results[index]["url"]
    return ""


def _dedupe_urls(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def _evidence_urls(
    candidate: dict[str, Any], results: list[dict[str, str]]
) -> list[str]:
    allowed = {result["url"] for result in results if result["url"]}
    urls: list[str] = []
    raw_evidence = candidate.get("evidence")
    if isinstance(raw_evidence, list):
        for item in raw_evidence:
            url = _evidence_item_url(item)
            if url in allowed:
                urls.append(url)
    raw_ids = candidate.get("result_ids")
    if isinstance(raw_ids, list):
        for item in raw_ids:
            url = _resolve_result_ref(_text(item), allowed, results)
            if url:
                urls.append(url)
    return _dedupe_urls(urls)


def _build_evidence(
    urls: list[str], by_url: dict[str, dict[str, str]]
) -> tuple[list[dict[str, str]], list[str]]:
    evidence: list[dict[str, str]] = []
    evidence_texts: list[str] = []
    for url in urls:
        source = by_url[url]
        evidence.append(
            {
                "title": source["title"],
                "url": source["url"],
                "snippet": source["snippet"],
            }
        )
        evidence_texts.append(
            " ".join(
                [
                    source["title"],
                    source["snippet"],
                    source["content"],
                    source["company"],
                ]
            )
        )
    return evidence, evidence_texts


def _align_one(
    candidate: Any,
    *,
    pooled_norm: str,
    results: list[dict[str, str]],
    by_url: dict[str, dict[str, str]],
    features: dict[str, Any],
) -> dict[str, Any] | None:
    if not isinstance(candidate, dict):
        return None
    company = _text(candidate.get("company"))[:200]
    if not company or _norm(company) not in pooled_norm:
        return None
    urls = _evidence_urls(candidate, results)
    if not urls:
        return None
    evidence, evidence_texts = _build_evidence(urls, by_url)
    score, matched_points, mismatched_points = score_candidate(
        features, company, evidence_texts
    )
    return {
        "company": company,
        "confidence": _confidence(candidate.get("confidence")),
        "score": score,
        "matched_points": matched_points,
        "mismatched_points": mismatched_points,
        "evidence": evidence,
        "status": "pending",
    }


def align_llm_candidates(
    raw: Any, search_results: list[dict[str, Any]], features: dict[str, Any]
) -> list[dict[str, Any]]:
    """把模型原始输出对齐为可落库的候选列表；结构非法抛 ``ModelOutputError``。"""
    if not isinstance(raw, dict) or not isinstance(raw.get("candidates"), list):
        msg = "模型返回的候选雇主结构不合法（需 candidates 列表）"
        raise ModelOutputError(msg)
    results = [_normalize_result(r) for r in search_results if isinstance(r, dict)]
    pooled_text = "\n".join(
        " ".join([r["title"], r["snippet"], r["content"], r["company"]])
        for r in results
    )
    pooled_norm = _norm(pooled_text)
    by_url = {r["url"]: r for r in results if r["url"]}
    if not pooled_norm.strip():
        return []

    best: dict[str, dict[str, Any]] = {}
    for candidate in raw["candidates"]:
        item = _align_one(
            candidate,
            pooled_norm=pooled_norm,
            results=results,
            by_url=by_url,
            features=features,
        )
        if item is None:
            continue
        key = _norm(item["company"])
        existing = best.get(key)
        if existing is None or _sort_key(item) < _sort_key(existing):
            best[key] = item

    ordered = sorted(best.values(), key=_sort_key)[:MAX_CANDIDATES]
    for index, item in enumerate(ordered, start=1):
        item["rank"] = index
    return ordered


def _sort_key(item: dict[str, Any]) -> tuple[int, int, str]:
    return (
        -int(item.get("score") or 0),
        CONFIDENCE_ORDER.get(str(item.get("confidence")), 3),
        str(item.get("company") or ""),
    )
