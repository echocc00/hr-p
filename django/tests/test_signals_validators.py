# ruff: noqa: RUF001, RUF002, RUF003
"""signals 纯函数校验器：输入归一化 + 输出结构/引用/显式矛盾校验。"""

from __future__ import annotations

import copy

import pytest

from hrp.signals import validators
from hrp.signals.errors import SignalError

MATERIAL = "某期货公司总部拟新设 AI 应用团队，公开招聘算法负责人。"
CLIENT_CONTEXT = "该客户属于我们想进入的目标客户。"
TEAM_CONTEXT = "团队擅长期货 AI 方向交付。"


def _sources() -> list[dict[str, object]]:
    return [
        {
            "id": "S1",
            "text": MATERIAL,
            "origin": "用户输入",
            "known_at": None,
        },
        {
            "id": "S2",
            "text": CLIENT_CONTEXT,
            "origin": "用户背景",
            "known_at": None,
        },
    ]


def _valid_output() -> dict[str, object]:
    return {
        "decision_path": {
            "company": {"name": "申江期货股份有限公司", "refs": ["S1"]},
            "target_customer": {
                "status": "target",
                "basis": "客户背景",
                "refs": ["S2"],
            },
            "investment": {
                "route": "evaluate_bd",
                "basis": "目标客户且出现 AI 招聘信号",
                "refs": ["S1", "S2"],
            },
        },
        "assessment": {
            "purposes": ["client_entry"],
            "scope": "in_scope",
            "actions": ["light_verify"],
            "summary": "值得轻量核实",
        },
        "reasons": {
            "support": [
                {"text": "招聘算法负责人", "refs": ["S1"], "kind": "source_report"}
            ],
            "opposition": [],
        },
        "intervention": {
            "demand": {"status": "reported", "basis": "招聘公告", "refs": ["S1"]},
            "headhunter": {"status": "unknown", "basis": "", "refs": []},
            "supplier": {"status": "unknown", "basis": "", "refs": []},
            "mandate": {"status": "unknown", "basis": "", "refs": []},
        },
        "next_step": {
            "kind": "material_review",
            "target": "招聘公告",
            "entry": None,
            "question": "这家公司是谁？",
            "refs": ["S1"],
        },
        "change_conditions": {"stop": [], "restart": []},
        "limitations": ["未确认猎头合作"],
    }


# ── normalize_input ─────────────────────────────────────────────────────


def test_normalize_material_only_creates_single_source():
    data = validators.normalize_input(material=MATERIAL)
    assert data["material"] == MATERIAL
    assert data["judgment_at"] is None
    assert data["client_context"] is None
    assert data["team_context"] is None
    assert [s["id"] for s in data["sources"]] == ["S1"]
    assert data["sources"][0]["text"] == MATERIAL
    assert data["sources"][0]["origin"] == "用户输入"
    assert data["sources"][0]["known_at"] is None


def test_normalize_material_and_contexts_creates_s1_to_s3():
    data = validators.normalize_input(
        material=MATERIAL,
        judgment_at="2026-10-10",
        client_context=CLIENT_CONTEXT,
        team_context=TEAM_CONTEXT,
    )
    assert [s["id"] for s in data["sources"]] == ["S1", "S2", "S3"]
    assert [s["origin"] for s in data["sources"]] == [
        "用户输入",
        "用户背景",
        "用户背景",
    ]
    assert all(s["known_at"] == "2026-10-10" for s in data["sources"])


def test_normalize_keeps_explicit_sources():
    explicit = [
        {"id": "A1", "text": "来源甲", "origin": "公众号", "known_at": "2026-10-01"},
        {"id": "A2", "text": "来源乙", "origin": "口述", "known_at": None},
    ]
    data = validators.normalize_input(material=MATERIAL, sources=explicit)
    assert [s["id"] for s in data["sources"]] == ["A1", "A2"]
    assert data["sources"][0]["origin"] == "公众号"


def test_normalize_rejects_blank_material():
    with pytest.raises(SignalError) as exc:
        validators.normalize_input(material="   ")
    assert "线索原文" in exc.value.message


def test_normalize_rejects_missing_material():
    with pytest.raises(SignalError):
        validators.normalize_input(material=None)  # type: ignore[arg-type]


def test_normalize_rejects_duplicate_source_ids():
    explicit = [
        {"id": "S1", "text": "甲", "origin": "用户输入", "known_at": None},
        {"id": "S1", "text": "乙", "origin": "用户输入", "known_at": None},
    ]
    with pytest.raises(SignalError) as exc:
        validators.normalize_input(material=MATERIAL, sources=explicit)
    assert "编号" in exc.value.message or "唯一" in exc.value.message


