"""首轮深度沟通的业务层。

本文件分两块：

1. **产出对齐纯函数**（``align_brief`` / ``align_points`` / ``align_closing_checks``）——
   把模型产出对齐到**模板 v1** 与**输入来源白名单**：模板缺 / 多 / 重复 / 未知 key → 502；
   未知来源的 fact 丢弃；引用不到事实的要点标「待核实」；fact 的来源字段由服务端覆盖；
   所有点初始 ``verdict="待确认"``（AI 只预判，判定由顾问签字）；
2. **服务类**（Task 2 追加，见下）—— 材料 CRUD、生成要点、读取、回填判定/确认定稿，
   写操作前过案件可见性闸门，读/改/删走案件维度 scope 条件。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.common.enums import RET
from app.core.exceptions import CustomException

from .constants import (
    BASIS_PENDING_TEXT,
    BASIS_VERIFIED_TEXT,
    CALL_GOALS,
    CAREER_PROBLEM_TYPES,
    CLOSING_CHECKS,
    DEFAULT_STRENGTH,
    DEFAULT_VERDICT,
    MOTIVATION_POINTS,
    RESISTANCE_POINTS,
)
from .prompt import SourceEntry
from .schema import (
    FirstCallBriefOut,
    FirstCallClosingOut,
    FirstCallPointOut,
)


def _clean_basis(ids: Sequence[str], valid_fact_ids: set[str]) -> list[str]:
    """把依据事实 id 清洗为「只保留现存事实」（保序）。"""
    return [bid for bid in ids if bid in valid_fact_ids]


def align_points(
    items: Sequence[FirstCallPointOut],
    template: tuple[tuple[str, str], ...],
    label: str,
    valid_fact_ids: set[str],
) -> list[FirstCallPointOut]:
    """把动力/阻力点对齐到模板（恰好 10 点、key 与名称逐字取模板）。

    参数:
    - items (Sequence[FirstCallPointOut]): 模型返回的点列表。
    - template (tuple[tuple[str, str], ...]): 模板常量（key, name 有序）。
    - label (str): 错误文案里的段名（「动力点」/「阻力点」）。
    - valid_fact_ids (set[str]): 现存事实 id 集合（basis 清洗白名单）。

    返回:
    - list[FirstCallPointOut]: 对齐后的点（模板顺序、名称覆盖、依据清洗、
      ``basis_status`` 标有依据/待核实、判定重置为初始态）。

    异常:
    - CustomException: 点数不符 / key 重复 / 缺漏或未知时抛出（502）。
    """
    expected = [key for key, _ in template]
    if len(items) != len(template):
        raise CustomException(
            msg=(
                f"模型返回的要点不符合首轮沟通模板（{label}需恰好 {len(template)} 点："
                f"{expected[0]}–{expected[-1]}）"
            ),
            code=RET.BAD_GATEWAY.code,
        )
    keys = [item.key for item in items]
    if len(set(keys)) != len(keys) or set(keys) != set(expected):
        raise CustomException(
            msg=(
                f"模型返回的要点不符合首轮沟通模板（{label}的 key 必须是 "
                f"{expected[0]}–{expected[-1]}，不得重复、缺漏或自创）"
            ),
            code=RET.BAD_GATEWAY.code,
        )

    by_key = {item.key: item for item in items}
    aligned: list[FirstCallPointOut] = []
    for key, name in template:
        point = by_key[key]
        cleaned = _clean_basis(point.basis_fact_ids, valid_fact_ids)
        aligned.append(
            point.model_copy(
                update={
                    "key": key,
                    "name": name,
                    "basis_fact_ids": cleaned,
                    "basis_status": BASIS_VERIFIED_TEXT if cleaned else BASIS_PENDING_TEXT,
                    "verdict": DEFAULT_VERDICT,
                    "strength": DEFAULT_STRENGTH,
                    "evidence": "",
                }
            )
        )
    return aligned


def align_closing_checks(
    items: Sequence[FirstCallClosingOut],
    template: tuple[tuple[str, str], ...],
) -> list[FirstCallClosingOut]:
    """把收尾必确认项对齐到模板（恰好 4 项、key 与名称逐字取模板）。

    参数:
    - items (Sequence[FirstCallClosingOut]): 模型返回的收尾确认项。
    - template (tuple[tuple[str, str], ...]): 模板常量（key, name 有序）。

    返回:
    - list[FirstCallClosingOut]: 模板顺序、名称覆盖后的收尾项。

    异常:
    - CustomException: 数量不符 / key 重复或不在模板时抛出（502）。
    """
    expected = [key for key, _ in template]
    if len(items) != len(template):
        raise CustomException(
            msg=(
                f"模型返回的收尾确认项不符合首轮沟通模板（需恰好 {len(template)} 项："
                f"{expected[0]}–{expected[-1]}）"
            ),
            code=RET.BAD_GATEWAY.code,
        )
    keys = [item.key for item in items]
    if len(set(keys)) != len(keys) or set(keys) != set(expected):
        raise CustomException(
            msg=(
                f"模型返回的收尾确认项不符合首轮沟通模板（key 必须是 "
                f"{expected[0]}–{expected[-1]}，不得重复、缺漏或自创）"
            ),
            code=RET.BAD_GATEWAY.code,
        )

    by_key = {item.key: item for item in items}
    aligned: list[FirstCallClosingOut] = []
    for key, name in template:
        item = by_key[key]
        aligned.append(item.model_copy(update={"key": key, "name": name}))
    return aligned


def align_brief(
    result: FirstCallBriefOut,
    source_index: Mapping[str, SourceEntry],
) -> FirstCallBriefOut:
    """把模型产出清洗为「可追溯、可落库」的要点快照。

    清洗规则：
    1. ``facts``：``source_id`` 不在来源表 → **丢弃该 fact**；重复 id 只保留第一条；
       来源字段（``source_type`` / ``source_ref`` / ``credibility``）由服务端按来源表覆盖；
    2. ``entry_points``：``basis_fact_ids`` 清洗为现存事实 id，空 → ``basis_status="待核实"``；
       按 priority 升序、最多保留 3 条；
    3. ``motivations`` / ``resistances``：对齐模板（恰好 10+10）、依据清洗、判定重置；
    4. ``closing_checks``：对齐模板（恰好 4 项）；
    5. ``career_problem_type`` / ``call_goal`` 不在枚举 → 归一为 ``其他`` / ``边聊边判断``。

    参数:
    - result (FirstCallBriefOut): 模型返回的原始结构。
    - source_index (Mapping[str, SourceEntry]): 输入来源表（``build_source_index`` 的结果）。

    返回:
    - FirstCallBriefOut: 清洗后的要点快照。

    异常:
    - CustomException: 模板对齐失败时抛出（502）。
    """
    facts = []
    seen_fact_ids: set[str] = set()
    for fact in result.facts:
        entry = source_index.get(fact.source_id)
        if entry is None:
            continue
        if fact.id in seen_fact_ids:
            continue
        seen_fact_ids.add(fact.id)
        facts.append(
            fact.model_copy(
                update={
                    "source_type": entry.source_type,
                    "source_ref": entry.source_ref,
                    "credibility": entry.credibility,
                }
            )
        )
    valid_fact_ids = {fact.id for fact in facts}

    entry_points = []
    for entry_point in result.entry_points:
        cleaned = _clean_basis(entry_point.basis_fact_ids, valid_fact_ids)
        entry_points.append(
            entry_point.model_copy(
                update={
                    "basis_fact_ids": cleaned,
                    "basis_status": BASIS_VERIFIED_TEXT if cleaned else BASIS_PENDING_TEXT,
                }
            )
        )
    entry_points = sorted(entry_points, key=lambda ep: ep.priority)[:3]

    motivations = align_points(result.motivations, MOTIVATION_POINTS, "动力点", valid_fact_ids)
    resistances = align_points(result.resistances, RESISTANCE_POINTS, "阻力点", valid_fact_ids)
    closing_checks = align_closing_checks(result.closing_checks, CLOSING_CHECKS)
    career_problem_type = (
        result.career_problem_type if result.career_problem_type in CAREER_PROBLEM_TYPES else "其他"
    )
    call_goal = result.call_goal if result.call_goal in CALL_GOALS else "边聊边判断"

    return result.model_copy(
        update={
            "facts": facts,
            "entry_points": entry_points,
            "motivations": motivations,
            "resistances": resistances,
            "closing_checks": closing_checks,
            "career_problem_type": career_problem_type,
            "call_goal": call_goal,
        }
    )
