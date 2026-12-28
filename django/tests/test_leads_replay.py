# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import json
from pathlib import Path

from hrp.leads.features import extract_features
from hrp.leads.replay import compare_with_stored
from hrp.leads.replay import evaluate_candidates
from hrp.leads.replay import replay_snapshot
from hrp.leads.replay import summarize_metrics

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "hrp"
    / "leads"
    / "fixtures"
    / "search_results.json"
)


def _snapshot(*, with_features: bool = True) -> dict:
    rows = json.loads(FIXTURE.read_text(encoding="utf-8"))["results"]
    lead = {
        "title": "量化研究员（猎头发布）",
        "city": "上海",
        "education": "硕士",
        "experience": "3-5年",
        "description": (
            "负责期货、期权量化策略研究与交易模型开发，熟悉 Python 与数据分析，"
            "硕士优先，3 年以上经验。"
        ),
    }
    snapshot = {
        "node": "lead_match",
        "lead": lead,
        "queries": ["上海 量化研究员 招聘"],
        "results": rows[:2],
    }
    if with_features:
        snapshot["features"] = extract_features(
            title=lead["title"],
            description=lead["description"],
            city=lead["city"],
            education=lead["education"],
            experience=lead["experience"],
        )
    return snapshot


def test_replay_snapshot_reproduces_stored_ranking_and_scores() -> None:
    ranked = replay_snapshot(_snapshot())
    assert [item["company"] for item in ranked] == [
        "沪东期货有限公司",
        "申江期货股份有限公司",
    ]
    assert [item["rank"] for item in ranked] == [1, 2]
    assert ranked[0]["score"] > ranked[1]["score"]
    stored = [
        {"rank": item["rank"], "company": item["company"], "score": item["score"]}
        for item in ranked
    ]
    assert compare_with_stored(stored, ranked) is True
    stored[0]["score"] = 0
    assert compare_with_stored(stored, ranked) is False


def test_replay_snapshot_recomputes_features_and_merges_normalized_company() -> None:
    snapshot = _snapshot(with_features=False)
    assert "features" not in snapshot
    ranked = replay_snapshot(snapshot)
    assert [item["company"] for item in ranked] == [
        "沪东期货有限公司",
        "申江期货股份有限公司",
    ]

    merged = {
        "lead": {"title": "量化研究员", "description": "负责期货量化策略"},
        "results": [
            {
                "company": "甲量化有限公司",
                "title": "甲量化有限公司 招聘 量化研究员",
                "url": "https://example.com/a1",
                "snippet": "期货 量化",
                "content": "",
            },
            {
                "company": " 甲量化有限公司 ",
                "title": "甲量化有限公司 招聘 量化研究员 2",
                "url": "https://example.com/a2",
                "snippet": "期货 策略",
                "content": "",
            },
            {"company": "", "title": "无公司名结果", "url": "https://example.com/x"},
        ],
    }
    items = replay_snapshot(merged)
    assert len(items) == 1
    assert items[0]["evidence_urls"] == [
        "https://example.com/a1",
        "https://example.com/a2",
    ]
    assert replay_snapshot(None) == []


def test_evaluate_and_summarize_metrics() -> None:
    ranked = [
        {"rank": 1, "company": "A 公司"},
        {"rank": 2, "company": "B 公司"},
    ]
    hit = evaluate_candidates(ranked, "A 公司")
    assert hit["truth_rank"] == 1
    assert hit["top1_hit"] is True
    assert hit["top3_hit"] is True
    assert hit["reciprocal_rank"] == 1.0
    assert hit["top1_false_positive"] is False
    assert hit["candidate_false_positive_count"] == 1
    assert hit["candidate_total"] == 2

    miss = evaluate_candidates(ranked, "B 公司")
    assert miss["truth_rank"] == 2
    assert miss["top1_hit"] is False
    assert miss["top3_hit"] is True
    assert miss["reciprocal_rank"] == 0.5
    assert miss["top1_false_positive"] is True

    empty = evaluate_candidates([], "A 公司")
    assert empty["truth_rank"] is None
    assert empty["top1_hit"] is False
    assert empty["reciprocal_rank"] == 0.0
    assert empty["top1_false_positive"] is False

    summary = summarize_metrics([hit, miss, empty])
    assert summary["n"] == 3
    assert summary["top1_recall"] == round(1 / 3, 4)
    assert summary["top3_recall"] == round(2 / 3, 4)
    assert summary["mrr"] == round((1 + 0.5 + 0) / 3, 4)
    assert summary["predicted_runs"] == 2
    assert summary["no_candidate_runs"] == 1
    assert summary["top1_false_positive_rate"] == 0.5
    assert summary["candidate_false_positive_rate"] == 0.5

    empty_summary = summarize_metrics([])
    assert empty_summary["n"] == 0
    assert empty_summary["top1_recall"] is None
    assert empty_summary["mrr"] is None
    assert empty_summary["top1_false_positive_rate"] is None
