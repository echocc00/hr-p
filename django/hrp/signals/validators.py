# ruff: noqa: RUF001, RUF002, C901, PLR0912, PLR0915
"""市场信号判断的输入归一化与输出校验（纯函数，stdlib 实现，不依赖 jsonschema）。

协议来自源项目 `schemas/lead_input.json` / `schemas/lead_output.json` 与
`scripts/judge.py::normalize/validate_output` 的规则语义；只保留结构与显式矛盾检查，
不证明推理语义正确。
"""

from __future__ import annotations

from typing import Any

from .errors import SignalError

TOP_LEVEL_KEYS = frozenset(
    {
        "decision_path",
        "assessment",
        "reasons",
        "intervention",
        "next_step",
        "change_conditions",
        "limitations",
    }
)
SOURCE_KEYS = frozenset({"id", "text", "origin", "known_at"})
TARGET_CUSTOMER_STATUSES = frozenset({"target", "non_target", "unknown"})
INVESTMENT_ROUTES = frozenset(
    {
        "identify_first",
        "evaluate_bd",
        "combine_roles",
        "standalone_delivery",
        "undetermined",
    }
)
PURPOSES = frozenset({"role", "client_entry", "candidate_supply"})
SCOPES = frozenset({"in_scope", "out_of_scope", "unknown"})
ACTIONS = frozenset(
    {
        "no_active_followup",
        "zero_investment",
        "light_verify",
        "active_bd",
        "active_delivery",
        "limited_forward",
        "stop_delivery",
        "undetermined",
    }
)
REASON_KINDS = frozenset({"source_report", "inference", "unknown"})
INTERVENTION_KEYS = ("demand", "headhunter", "supplier", "mandate")
INTERVENTION_STATUSES = frozenset(
    {"confirmed", "reported", "unknown", "blocked", "not_applicable"}
)
NEXT_STEP_KINDS = frozenset({"material_review", "client_contact"})

ACTIVE_ACTIONS = frozenset({"active_bd", "active_delivery", "limited_forward"})
NO_INVESTMENT_ACTIONS = frozenset({"zero_investment", "no_active_followup"})
PROACTIVE_ACTIONS = frozenset({"light_verify", "active_bd", "active_delivery"})
STOP_CONFLICT_ACTIONS = frozenset({"active_delivery", "limited_forward"})
REF_REQUIRED_STATUSES = frozenset({"reported", "confirmed", "blocked"})


# ── 输入归一化 ──────────────────────────────────────────────────────────


