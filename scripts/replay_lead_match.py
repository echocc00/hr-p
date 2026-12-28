# ruff: noqa: INP001, RUF001, RUF002
"""离线回放 LeadMatchRun.input_snapshot 并输出 Top1/Top3 召回率、MRR 与误报率基线。

不调用搜索、LLM 或网络；只读 SQLite（mode=ro）与本地夹具 JSON。每个 run：
  input_snapshot.features + input_snapshot.results[*].company/证据文本
  → 复用 hrp.leads.replay.replay_snapshot（score_candidate 确定性重算）
  → 按规则分排序；对照库存 EmployerCandidate（一致性诊断）
  → 若线索有 confirmed_company（或已确认候选）作为真值，则计入指标。

指标定义：
  - top1_recall / top3_recall：确认雇主在回放排序第 1 / 前 3 的已标注样本占比；
  - mrr：确认雇主在回放排序中的 reciprocal rank 均值（未出现计 0）；
  - top1_false_positive_rate：在输出过候选的已标注样本中，Top1 不是确认雇主的比例；
  - candidate_false_positive_rate：全部回放候选中，非确认雇主候选的占比；
  - no_candidate_runs：无候选的已标注样本数（不计入 Top1 误报分母，
    但计入召回/MRR 分母）。

已标注样本来源：
  - `--db`：库存 LeadMatchRun（线索有 confirmed_company 或 confirmed 候选才计入）；
  - `--fixture`：仓库内已标注回放夹具（合成/脱敏样本，不代表真实世界准确率）。

用法（在仓库根目录或 django/ 均可）：
  cd django && uv run python ../scripts/replay_lead_match.py --json
  cd django && uv run python ../scripts/replay_lead_match.py \
    --db db.sqlite3 --db /tmp/leads_wt.J30txg/db.sqlite3 --dedupe
  cd django && uv run python ../scripts/replay_lead_match.py \
    --fixture hrp/leads/fixtures/replay_labeled_cases.json --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any
from typing import NoReturn

_ROOT = Path(__file__).resolve().parents[1]
_DJANGO_ROOT = _ROOT / "django"
if str(_DJANGO_ROOT) not in sys.path:
    sys.path.insert(0, str(_DJANGO_ROOT))

from hrp.leads.replay import compare_with_stored  # noqa: E402
from hrp.leads.replay import evaluate_candidates  # noqa: E402
from hrp.leads.replay import norm_company  # noqa: E402
from hrp.leads.replay import replay_snapshot  # noqa: E402
from hrp.leads.replay import summarize_metrics  # noqa: E402

DEFAULT_DB = _DJANGO_ROOT / "db.sqlite3"


def _fail(message: str) -> NoReturn:
    raise SystemExit(message)


def _connect_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def load_runs(path: Path) -> list[dict[str, Any]]:
    con = _connect_readonly(path)
    con.row_factory = sqlite3.Row
    try:
        run_rows = con.execute(
            """
            SELECT r.id AS run_id, r.lead_id AS lead_id, r.version AS version,
                   r.input_snapshot AS input_snapshot, l.title AS title,
                   l.status AS status, l.confirmed_company AS confirmed_company
            FROM leads_leadmatchrun r
            LEFT JOIN leads_leadpost l ON l.id = r.lead_id
            ORDER BY r.id
            """
        ).fetchall()
        cand_rows = con.execute(
            """
            SELECT run_id, company, score, rank, status
            FROM leads_employercandidate
            ORDER BY run_id, rank, id
            """
        ).fetchall()
    except sqlite3.Error as exc:
        msg = f"读取数据库失败（{path}）：{exc}"
        raise SystemExit(msg) from exc
    finally:
        con.close()

    by_run: dict[int, list[dict[str, Any]]] = {}
    for row in cand_rows:
        by_run.setdefault(int(row["run_id"]), []).append(
            {
                "company": row["company"],
                "score": row["score"],
                "rank": row["rank"],
                "status": row["status"],
            }
        )

    runs: list[dict[str, Any]] = []
    for row in run_rows:
        snapshot = row["input_snapshot"]
        if isinstance(snapshot, (str, bytes)):
            try:
                snapshot = json.loads(snapshot)
            except TypeError, ValueError:
                snapshot = {}
        if not isinstance(snapshot, dict):
            snapshot = {}
        candidates = by_run.get(int(row["run_id"]), [])
        truth = str(row["confirmed_company"] or "").strip()
        if not truth:
            confirmed = [
                str(item["company"] or "").strip()
                for item in candidates
                if item["status"] == "confirmed"
            ]
            truth = next((name for name in confirmed if name), "")
        runs.append(
            {
                "db": str(path),
                "origin": "db",
                "run_id": int(row["run_id"]),
                "lead_id": int(row["lead_id"]) if row["lead_id"] is not None else None,
                "version": int(row["version"] or 0),
                "title": str(row["title"] or ""),
                "status": str(row["status"] or ""),
                "truth_company": truth,
                "snapshot": snapshot,
                "stored_candidates": candidates,
                "group": "",
                "note": "",
            }
        )
    return runs


def load_fixture(path: Path) -> list[dict[str, Any]]:
    """读取已标注回放夹具（合成/脱敏样本），校验最小字段并转为 run 列表。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        msg = f"读取夹具失败（{path}）：{exc}"
        raise SystemExit(msg) from exc
    if not isinstance(raw, dict):
        _fail(f"读取夹具失败（{path}）：顶层必须是对象")
    cases = raw.get("cases")
    if not isinstance(cases, list) or not cases:
        _fail(f"读取夹具失败（{path}）：cases 必须是非空数组")

    runs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            _fail(f"读取夹具失败（{path}）：第 {index} 条样本必须是对象")
        case_id = str(case.get("id") or f"fx-{index:02d}").strip()
        if not case_id or case_id in seen_ids:
            _fail(f"读取夹具失败（{path}）：样本 id 缺失或重复（{case_id!r}）")
        seen_ids.add(case_id)
        truth = str(case.get("truth_company") or "").strip()
        if not truth:
            _fail(f"读取夹具失败（{path}）：样本 {case_id} 缺 truth_company")
        snapshot = case.get("snapshot")
        if not isinstance(snapshot, dict):
            _fail(f"读取夹具失败（{path}）：样本 {case_id} 的 snapshot 必须是对象")
        if not isinstance(snapshot.get("results"), list):
            _fail(
                f"读取夹具失败（{path}）：样本 {case_id} 的 snapshot.results 必须是数组"
            )
        lead = snapshot.get("lead") if isinstance(snapshot.get("lead"), dict) else {}
        runs.append(
            {
                "db": f"fixture:{path}",
                "origin": "fixture",
                "run_id": case_id,
                "lead_id": None,
                "version": 0,
                "title": str(case.get("title") or lead.get("title") or "").strip(),
                "status": "labeled",
                "truth_company": truth,
                "snapshot": snapshot,
                "stored_candidates": [],
                "group": str(case.get("group") or "").strip(),
                "note": str(case.get("note") or "").strip(),
            }
        )
    return runs