def test_normalize_rejects_blank_source_text():
    explicit = [{"id": "S1", "text": "  ", "origin": "用户输入", "known_at": None}]
    with pytest.raises(SignalError):
        validators.normalize_input(material=MATERIAL, sources=explicit)


def test_normalize_rejects_extra_source_keys():
    explicit = [
        {
            "id": "S1",
            "text": "甲",
            "origin": "用户输入",
            "known_at": None,
            "password": "x",
        }
    ]
    with pytest.raises(SignalError):
        validators.normalize_input(material=MATERIAL, sources=explicit)


# ── validate_output：合法样例 ────────────────────────────────────────────


def test_validate_output_accepts_valid_sample():
    assert validators.validate_output(_sources(), _valid_output()) == []


# ── validate_output：结构 / 枚举 / 额外字段 ──────────────────────────────


def test_validate_output_rejects_missing_top_level_key():
    output = _valid_output()
    output.pop("limitations")
    errors = validators.validate_output(_sources(), output)
    assert errors
    assert any("结构错误" in e for e in errors)


def test_validate_output_rejects_extra_top_level_key():
    output = _valid_output()
    output["injected"] = True
    errors = validators.validate_output(_sources(), output)
    assert any("结构错误" in e for e in errors)


def test_validate_output_rejects_invalid_action_enum():
    output = _valid_output()
    output["assessment"]["actions"] = ["start_war"]
    errors = validators.validate_output(_sources(), output)
    assert any("结构错误" in e for e in errors)


def test_validate_output_rejects_empty_actions():
    output = _valid_output()
    output["assessment"]["actions"] = []
    errors = validators.validate_output(_sources(), output)
    assert any("结构错误" in e for e in errors)


def test_validate_output_rejects_reason_without_refs():
    output = _valid_output()
    output["reasons"]["support"] = [{"text": "无引用", "refs": [], "kind": "inference"}]
    errors = validators.validate_output(_sources(), output)
    assert any("结构错误" in e for e in errors)


def test_validate_output_rejects_next_step_without_refs():
    output = _valid_output()
    output["next_step"]["refs"] = []
    errors = validators.validate_output(_sources(), output)
    assert any("结构错误" in e for e in errors)


def test_validate_output_rejects_non_dict_output():
    errors = validators.validate_output(_sources(), ["not", "an", "object"])
    assert errors
    assert any("结构错误" in e for e in errors)


# ── validate_output：引用存在性 ─────────────────────────────────────────


def test_validate_output_rejects_unknown_ref():
    output = _valid_output()
    output["reasons"]["support"][0]["refs"] = ["S9"]
    errors = validators.validate_output(_sources(), output)
    assert "引用了输入中不存在的来源编号。" in errors


def test_validate_output_rejects_unknown_ref_in_intervention():
    output = _valid_output()
    output["intervention"]["demand"]["refs"] = ["S9"]
    errors = validators.validate_output(_sources(), output)
    assert "引用了输入中不存在的来源编号。" in errors


def test_validate_output_structure_errors_short_circuit_semantic_checks():
    output = _valid_output()
    output["decision_path"]["investment"]["route"] = "identify_first"
    output["assessment"]["actions"] = ["active_bd"]
    output["reasons"]["support"][0]["refs"] = ["S9"]
    output["limitations"] = "not-a-list"
    errors = validators.validate_output(_sources(), output)
    assert all(e.startswith("结构错误") for e in errors)
    assert "引用了输入中不存在的来源编号。" not in errors


# ── validate_output：显式矛盾 ───────────────────────────────────────────


def test_contradiction_identify_first_with_active_bd():
    output = _valid_output()
    output["decision_path"]["investment"]["route"] = "identify_first"
    output["assessment"]["actions"] = ["active_bd"]
    errors = validators.validate_output(_sources(), output)
    assert "尚在身份识别阶段却建议当前BD或推荐。" in errors


def test_contradiction_identify_first_with_limited_forward():
    output = _valid_output()
    output["decision_path"]["investment"]["route"] = "identify_first"
    output["assessment"]["actions"] = ["limited_forward"]
    errors = validators.validate_output(_sources(), output)
    assert "尚在身份识别阶段却建议当前BD或推荐。" in errors


