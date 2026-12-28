# ruff: noqa: RUF001, PLR2004
from __future__ import annotations

import importlib.util
import json
from functools import lru_cache
from pathlib import Path

import pytest

from hrp.leads.features import extract_features
from hrp.leads.replay import compare_with_stored
from hrp.leads.replay import evaluate_candidates
from hrp.leads.replay import replay_snapshot
from hrp.leads.replay import summarize_metrics

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "hrp"
    / "leads"
    / "fixtures"
    / "search_results.json"
)
REPLAY_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "hrp"
    / "leads"
    / "fixtures"
    / "replay_labeled_cases.json"
)
REPLAY_SCRIPT = ROOT / "scripts" / "replay_lead_match.py"
EXPECTED_BASELINE = {
    "n": 30,
    "top1_recall": 0.5667,
    "top3_recall": 0.8,
    "mrr": 0.6817,
    "top1_false_positive_rate": 0.3704,
    "candidate_false_positive_rate": 0.6905,
    "predicted_runs": 27,
    "no_candidate_runs": 3,
}


@lru_cache(maxsize=1)
def _replay_script():
    spec = importlib.util.spec_from_file_location("replay_lead_match", REPLAY_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def test_labeled_replay_fixture_shape() -> None:
    raw = json.loads(REPLAY_FIXTURE.read_text(encoding="utf-8"))
    cases = raw["cases"]
    assert raw["case_count"] == len(cases)
    assert 20 <= len(cases) <= 50
    assert "合成" in raw["description"]
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    for case in cases:
        assert case["truth_company"].strip()
        assert isinstance(case["snapshot"]["results"], list)
        assert case["group"] in {
            "easy",
            "medium",
            "hard",
            "very_hard",
            "no_candidate",
        }
    demo = next(case for case in cases if case["id"] == "S01")
    assert demo["truth_company"] == "沪东期货有限公司"
    assert [item["company"] for item in demo["snapshot"]["results"]] == [
        "沪东期货有限公司",
        "申江期货股份有限公司",
    ]


def test_labeled_replay_fixture_features_match_current_extractor() -> None:
    raw = json.loads(REPLAY_FIXTURE.read_text(encoding="utf-8"))
    missing: list[str] = []
    for case in raw["cases"]:
        snapshot = case["snapshot"]
        lead = snapshot["lead"]
        expected = extract_features(
            title=lead.get("title", ""),
            description=lead.get("description", ""),
            city=lead.get("city", ""),
            education=lead.get("education", ""),
            experience=lead.get("experience", ""),
        )
        if "features" not in snapshot:
            missing.append(case["id"])
        else:
            assert snapshot["features"] == expected
    assert missing == ["S15", "S16"]


def test_labeled_replay_fixture_baseline_is_stable() -> None:
    script = _replay_script()
    report = script.build_report([], dedupe=False, fixtures=[REPLAY_FIXTURE])
    assert report["labeled_runs"] == 30
    assert report["unlabeled_runs"] == 0
    assert report["fixtures"] == [str(REPLAY_FIXTURE)]
    assert report["replay_consistency"] == {"checked": 0, "matched": 0}
    assert report["metrics"] == EXPECTED_BASELINE

    cases = report["cases"]
    assert sum(1 for case in cases if case["top1_hit"]) == 17
    assert sum(1 for case in cases if case["top3_hit"]) == 24
    assert sum(1 for case in cases if case["top1_candidate"]) == 27
    assert sum(1 for case in cases if case["top1_false_positive"]) == 10
    assert sum(case["candidate_false_positive_count"] for case in cases) == 58
    assert sum(case["candidate_total"] for case in cases) == 84

    groups = report["group_metrics"]
    assert set(groups) == {"easy", "medium", "hard", "very_hard", "no_candidate"}
    assert groups["easy"]["top1_recall"] == 1.0
    assert groups["medium"]["top1_recall"] == 0.8333
    assert groups["hard"]["top3_recall"] == 1.0
    assert groups["very_hard"]["mrr"] == 0.15
    assert groups["no_candidate"]["top1_false_positive_rate"] is None
    assert groups["no_candidate"]["no_candidate_runs"] == 3

    text = script.format_text(report)
    assert "Top1 召回率：56.7%" in text
    assert "Top3 召回率：80.0%" in text
    assert "MRR：0.6817" in text
    assert "Top1 误报率：37.0%" in text
    assert "分组指标：" in text


def test_labeled_replay_fixture_dedupe_skips_duplicate_cases() -> None:
    script = _replay_script()
    report = script.build_report(
        [], dedupe=True, fixtures=[REPLAY_FIXTURE, REPLAY_FIXTURE]
    )
    assert report["runs_scanned"] == 60
    assert report["duplicate_runs_skipped"] == 30
    assert report["labeled_runs"] == 30
    assert report["metrics"] == EXPECTED_BASELINE


def test_replay_cli_accepts_fixture_and_outputs_json(capsys) -> None:
    script = _replay_script()
    assert script.main(["--fixture", str(REPLAY_FIXTURE), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["labeled_runs"] == 30
    assert payload["metrics"] == EXPECTED_BASELINE


def test_fixture_validation_errors(tmp_path) -> None:
    script = _replay_script()
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "id": "bad-1",
                        "truth_company": "",
                        "snapshot": {"results": []},
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit, match="truth_company"):
        script.load_fixture(bad)
    with pytest.raises(SystemExit, match="读取夹具失败"):
        script.load_fixture(tmp_path / "missing.json")