def _dedupe_key(run: dict[str, Any]) -> tuple[str, str]:
    canonical = json.dumps(
        run["snapshot"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return digest, norm_company(run["truth_company"])


def _compact_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "rank": int(item.get("rank") or 0),
            "company": str(item.get("company") or ""),
            "score": int(item.get("score") or 0),
        }
        for item in items
    ]


def _dedupe_runs(
    scanned: list[dict[str, Any]], *, dedupe: bool
) -> tuple[list[dict[str, Any]], int]:
    if not dedupe:
        return scanned, 0
    kept: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    skipped = 0
    for run in scanned:
        key = _dedupe_key(run)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        kept.append(run)
    return kept, skipped


def _base_case(
    run: dict[str, Any],
    stored: list[dict[str, Any]],
    replayed: list[dict[str, Any]],
    *,
    consistent: bool | None,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "db": run["db"],
        "origin": run["origin"],
        "run_id": run["run_id"],
        "lead_id": run["lead_id"],
        "version": run["version"],
        "title": run["title"],
        "status": run["status"],
        "stored_candidates": _compact_candidates(stored),
        "replay_candidates": _compact_candidates(replayed),
        "replay_consistent": consistent,
    }
    group = str(run.get("group") or "")
    if group:
        base["group"] = group
    note = str(run.get("note") or "")
    if note:
        base["note"] = note
    return base


def build_report(
    databases: list[Path],
    *,
    dedupe: bool,
    fixtures: list[Path] | None = None,
) -> dict[str, Any]:
    fixture_paths = list(fixtures or [])
    scanned: list[dict[str, Any]] = []
    for db_path in databases:
        scanned.extend(load_runs(db_path))
    for fixture_path in fixture_paths:
        scanned.extend(load_fixture(fixture_path))

    kept, duplicate_skipped = _dedupe_runs(scanned, dedupe=dedupe)
    cases: list[dict[str, Any]] = []
    unlabeled: list[dict[str, Any]] = []
    metric_rows: list[dict[str, Any]] = []
    group_rows: dict[str, list[dict[str, Any]]] = {}
    checked = 0
    matched = 0
    for run in kept:
        replayed = replay_snapshot(run["snapshot"])
        stored = run["stored_candidates"]
        consistent: bool | None = None
        if stored:
            checked += 1
            consistent = compare_with_stored(stored, replayed)
            if consistent:
                matched += 1
        base = _base_case(run, stored, replayed, consistent=consistent)
        group = str(base.get("group") or "")
        if run["truth_company"]:
            evaluation = evaluate_candidates(replayed, run["truth_company"])
            metric_rows.append(evaluation)
            if group:
                group_rows.setdefault(group, []).append(evaluation)
            cases.append({**base, "truth_company": run["truth_company"], **evaluation})
        else:
            unlabeled.append(
                {
                    **base,
                    "reason": "线索未确认雇主（无 confirmed_company / confirmed 候选）",
                }
            )

    return {
        "databases": [str(path) for path in databases],
        "fixtures": [str(path) for path in fixture_paths],
        "dedupe": dedupe,
        "runs_scanned": len(scanned),
        "duplicate_runs_skipped": duplicate_skipped,
        "labeled_runs": len(cases),
        "unlabeled_runs": len(unlabeled),
        "replay_consistency": {"checked": checked, "matched": matched},
        "metrics": summarize_metrics(metric_rows),
        "group_metrics": {
            group: summarize_metrics(rows) for group, rows in sorted(group_rows.items())
        },
        "cases": cases,
        "unlabeled": unlabeled,
    }


