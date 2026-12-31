# ruff: noqa: RUF001, RUF002
"""首轮 5 节点输出的强制对齐（服务端信任边界）。

模型输出不可信：来源字段、模板 key/name、判定字段、枚举全部由服务端覆盖或重置；
模板点缺/多/重复/未知、话术必要字段缺失 → ``ModelOutputError``（HTTP 502，不落库）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from hrp.integrations.llm import ModelOutputError

from .constants import BASIS_PENDING_TEXT
from .constants import BASIS_VERIFIED_TEXT
from .constants import CALL_GOALS
from .constants import CAREER_PROBLEM_TYPES
from .constants import CLOSING_CHECKS
from .constants import DEFAULT_VERDICT
from .constants import MOTIVATION_KEYS
from .constants import MOTIVATION_POINTS
from .constants import RESISTANCE_KEYS
from .constants import RESISTANCE_POINTS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from collections.abc import Sequence

MAX_ENTRY_POINTS = 3


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _require_dict(out: Any, node_label: str) -> dict[str, Any]:
    if not isinstance(out, dict):
        msg = f"模型返回的{node_label}不是 JSON 对象"
        raise ModelOutputError(msg)
    return out


def _clean_basis(ids: Any, valid_fact_ids: set[str]) -> list[str]:
    if not isinstance(ids, list):
        return []
    return [str(item) for item in ids if str(item) in valid_fact_ids]


def _basis_status(cleaned: list[str]) -> str:
    return BASIS_VERIFIED_TEXT if cleaned else BASIS_PENDING_TEXT


def _clean_notice_points(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [_text(item) for item in raw if _text(item)]


def _normalize_enum(value: Any, allowed: tuple[str, ...], fallback: str) -> str:
    text = _text(value)
    return text if text in allowed else fallback


def _align_entry_points(raw: Any, valid_fact_ids: set[str]) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        msg = "模型返回的切入点结构不合法"
        raise ModelOutputError(msg)
    items: list[tuple[int, dict[str, Any]]] = []
    for position, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            continue
        script = _text(entry.get("script"))
        if not script:
            continue
        try:
            priority = int(entry.get("priority", position))
        except TypeError, ValueError:
            priority = position
        if priority < 1 or priority > MAX_ENTRY_POINTS:
            priority = position
        cleaned = _clean_basis(entry.get("basis_fact_ids"), valid_fact_ids)
        items.append(
            (
                priority,
                {
                    "priority": priority,
                    "type": _text(entry.get("type")) or "其他",
                    "basis_fact_ids": cleaned,
                    "basis_status": _basis_status(cleaned),
                    "script": script,
                },
            )
        )
    items.sort(key=lambda pair: pair[0])
    if not items:
        msg = "模型返回的切入点不符合要求（需 1–3 条且含切入脚本）"
        raise ModelOutputError(msg)
    result: list[dict[str, Any]] = []
    for index, (_priority, item) in enumerate(items[:MAX_ENTRY_POINTS], start=1):
        item["priority"] = index
        result.append(item)
    return result


def _align_points(
    raw: Any,
    template: tuple[tuple[str, str], ...],
    label: str,
    valid_fact_ids: set[str],
) -> list[dict[str, Any]]:
    expected = [key for key, _ in template]
    if not isinstance(raw, list) or len(raw) != len(template):
        msg = (
            f"模型返回的要点不符合首轮沟通模板（{label}需恰好 {len(template)} 点："
            f"{expected[0]}–{expected[-1]}）"
        )
        raise ModelOutputError(msg)
    keys: list[str] = []
    for item in raw:
        if not isinstance(item, dict):
            msg = f"模型返回的{label}结构不合法"
            raise ModelOutputError(msg)
        keys.append(_text(item.get("key")))
    if len(set(keys)) != len(keys) or set(keys) != set(expected):
        msg = (
            f"模型返回的要点不符合首轮沟通模板（{label}的 key 必须是 "
            f"{expected[0]}–{expected[-1]}，不得重复、缺漏或自创）"
        )
        raise ModelOutputError(msg)
    by_key = {_text(item.get("key")): item for item in raw if isinstance(item, dict)}
    aligned: list[dict[str, Any]] = []
    for key, name in template:
        item = by_key[key]
        cleaned = _clean_basis(item.get("basis_fact_ids"), valid_fact_ids)
        aligned.append(
            {
                "key": key,
                "name": name,
                "prediction": _text(item.get("prediction")),
                "basis_fact_ids": cleaned,
                "basis_status": _basis_status(cleaned),
                "light_question": _text(item.get("light_question")),
                "deep_question": _text(item.get("deep_question")),
                "hit_signal": _text(item.get("hit_signal")),
                "leverage": _text(item.get("leverage")),
                "elimination": _text(item.get("elimination")),
                "verdict": DEFAULT_VERDICT,
                "strength": "",
                "evidence": "",
            }
        )
    return aligned


def _align_closing_checks(raw: Any) -> list[dict[str, Any]]:
    expected = [key for key, _ in CLOSING_CHECKS]
    if not isinstance(raw, list) or len(raw) != len(CLOSING_CHECKS):
        msg = "模型返回的收尾确认项不符合首轮沟通模板（需恰好 4 项：C1–C4）"
        raise ModelOutputError(msg)
    keys: list[str] = []
    for item in raw:
        if not isinstance(item, dict):
            msg = "模型返回的收尾确认项结构不合法"
            raise ModelOutputError(msg)
        keys.append(_text(item.get("key")))
    if len(set(keys)) != len(keys) or set(keys) != set(expected):
        msg = (
            "模型返回的收尾确认项不符合首轮沟通模板"
            "（key 必须是 C1–C4，不得重复、缺漏或自创）"
        )
        raise ModelOutputError(msg)
    by_key = {_text(item.get("key")): item for item in raw if isinstance(item, dict)}
    aligned: list[dict[str, Any]] = []
    for key, name in CLOSING_CHECKS:
        item = by_key[key]
        question = _text(item.get("question"))
        if not question:
            msg = f"模型返回的收尾确认项 {key} 缺少问法"
            raise ModelOutputError(msg)
        aligned.append(
            {
                "key": key,
                "name": name,
                "question": question,
                "answer_hint": _text(item.get("answer_hint")),
            }
        )
    return aligned


def align_resume_analysis(out: Any) -> dict[str, Any]:
    data = _require_dict(out, "简历分析")
    candidate_snapshot = _text(data.get("candidate_snapshot"))
    if not candidate_snapshot:
        msg = "模型返回的简历分析缺少候选人速览"
        raise ModelOutputError(msg)
    facts: list[dict[str, Any]] = []
    raw_facts = data.get("facts")
    if isinstance(raw_facts, list):
        for item in raw_facts:
            if not isinstance(item, dict):
                continue
            content = _text(item.get("content"))
            if not content:
                continue
            facts.append(
                {
                    "id": f"R{len(facts) + 1}",
                    "source": "简历",
                    "content": content,
                    "value": _text(item.get("value")),
                }
            )
    return {
        "candidate_snapshot": candidate_snapshot,
        "career_problem_type": _normalize_enum(
            data.get("career_problem_type"), CAREER_PROBLEM_TYPES, "其他"
        ),
        "career_problem_reason": _text(data.get("career_problem_reason")),
        "call_goal": _normalize_enum(data.get("call_goal"), CALL_GOALS, "边聊边判断"),
        "goal_reason": _text(data.get("goal_reason")),
        "facts": facts,
        "notice_points": _clean_notice_points(data.get("notice_points")),
    }


def align_web_research(
    out: Any, materials: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    data = _require_dict(out, "网搜事实")
    raw_facts = data.get("facts")
    if not isinstance(raw_facts, list):
        msg = "模型返回的网搜事实缺少 facts 列表"
        raise ModelOutputError(msg)
    whitelist: dict[str, Mapping[str, Any]] = {}
    for material in materials:
        source_id = _text(material.get("source_id"))
        if source_id:
            whitelist[source_id] = material
    facts: list[dict[str, Any]] = []
    for item in raw_facts:
        if not isinstance(item, dict):
            continue
        content = _text(item.get("content"))
        if not content:
            continue
        source_id = _text(item.get("source_id"))
        source_material = whitelist.get(source_id)
        if source_material is None:
            continue
        facts.append(
            {
                "id": f"W{len(facts) + 1}",
                "source_id": source_id,
                "source_type": _text(source_material.get("source_type")),
                "title": _text(source_material.get("title")),
                "url": _text(source_material.get("url")),
                "content": content,
                "value": _text(item.get("value")),
                "credibility": _text(source_material.get("credibility")),
            }
        )
    return {"facts": facts}


def align_analysis(out: Any, valid_fact_ids: set[str]) -> dict[str, Any]:
    data = _require_dict(out, "动力/阻力分析")
    return {
        "entry_points": _align_entry_points(data.get("entry_points"), valid_fact_ids),
        "motivations": _align_points(
            data.get("motivations"), MOTIVATION_POINTS, "动力点", valid_fact_ids
        ),
        "resistances": _align_points(
            data.get("resistances"), RESISTANCE_POINTS, "阻力点", valid_fact_ids
        ),
        "notice_points": _clean_notice_points(data.get("notice_points")),
    }


def align_talking_points(out: Any, valid_fact_ids: set[str]) -> dict[str, Any]:
    data = _require_dict(out, "沟通要点")
    candidate_snapshot = _text(data.get("candidate_snapshot"))
    if not candidate_snapshot:
        msg = "模型返回的沟通要点缺少候选人速览"
        raise ModelOutputError(msg)
    return {
        "candidate_snapshot": candidate_snapshot,
        "career_problem_type": _normalize_enum(
            data.get("career_problem_type"), CAREER_PROBLEM_TYPES, "其他"
        ),
        "career_problem_reason": _text(data.get("career_problem_reason")),
        "call_goal": _normalize_enum(data.get("call_goal"), CALL_GOALS, "边聊边判断"),
        "goal_reason": _text(data.get("goal_reason")),
        "entry_points": _align_entry_points(data.get("entry_points"), valid_fact_ids),
        "motivations": _align_points(
            data.get("motivations"), MOTIVATION_POINTS, "动力点", valid_fact_ids
        ),
        "resistances": _align_points(
            data.get("resistances"), RESISTANCE_POINTS, "阻力点", valid_fact_ids
        ),
        "closing_checks": _align_closing_checks(data.get("closing_checks")),
        "notice_points": _clean_notice_points(data.get("notice_points")),
    }


def _clean_pairs(
    raw: Any,
    allowed_keys: tuple[str, ...],
    valid_point_keys: set[str] | frozenset[str],
    value_field: str,
) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return result
    for item in raw:
        if not isinstance(item, dict):
            continue
        key = _text(item.get("key"))
        value = _text(item.get(value_field))
        if key in allowed_keys and key in valid_point_keys and value:
            result.append({"key": key, value_field: value})
    return result


def _clean_objections(raw: Any) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return result
    for item in raw:
        if not isinstance(item, dict):
            continue
        says = _text(item.get("candidate_says"))
        response = _text(item.get("response"))
        if says and response:
            result.append({"candidate_says": says, "response": response})
    return result


def align_script(
    out: Any, valid_point_keys: set[str] | frozenset[str]
) -> dict[str, Any]:
    data = _require_dict(out, "结构化话术")
    required = (
        "opening_30s",
        "entry",
        "transition",
        "closing_next_step",
        "structured_pitch",
    )
    missing = [field for field in required if not _text(data.get(field))]
    if missing:
        msg = f"模型返回的话术缺少必要字段：{'、'.join(missing)}"
        raise ModelOutputError(msg)
    return {
        "opening_30s": _text(data.get("opening_30s")),
        "entry": _text(data.get("entry")),
        "transition": _text(data.get("transition")),
        "motivation_probes": _clean_pairs(
            data.get("motivation_probes"),
            MOTIVATION_KEYS,
            valid_point_keys,
            "probe",
        ),
        "resistance_reframes": _clean_pairs(
            data.get("resistance_reframes"),
            RESISTANCE_KEYS,
            valid_point_keys,
            "reframe",
        ),
        "objection_handling": _clean_objections(data.get("objection_handling")),
        "closing_next_step": _text(data.get("closing_next_step")),
        "structured_pitch": _text(data.get("structured_pitch")),
    }
