# ruff: noqa: RUF001, RUF002
"""触达序列 LLM 输出的服务端强制对齐（信任边界）。

- 固定 4 轮结构与渠道/节奏由服务端规格决定，模型只填文案内容；
- 轮次缺失/重复/结构非法、邮件轮缺标题、任一轮缺正文 → ``ModelOutputError``；
- ``basis_fact_ids`` 只保留输入事实白名单内 ID，依据（标题/摘要/URL/可信度）
  一律由服务端从事实快照派生，不采用模型引用文本；
- 社交轮忽略标题；字段超长截断；模型输出的状态字段一律忽略。
"""

from __future__ import annotations

from typing import Any

from hrp.integrations.llm import ModelOutputError

from .constants import ANGLE_MAX
from .constants import BODY_MAX
from .constants import CTA_MAX
from .constants import EXCERPT_MAX
from .constants import MAX_BASIS
from .constants import ROUND_SPECS
from .constants import SUBJECT_MAX


def _text(value: Any) -> str:
    return str(value or "").strip()


def _truncate(value: str, limit: int) -> str:
    return value[:limit]


def _parse_round_no(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _basis_ids(value: Any) -> list[str]:
    if isinstance(value, str):
        return [_text(value)] if value.strip() else []
    if isinstance(value, list):
        return [_text(item) for item in value if _text(item)]
    return []


def _derive_basis(
    value: Any, allowed: dict[str, dict[str, Any]]
) -> list[dict[str, str]]:
    """只保留白名单内事实 ID，并由服务端从事实快照派生依据字段。"""
    basis: list[dict[str, str]] = []
    seen: set[str] = set()
    for fact_id in _basis_ids(value):
        if fact_id not in allowed or fact_id in seen:
            continue
        seen.add(fact_id)
        fact = allowed[fact_id]
        basis.append(
            {
                "fact_id": fact_id,
                "title": _text(fact.get("title")),
                "excerpt": _truncate(_text(fact.get("content")), EXCERPT_MAX),
                "url": _text(fact.get("source_url")),
                "credibility": _text(fact.get("credibility")) or "medium",
            }
        )
        if len(basis) >= MAX_BASIS:
            break
    return basis


def _index_touches(raw: Any, specs: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    if not isinstance(raw, dict) or not isinstance(raw.get("touches"), list):
        msg = "模型返回的触达序列结构不合法（需 touches 列表）"
        raise ModelOutputError(msg)
    items = raw["touches"]
    if len(items) != len(specs):
        msg = f"模型返回的触达轮次数量不合法（需 {len(specs)} 轮）"
        raise ModelOutputError(msg)
    by_round: dict[int, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            msg = "模型返回的触达轮次结构不合法（每轮需为对象）"
            raise ModelOutputError(msg)
        round_no = _parse_round_no(item.get("round_no"))
        if round_no is None or round_no in by_round:
            msg = "模型返回的触达轮次缺失或重复"
            raise ModelOutputError(msg)
        by_round[round_no] = item
    expected = {int(spec["round_no"]) for spec in specs}
    if set(by_round) != expected:
        msg = "模型返回的触达轮次与固定节奏不一致"
        raise ModelOutputError(msg)
    return by_round


def _align_one(
    item: dict[str, Any],
    *,
    spec: dict[str, Any],
    allowed: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    round_no = int(spec["round_no"])
    channel = _text(spec.get("channel")) or "email"
    goal = _text(spec.get("goal"))
    is_email = channel == "email"
    angle = _truncate(_text(item.get("angle")), ANGLE_MAX) or goal
    body = _truncate(_text(item.get("body")), BODY_MAX)
    if not body:
        msg = f"模型返回的第 {round_no} 轮触达缺少正文"
        raise ModelOutputError(msg)
    cta = _truncate(_text(item.get("cta")), CTA_MAX) or _truncate(
        _text(spec.get("default_cta")), CTA_MAX
    )
    if is_email:
        subject = _truncate(_text(item.get("subject")), SUBJECT_MAX)
        if not subject:
            msg = f"模型返回的第 {round_no} 轮邮件缺少标题"
            raise ModelOutputError(msg)
        subject_alt = _truncate(_text(item.get("subject_alt")), SUBJECT_MAX)
    else:
        subject = ""
        subject_alt = ""
    return {
        "round_no": round_no,
        "day_offset": int(spec["day_offset"]),
        "channel": channel,
        "goal": goal,
        "angle": angle,
        "subject": subject,
        "subject_alt": subject_alt,
        "body": body,
        "cta": cta,
        "basis": _derive_basis(item.get("basis_fact_ids"), allowed),
    }


def default_round_specs() -> list[dict[str, Any]]:
    """返回固定 4 轮规格副本（不含目标链接推导）。"""
    return [
        {
            "round_no": int(spec["round_no"]),
            "day_offset": int(spec["day_offset"]),
            "channel": str(spec["channel"]),
            "goal": str(spec["goal"]),
            "angle_hint": str(spec["angle"]),
            "default_cta": str(spec["default_cta"]),
        }
        for spec in ROUND_SPECS
    ]


def align_llm_touches(
    raw: Any,
    facts: list[dict[str, Any]],
    specs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """把模型原始输出对齐为 4 轮可落库内容；结构非法抛 ``ModelOutputError``。"""
    resolved_specs = specs if specs is not None else default_round_specs()
    if len(resolved_specs) != len(ROUND_SPECS):
        msg = "触达轮次规格不合法"
        raise ModelOutputError(msg)
    by_round = _index_touches(raw, resolved_specs)
    allowed: dict[str, dict[str, Any]] = {}
    for fact in facts:
        if not isinstance(fact, dict):
            continue
        fact_id = _text(fact.get("id"))
        if fact_id:
            allowed[fact_id] = fact
    ordered_specs = sorted(resolved_specs, key=lambda spec: int(spec["round_no"]))
    return [
        _align_one(by_round[int(spec["round_no"])], spec=spec, allowed=allowed)
        for spec in ordered_specs
    ]