def _fmt_pct(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.1f}%"


def _fmt_num(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.4f}"


def _ranked_text(items: list[dict[str, Any]]) -> str:
    if not items:
        return "（无）"
    return "、".join(f"{item['company']}({item['score']})" for item in items)


def _case_prefix(case: dict[str, Any]) -> str:
    parts = [f"run={case['run_id']}"]
    if case.get("lead_id") is not None:
        parts.append(f"lead={case['lead_id']}")
    if case.get("group"):
        parts.append(f"[{case['group']}]")
    parts.append(str(case.get("title") or ""))
    return " ".join(parts)


def format_text(report: dict[str, Any]) -> str:
    metrics = report["metrics"]
    consistency = report["replay_consistency"]
    lines = [
        "离线回放基线（LeadMatchRun.input_snapshot → 规则分重排；不访问网络/LLM）",
    ]
    if report["databases"]:
        lines.append("数据库：" + "；".join(report["databases"]))
    if report["fixtures"]:
        lines.append("夹具：" + "；".join(report["fixtures"]))
    lines.extend(
        [
            (
                f"扫描 run {report['runs_scanned']} 条；去重跳过 "
                f"{report['duplicate_runs_skipped']} 条；"
                f"已标注 {report['labeled_runs']} / 未标注 {report['unlabeled_runs']}"
            ),
            (
                "回放一致性（与库存候选名次/公司/分数一致）："
                f"{consistency['matched']}/{consistency['checked']}"
                if consistency["checked"]
                else "回放一致性：N/A（无库存候选可对照）"
            ),
            f"指标（n={metrics['n']}）：",
            f"  Top1 召回率：{_fmt_pct(metrics['top1_recall'])}",
            f"  Top3 召回率：{_fmt_pct(metrics['top3_recall'])}",
            f"  MRR：{_fmt_num(metrics['mrr'])}",
            (
                f"  Top1 误报率：{_fmt_pct(metrics['top1_false_positive_rate'])}"
                f"（有候选样本 {metrics['predicted_runs']} 条；无候选 "
                f"{metrics['no_candidate_runs']} 条）"
            ),
            f"  候选误报率：{_fmt_pct(metrics['candidate_false_positive_rate'])}",
        ]
    )
    if report.get("group_metrics"):
        lines.append("分组指标：")
        for group, item in report["group_metrics"].items():
            lines.append(
                f"  · {group}（n={item['n']}）：Top1 {_fmt_pct(item['top1_recall'])}"
                f" / Top3 {_fmt_pct(item['top3_recall'])}"
                f" / MRR {_fmt_num(item['mrr'])}"
                f" / Top1 误报 {_fmt_pct(item['top1_false_positive_rate'])}"
                f" / 候选误报 {_fmt_pct(item['candidate_false_positive_rate'])}"
            )
    for case in report["cases"]:
        if case["replay_consistent"] is True:
            flag = "｜回放一致"
        elif case["replay_consistent"] is False:
            flag = "｜回放不一致"
        else:
            flag = ""
        lines.append(
            f"  · {_case_prefix(case)}"
            f"｜真值={case['truth_company']}｜真值名次={case['truth_rank']}"
            f"｜重放=[{_ranked_text(case['replay_candidates'])}]{flag}"
        )
    lines.extend(
        f"  · 未标注 {_case_prefix(item)}"
        f"｜重放=[{_ranked_text(item['replay_candidates'])}]（不计入指标）"
        for item in report["unlabeled"]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="离线回放 LeadMatchRun.input_snapshot，输出召回/MRR/误报基线"
    )
    parser.add_argument(
        "--db",
        action="append",
        default=[],
        help="SQLite 数据库路径，可重复；未指定任何来源时默认 django/db.sqlite3",
    )
    parser.add_argument(
        "--fixture",
        action="append",
        default=[],
        help="已标注回放夹具 JSON 路径，可重复",
    )
    parser.add_argument(
        "--dedupe",
        action="store_true",
        help="跳过 snapshot+真值 完全相同的重复 run（跨库/跨副本/库与夹具）",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出 JSON")
    args = parser.parse_args(argv)

    databases = [Path(item) for item in args.db]
    fixtures = [Path(item) for item in args.fixture]
    if not databases and not fixtures:
        databases = [DEFAULT_DB]
    missing = [str(path) for path in [*databases, *fixtures] if not path.exists()]
    if missing:
        parser.error("文件不存在：" + "、".join(missing))

    report = build_report(databases, dedupe=bool(args.dedupe), fixtures=fixtures)
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))  # noqa: T201
    else:
        print(format_text(report))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