def _optional_text(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        msg = f"{label}格式不合法。"
        raise SignalError(msg)
    return value


def normalize_input(
    *,
    material: Any,
    judgment_at: Any = None,
    client_context: Any = None,
    team_context: Any = None,
    sources: Any = None,
) -> dict[str, Any]:
    """校验并补齐输入：material 必填；未给 sources 时自动生成 S1..Sn。"""
    if not isinstance(material, str) or not material.strip():
        msg = "请先提供线索原文或注明来源的口述。"
        raise SignalError(msg)
    judgment_at_text = _optional_text(judgment_at, "判断时点")
    client_text = _optional_text(client_context, "客户背景")
    team_text = _optional_text(team_context, "团队背景")

    normalized_sources: list[dict[str, Any]]
    if sources is None:
        normalized_sources = [
            {
                "id": "S1",
                "text": material,
                "origin": "用户输入",
                "known_at": judgment_at_text,
            }
        ]
        for value in (client_text, team_text):
            if value:
                normalized_sources.append(
                    {
                        "id": f"S{len(normalized_sources) + 1}",
                        "text": value,
                        "origin": "用户背景",
                        "known_at": judgment_at_text,
                    }
                )
    else:
        if not isinstance(sources, list):
            msg = "来源列表格式不合法。"
            raise SignalError(msg)
        normalized_sources = []
        for item in sources:
            if not isinstance(item, dict) or set(item.keys()) != SOURCE_KEYS:
                msg = "来源格式不合法：每条来源需包含 id/text/origin/known_at。"
                raise SignalError(msg)
            for key in ("id", "text", "origin"):
                if not isinstance(item[key], str):
                    msg = f"来源字段 {key} 必须是字符串。"
                    raise SignalError(msg)
            if item["known_at"] is not None and not isinstance(item["known_at"], str):
                msg = "来源字段 known_at 必须是字符串或 null。"
                raise SignalError(msg)
            normalized_sources.append(
                {
                    "id": item["id"],
                    "text": item["text"],
                    "origin": item["origin"],
                    "known_at": item["known_at"],
                }
            )

    ids = [item["id"] for item in normalized_sources]
    if len(set(ids)) != len(ids) or any(not str(i).strip() for i in ids):
        msg = "来源编号必须唯一且非空。"
        raise SignalError(msg)
    if any(not item["text"].strip() for item in normalized_sources):
        msg = "来源内容不能为空。"
        raise SignalError(msg)

    return {
        "material": material,
        "judgment_at": judgment_at_text,
        "sources": normalized_sources,
        "client_context": client_text,
        "team_context": team_text,
    }


# ── 结构校验助手 ────────────────────────────────────────────────────────


def _obj(
    value: Any, expected: set[str] | frozenset[str], path: str, errors: list[str]
) -> bool:
    if not isinstance(value, dict):
        errors.append(f"结构错误：{path} 必须是对象")
        return False
    ok = True
    for key in sorted(set(expected) - set(value)):
        errors.append(f"结构错误：{path} 缺少字段 {key}")
        ok = False
    for key in sorted(set(value) - set(expected)):
        errors.append(f"结构错误：{path} 包含未定义字段 {key}")
        ok = False
    return ok


def _text(value: Any, path: str, errors: list[str], *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if not isinstance(value, str):
        errors.append(f"结构错误：{path} 必须是字符串")


def _enum(value: Any, allowed: frozenset[str], path: str, errors: list[str]) -> None:
    if value not in allowed:
        errors.append(f"结构错误：{path} 取值不在允许范围")


def _str_list(value: Any, path: str, errors: list[str], *, min_items: int = 0) -> bool:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(f"结构错误：{path} 必须是字符串数组")
        return False
    if len(value) < min_items:
        errors.append(f"结构错误：{path} 至少需要 {min_items} 项")
        return False
    return True


def _ref_block(
    value: Any,
    path: str,
    errors: list[str],
    *,
    extra_keys: tuple[str, ...] = (),
    refs_min_items: int = 0,
) -> bool:
    expected = {"refs", *extra_keys}
    if not _obj(value, expected, path, errors):
        return False
    return _str_list(value["refs"], f"{path}.refs", errors, min_items=refs_min_items)


def _validate_structure(output: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(output, dict):
        return ["结构错误：输出必须是 JSON 对象"]
    if not _obj(output, TOP_LEVEL_KEYS, "output", errors):
        return errors

    # decision_path
    dp = output["decision_path"]
    if _obj(dp, {"company", "target_customer", "investment"}, "decision_path", errors):
        company = dp["company"]
        if _ref_block(company, "decision_path.company", errors, extra_keys=("name",)):
            _text(company["name"], "decision_path.company.name", errors, nullable=True)
        target = dp["target_customer"]
        if _ref_block(
            target,
            "decision_path.target_customer",
            errors,
            extra_keys=("status", "basis"),
        ):
            _enum(
                target["status"],
                TARGET_CUSTOMER_STATUSES,
                "decision_path.target_customer.status",
                errors,
            )
            _text(target["basis"], "decision_path.target_customer.basis", errors)
        inv = dp["investment"]
        if _ref_block(
            inv, "decision_path.investment", errors, extra_keys=("route", "basis")
        ):
            _enum(
                inv["route"],
                INVESTMENT_ROUTES,
                "decision_path.investment.route",
                errors,
            )
            _text(inv["basis"], "decision_path.investment.basis", errors)

    # assessment
    assessment = output["assessment"]
    if _obj(
        assessment,
        {"purposes", "scope", "actions", "summary"},
        "assessment",
        errors,
    ):
        if _str_list(assessment["purposes"], "assessment.purposes", errors):
            for purpose in assessment["purposes"]:
                _enum(purpose, PURPOSES, "assessment.purposes[]", errors)
        _enum(assessment["scope"], SCOPES, "assessment.scope", errors)
        if _str_list(assessment["actions"], "assessment.actions", errors, min_items=1):
            for action in assessment["actions"]:
                _enum(action, ACTIONS, "assessment.actions[]", errors)
        _text(assessment["summary"], "assessment.summary", errors)

    # reasons
    reasons = output["reasons"]
    if _obj(reasons, {"support", "opposition"}, "reasons", errors):
        for bucket in ("support", "opposition"):
            rows = reasons[bucket]
            if not isinstance(rows, list):
                errors.append(f"结构错误：reasons.{bucket} 必须是数组")
                continue
            for index, row in enumerate(rows):
                path = f"reasons.{bucket}[{index}]"
                if _ref_block(
                    row, path, errors, extra_keys=("text", "kind"), refs_min_items=1
                ):
                    _text(row["text"], f"{path}.text", errors)
                    _enum(row["kind"], REASON_KINDS, f"{path}.kind", errors)

    # intervention
    intervention = output["intervention"]
    if _obj(intervention, set(INTERVENTION_KEYS), "intervention", errors):
        for key in INTERVENTION_KEYS:
            state = intervention[key]
            path = f"intervention.{key}"
            if _ref_block(state, path, errors, extra_keys=("status", "basis")):
                _enum(state["status"], INTERVENTION_STATUSES, f"{path}.status", errors)
                _text(state["basis"], f"{path}.basis", errors)

    # next_step
    step = output["next_step"]
    if step is not None:
        if _ref_block(
            step,
            "next_step",
            errors,
            extra_keys=("kind", "target", "entry", "question"),
            refs_min_items=1,
        ):
            _enum(step["kind"], NEXT_STEP_KINDS, "next_step.kind", errors)
            _text(step["target"], "next_step.target", errors)
            _text(step["entry"], "next_step.entry", errors, nullable=True)
            _text(step["question"], "next_step.question", errors)

    # change_conditions
    conditions = output["change_conditions"]
    if _obj(conditions, {"stop", "restart"}, "change_conditions", errors):
        _str_list(conditions["stop"], "change_conditions.stop", errors)
        _str_list(conditions["restart"], "change_conditions.restart", errors)

    # limitations
    _str_list(output["limitations"], "limitations", errors)

    return errors


# ── 引用与显式矛盾校验 ──────────────────────────────────────────────────


def _check_refs(value: Any, source_ids: set[str], errors: list[str]) -> None:
    if isinstance(value, dict):
        refs = value.get("refs")
        if isinstance(refs, list) and not set(refs).issubset(source_ids):
            errors.append("引用了输入中不存在的来源编号。")
        for item in value.values():
            _check_refs(item, source_ids, errors)
    elif isinstance(value, list):
        for item in value:
            _check_refs(item, source_ids, errors)


def _check_semantics(output: dict[str, Any], errors: list[str]) -> None:
    actions = set(output["assessment"]["actions"])
    path = output["decision_path"]
    step = output["next_step"]
    company_name = path["company"]["name"]
    if company_name is not None and (
        not company_name.strip() or not path["company"]["refs"]
    ):
        errors.append("具体公司名称缺少非空名称或来源依据。")
    if (
        path["target_customer"]["status"] != "unknown"
        and not path["target_customer"]["refs"]
    ):
        errors.append("目标客户属性缺少来源依据。")
    if path["investment"]["route"] == "identify_first":
        if actions & ACTIVE_ACTIONS:
            errors.append("尚在身份识别阶段却建议当前BD或推荐。")
        if step is not None and step["kind"] != "material_review":
            errors.append("身份识别任务被升级为联系客户。")
    if company_name is None and step is not None and step["kind"] == "client_contact":
        errors.append("公司身份未知却建议联系该客户。")
    if actions & NO_INVESTMENT_ACTIONS:
        if step is not None:
            errors.append("当前不主动投入却生成主动核实任务。")
        if actions & PROACTIVE_ACTIONS:
            errors.append("零投入／不主动跟进与主动动作矛盾。")
    if "stop_delivery" in actions and actions & STOP_CONFLICT_ACTIONS:
        errors.append("停止当前交付与当前推荐动作矛盾。")
    if "active_delivery" in actions and any(
        output["intervention"][key]["status"] not in {"reported", "confirmed"}
        for key in ("headhunter", "mandate")
    ):
        errors.append("重点交付缺少猎头开放或具体岗位授权依据。")
    if output["intervention"]["supplier"]["status"] == "blocked" and actions & {
        "active_delivery",
        "limited_forward",
    }:
        errors.append("供应商准入受限却建议当前推荐。")
    if any(
        state["status"] in REF_REQUIRED_STATUSES and not state["refs"]
        for state in output["intervention"].values()
    ):
        errors.append("确认／限制状态缺少来源引用。")


def validate_output(source_items: list[dict[str, Any]], output: Any) -> list[str]:
    """返回全部校验错误（结构错误优先短路；语义错误去重保序）。"""
    structure_errors = _validate_structure(output)
    if structure_errors:
        return list(dict.fromkeys(structure_errors))
    errors: list[str] = []
    source_ids = {str(item.get("id", "")) for item in source_items}
    _check_refs(output, source_ids, errors)
    _check_semantics(output, errors)
    return list(dict.fromkeys(errors))
