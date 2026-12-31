# ruff: noqa: RUF002
"""LeadMatchRun.input_snapshot 的离线回放与基线指标（不调用搜索/LLM/网络）。"""

from __future__ import annotations

import re
from typing import Any

from .constants import MAX_CANDIDATES
from .features import extract_features
from .features import score_candidate

WS_RE = re.compile(r"\s+")
TOP3_CUTOFF = 3


def norm_company(value: Any) -> str:
    """公司名归一化：去空白 + 小写（与 alignment 的公司去重口径一致）。"""
    return WS_RE.sub("", str(value or "")).lower()


def _result_text(result: dict[str, Any]) -> str:
    return " ".join(
        str(result.get(key) or "") for key in ("title", "snippet", "content", "company")
    )


def _snapshot_features(snapshot: dict[str, Any]) -> dict[str, Any]:
    features = snapshot.get("features")
    if isinstance(features, dict) and features:
        return features
    raw_lead = snapshot.get("lead")
    lead: dict[str, Any] = raw_lead if isinstance(raw_lead, dict) else {}
    return extract_features(
        title=str(lead.get("title") or ""),
        description=str(lead.get("description") or ""),
        city=str(lead.get("city") or ""),
        education=str(lead.get("education") or ""),
        experience=str(lead.get("experience") or ""),
    )


def replay_snapshot(
    snapshot: Any, *, max_candidates: int = MAX_CANDIDATES
) -> list[dict[str, Any]]:
    """从 input_snapshot 确定性重放候选排序。

    - 结果公司来自 ``results[*].company``（空公司名忽略），按归一化公司名合并证据；
    - 证据文本与 alignment 同口径拼接 title/snippet/content/company；
    - 分值只用服务端 ``score_candidate``（不采用模型分值），
      排序同 alignment 的规则分降序。
    """
    if not isinstance(snapshot, dict):
        return []
    features = _snapshot_features(snapshot)
    results = snapshot.get("results")
    groups: dict[str, dict[str, Any]] = {}
    for result in results if isinstance(results, list) else []:
        if not isinstance(result, dict):
            continue
        company = str(result.get("company") or "").strip()
        if not company:
            continue
        key = norm_company(company)
        entry = groups.setdefault(key, {"company": company, "texts": [], "urls": []})
        entry["texts"].append(_result_text(result))
        url = str(result.get("url") or "").strip()
        if url and url not in entry["urls"]:
            entry["urls"].append(url)

    candidates: list[dict[str, Any]] = []
    for entry in groups.values():
        score, matched, mismatched = score_candidate(
            features, entry["company"], entry["texts"]
        )
        candidates.append(
            {
                "company": entry["company"],
                "score": score,
                "matched_points": matched,
                "mismatched_points": mismatched,
                "evidence_urls": entry["urls"],
            }
        )
    candidates.sort(key=lambda item: (-int(item["score"]), item["company"]))
    ranked = candidates[: max(0, max_candidates)]
    for index, item in enumerate(ranked, start=1):
        item["rank"] = index
    return ranked


def truth_rank(candidates: list[dict[str, Any]], truth_company: str) -> int | None:
    target = norm_company(truth_company)
    if not target:
        return None
    for item in candidates:
        if norm_company(item.get("company")) == target:
            rank = int(item.get("rank") or 0)
            return rank or None
    return None


def evaluate_candidates(
    candidates: list[dict[str, Any]], truth_company: str
) -> dict[str, Any]:
    """单个已标注 run 的召回/误报指标。"""
    rank = truth_rank(candidates, truth_company)
    top1 = str(candidates[0].get("company") or "") if candidates else ""
    top1_hit = rank == 1
    target = norm_company(truth_company)
    false_positives = sum(
        1 for item in candidates if norm_company(item.get("company")) != target
    )
    return {
        "truth_rank": rank,
        "top1_hit": top1_hit,
        "top3_hit": bool(rank is not None and rank <= TOP3_CUTOFF),
        "reciprocal_rank": round(1.0 / rank, 6) if rank else 0.0,
        "top1_candidate": top1,
        "top1_false_positive": bool(top1 and not top1_hit),
        "candidate_false_positive_count": false_positives,
        "candidate_total": len(candidates),
    }


def summarize_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总已标注样本的指标；无样本时返回 None 指标。"""
    total = len(rows)
    predicted = sum(1 for row in rows if row.get("top1_candidate"))
    candidate_total = sum(int(row.get("candidate_total") or 0) for row in rows)
    candidate_fp = sum(
        int(row.get("candidate_false_positive_count") or 0) for row in rows
    )

    def _rate(key: str) -> float | None:
        if not total:
            return None
        hits = sum(1 for row in rows if row.get(key))
        return round(hits / total, 4)

    top1_fp_rate: float | None = None
    if predicted:
        top1_fp_rate = round(
            sum(1 for row in rows if row.get("top1_false_positive")) / predicted, 4
        )
    candidate_fp_rate: float | None = None
    if candidate_total:
        candidate_fp_rate = round(candidate_fp / candidate_total, 4)
    mrr: float | None = None
    if total:
        mrr = round(
            sum(float(row.get("reciprocal_rank") or 0.0) for row in rows) / total, 4
        )
    return {
        "n": total,
        "top1_recall": _rate("top1_hit"),
        "top3_recall": _rate("top3_hit"),
        "mrr": mrr,
        "top1_false_positive_rate": top1_fp_rate,
        "candidate_false_positive_rate": candidate_fp_rate,
        "predicted_runs": predicted,
        "no_candidate_runs": total - predicted,
    }


def _stored_signature(items: list[dict[str, Any]]) -> list[tuple[int, str, int]]:
    ordered = sorted(
        items,
        key=lambda item: (
            int(item.get("rank") or 0),
            str(item.get("company") or ""),
        ),
    )
    return [
        (
            int(item.get("rank") or 0),
            str(item.get("company") or ""),
            int(item.get("score") or 0),
        )
        for item in ordered
    ]


def compare_with_stored(
    stored: list[dict[str, Any]], replayed: list[dict[str, Any]]
) -> bool:
    """对照回放结果与库存候选的名次/公司/分数是否完全一致。"""
    return _stored_signature(stored) == _stored_signature(replayed)