def test_contradiction_identify_first_with_client_contact_step():
    output = _valid_output()
    output["decision_path"]["investment"]["route"] = "identify_first"
    output["assessment"]["actions"] = ["light_verify"]
    output["next_step"]["kind"] = "client_contact"
    errors = validators.validate_output(_sources(), output)
    assert "身份识别任务被升级为联系客户。" in errors


def test_contradiction_anonymous_company_client_contact():
    output = _valid_output()
    output["decision_path"]["company"] = {"name": None, "refs": []}
    output["decision_path"]["investment"]["route"] = "evaluate_bd"
    output["assessment"]["actions"] = ["light_verify"]
    output["next_step"]["kind"] = "client_contact"
    errors = validators.validate_output(_sources(), output)
    assert "公司身份未知却建议联系该客户。" in errors


def test_contradiction_company_name_without_refs():
    output = _valid_output()
    output["decision_path"]["company"] = {"name": "申江期货", "refs": []}
    errors = validators.validate_output(_sources(), output)
    assert "具体公司名称缺少非空名称或来源依据。" in errors


def test_contradiction_target_customer_without_refs():
    output = _valid_output()
    output["decision_path"]["target_customer"]["refs"] = []
    errors = validators.validate_output(_sources(), output)
    assert "目标客户属性缺少来源依据。" in errors


def test_contradiction_zero_investment_with_next_step():
    output = _valid_output()
    output["assessment"]["actions"] = ["zero_investment"]
    errors = validators.validate_output(_sources(), output)
    assert "当前不主动投入却生成主动核实任务。" in errors


def test_contradiction_zero_investment_with_proactive_action():
    output = _valid_output()
    output["assessment"]["actions"] = ["zero_investment", "active_bd"]
    errors = validators.validate_output(_sources(), output)
    assert "零投入／不主动跟进与主动动作矛盾。" in errors


def test_contradiction_no_active_followup_with_light_verify():
    output = _valid_output()
    output["assessment"]["actions"] = ["no_active_followup", "light_verify"]
    errors = validators.validate_output(_sources(), output)
    assert "零投入／不主动跟进与主动动作矛盾。" in errors


def test_contradiction_stop_delivery_with_active_delivery():
    output = _valid_output()
    output["assessment"]["actions"] = ["stop_delivery", "active_delivery"]
    errors = validators.validate_output(_sources(), output)
    assert "停止当前交付与当前推荐动作矛盾。" in errors


def test_contradiction_active_delivery_without_headhunter_or_mandate():
    output = _valid_output()
    output["assessment"]["actions"] = ["active_delivery"]
    errors = validators.validate_output(_sources(), output)
    assert "重点交付缺少猎头开放或具体岗位授权依据。" in errors


def test_active_delivery_with_headhunter_and_mandate_passes():
    output = _valid_output()
    output["assessment"]["actions"] = ["active_delivery"]
    output["intervention"]["headhunter"] = {
        "status": "confirmed",
        "basis": "公告",
        "refs": ["S1"],
    }
    output["intervention"]["mandate"] = {
        "status": "reported",
        "basis": "口述",
        "refs": ["S2"],
    }
    assert validators.validate_output(_sources(), output) == []


def test_contradiction_supplier_blocked_with_active_delivery():
    output = _valid_output()
    output["assessment"]["actions"] = ["active_delivery"]
    output["intervention"]["headhunter"] = {
        "status": "confirmed",
        "basis": "公告",
        "refs": ["S1"],
    }
    output["intervention"]["mandate"] = {
        "status": "reported",
        "basis": "口述",
        "refs": ["S2"],
    }
    output["intervention"]["supplier"] = {
        "status": "blocked",
        "basis": "准入受限",
        "refs": ["S1"],
    }
    errors = validators.validate_output(_sources(), output)
    assert "供应商准入受限却建议当前推荐。" in errors


def test_contradiction_reported_state_without_refs():
    output = _valid_output()
    output["intervention"]["demand"] = {
        "status": "reported",
        "basis": "口述",
        "refs": [],
    }
    errors = validators.validate_output(_sources(), output)
    assert "确认／限制状态缺少来源引用。" in errors


def test_contradiction_errors_are_deduplicated():
    output = _valid_output()
    output["assessment"]["actions"] = ["zero_investment", "active_bd"]
    errors = validators.validate_output(_sources(), output)
    assert len(errors) == len(set(errors))


def test_valid_output_is_not_mutated_by_validator():
    output = _valid_output()
    snapshot = copy.deepcopy(output)
    validators.validate_output(_sources(), output)
    assert output == snapshot
