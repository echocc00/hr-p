# ruff: noqa: RUF001, RUF002, RUF003, PLR2004
from __future__ import annotations

import re
from pathlib import Path

import pytest

from hrp.firstcall import alignment
from hrp.firstcall import constants
from hrp.integrations.llm import ModelOutputError

TEMPLATE_DOC = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "双三角"
    / "模板-首轮深度沟通要点-v1.md"
)


def _template_doc_text() -> str:
    return TEMPLATE_DOC.read_text(encoding="utf-8")


def test_template_points_match_v1_doc():
    """常量必须与模板 v1 文档逐字一致（防手抄漂移）。"""
    doc = _template_doc_text()

    # 动力点：文档标题为 "## 动力 N · 名称"
    mot_in_doc = re.findall(r"^## 动力 (\d+) · (.+)$", doc, flags=re.MULTILINE)
    assert len(mot_in_doc) == 10
    assert [(f"M{num}", name.strip()) for num, name in mot_in_doc] == list(
        constants.MOTIVATION_POINTS
    )

    res_in_doc = re.findall(r"^## 阻力 (\d+) · (.+)$", doc, flags=re.MULTILINE)
    assert len(res_in_doc) == 10
    assert [(f"R{num}", name.strip()) for num, name in res_in_doc] == list(
        constants.RESISTANCE_POINTS
    )

    # 必确认四项：文档 5.1 表格里 "| 1 | 可入职时间点 |"
    closing_in_doc = re.findall(
        r"^\| (\d) \| (可入职时间点|决策人 / 决策链|在面机会（含优先级与时间表）|"
        r"薪酬：当前值 / 期望区间 / 让步边界) \|",
        doc,
        flags=re.MULTILINE,
    )
    assert len(closing_in_doc) == 4
    assert [(f"C{num}", name) for num, name in closing_in_doc] == list(
        constants.CLOSING_CHECKS
    )


def test_enums_and_limits():
    assert constants.VERDICTS == ("命中", "排除", "待确认")
    assert constants.DEFAULT_VERDICT == "待确认"
    assert constants.STRENGTHS == ("强", "中", "弱")
    assert constants.CAREER_PROBLEM_TYPES == (
        "职业转型",
        "跃迁到更高价值场景",
        "公司合并/变动导致的被迫求职",
        "正常看机会",
        "其他",
    )
    assert constants.CALL_GOALS == ("直接推荐", "先建深度链接", "边聊边判断")
    assert constants.SOURCE_TYPES == (
        "web_person",
        "web_company",
        "market",
        "internal",
        "social_platform",
        "other",
    )
    assert constants.SOURCE_TYPE_LABELS["social_platform"] == "社交平台"
    assert constants.CREDIBILITIES == ("高", "中", "低")
    expected_keys = {
        *(f"M{i}" for i in range(1, 11)),
        *(f"R{i}" for i in range(1, 11)),
    }
    assert expected_keys == constants.POINT_KEYS


# ── 节点 1：resume_analysis ────────────────────────────────────────────────


def test_align_resume_analysis_renumbers_facts_and_normalizes_enums():
    out = {
        "candidate_snapshot": "某科技后端工程师",
        "career_problem_type": "不存在的类型",
        "career_problem_reason": "职责变化",
        "call_goal": "不存在的目标",
        "goal_reason": "先了解",
        "facts": [
            {"id": "F1", "content": " 五年后端经验 ", "value": "判断稳定性"},
            {"id": "F2", "content": "", "value": "应丢弃"},
            {"id": "F3", "content": "负责支付服务", "value": "判断业务含金量"},
            "not-a-dict",
        ],
        "notice_points": ["先听再问", ""],
    }
    aligned = alignment.align_resume_analysis(out)
    assert aligned["candidate_snapshot"] == "某科技后端工程师"
    assert aligned["career_problem_type"] == "其他"
    assert aligned["call_goal"] == "边聊边判断"
    assert [f["id"] for f in aligned["facts"]] == ["R1", "R2"]
    assert all(f["source"] == "简历" for f in aligned["facts"])
    assert aligned["facts"][0]["content"] == "五年后端经验"
    assert aligned["notice_points"] == ["先听再问"]


def test_align_resume_analysis_requires_snapshot_and_dict():
    with pytest.raises(ModelOutputError):
        alignment.align_resume_analysis("not dict")
    with pytest.raises(ModelOutputError):
        alignment.align_resume_analysis({"candidate_snapshot": "  "})


# ── 节点 2：web_research ───────────────────────────────────────────────────


MATERIALS = [
    {
        "source_id": "S1",
        "source_type": "web_person",
        "title": "公开报道",
        "url": "https://example.com/a",
        "credibility": "高",
    },
    {
        "source_id": "S2",
        "source_type": "internal",
        "title": "内线消息",
        "url": "",
        "credibility": "中",
    },
]


def test_align_web_research_drops_unknown_source_and_overrides_fields():
    out = {
        "facts": [
            {
                "id": "X1",
                "source_id": "S1",
                "source_type": "内线/转介绍",
                "title": "模型乱写标题",
                "url": "https://evil.example.com",
                "credibility": "低",
                "content": "主导过核心系统重构",
                "value": "切入个人成果",
            },
            {
                "id": "X2",
                "source_id": "S99",
                "content": "来源不存在",
                "value": "应丢弃",
            },
            {
                "id": "X3",
                "source_id": "S2",
                "content": "  ",
                "value": "空内容应丢弃",
            },
            {
                "id": "X4",
                "source_id": "S2",
                "content": "团队近期有调整",
                "value": "判断推力",
            },
        ]
    }
    aligned = alignment.align_web_research(out, MATERIALS)
    assert [f["id"] for f in aligned["facts"]] == ["W1", "W2"]
    first = aligned["facts"][0]
    assert first["source_id"] == "S1"
    assert first["source_type"] == "web_person"
    assert first["title"] == "公开报道"
    assert first["url"] == "https://example.com/a"
    assert first["credibility"] == "高"
    second = aligned["facts"][1]
    assert second["source_type"] == "internal"
    assert second["title"] == "内线消息"
    assert second["credibility"] == "中"


def test_align_web_research_requires_facts_list():
    with pytest.raises(ModelOutputError):
        alignment.align_web_research({}, MATERIALS)
    with pytest.raises(ModelOutputError):
        alignment.align_web_research({"facts": "oops"}, MATERIALS)


# ── 节点 3 / 4：模板点对齐 ─────────────────────────────────────────────────


def _points(keys: list[str]) -> list[dict]:
    return [
        {
            "key": key,
            "name": "模型乱写名称",
            "prediction": f"预判{key}",
            "basis_fact_ids": ["R1", "NOPE"],
            "light_question": "轻问",
            "deep_question": "深问",
            "hit_signal": "信号",
            "leverage": "抓手",
            "elimination": "消除",
            "verdict": "命中",
            "strength": "强",
            "evidence": "模型臆测",
        }
        for key in keys
    ]


def _base_analysis_out(**overrides):
    out = {
        "entry_points": [
            {
                "priority": 1,
                "type": "个人成果",
                "basis_fact_ids": ["W1", "BAD"],
                "script": "看到您主导过核心系统重构",
            }
        ],
        "motivations": _points([f"M{i}" for i in range(1, 11)]),
        "resistances": _points([f"R{i}" for i in range(1, 11)]),
        "notice_points": ["不要一上来推职位"],
    }
    out.update(overrides)
    return out


def test_align_analysis_forces_template_and_resets_verdict():
    out = _base_analysis_out()
    aligned = alignment.align_analysis(out, {"R1", "W1"})
    assert [p["key"] for p in aligned["motivations"]] == [f"M{i}" for i in range(1, 11)]
    assert [p["key"] for p in aligned["resistances"]] == [f"R{i}" for i in range(1, 11)]
    assert aligned["motivations"][0]["name"] == constants.MOTIVATION_POINTS[0][1]
    assert aligned["resistances"][9]["name"] == constants.RESISTANCE_POINTS[9][1]
    for p in aligned["motivations"] + aligned["resistances"]:
        assert p["verdict"] == "待确认"
        assert p["strength"] == ""
        assert p["evidence"] == ""
        assert p["basis_fact_ids"] == ["R1"]
        assert p["basis_status"] == "有依据"
    ep = aligned["entry_points"][0]
    assert ep["priority"] == 1
    assert ep["basis_fact_ids"] == ["W1"]
    assert ep["basis_status"] == "有依据"


def test_align_analysis_marks_basis_pending_when_no_valid_facts():
    out = _base_analysis_out()
    for p in out["motivations"] + out["resistances"] + out["entry_points"]:
        p["basis_fact_ids"] = ["NOPE"]
    aligned = alignment.align_analysis(out, {"R1"})
    for p in aligned["motivations"] + aligned["resistances"]:
        assert p["basis_fact_ids"] == []
        assert p["basis_status"] == "待核实"
    assert aligned["entry_points"][0]["basis_status"] == "待核实"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda out: out["motivations"].pop(),  # 缺 M10
        lambda out: out["motivations"].__setitem__(
            0, out["motivations"][0] | {"key": "M99"}
        ),
        lambda out: out["motivations"].__setitem__(
            1, out["motivations"][1] | {"key": "M1"}
        ),
        lambda out: out["resistances"].pop(0),
    ],
)
def test_align_analysis_rejects_bad_template_keys(mutate):
    out = _base_analysis_out()
    mutate(out)
    with pytest.raises(ModelOutputError):
        alignment.align_analysis(out, {"R1"})


def test_align_analysis_requires_entry_point_script():
    out = _base_analysis_out(entry_points=[{"priority": 1, "script": "  "}])
    with pytest.raises(ModelOutputError):
        alignment.align_analysis(out, {"R1"})


def test_align_analysis_caps_entry_points_at_three():
    out = _base_analysis_out(
        entry_points=[
            {
                "priority": i,
                "type": "简历问题",
                "script": f"脚本{i}",
                "basis_fact_ids": [],
            }
            for i in range(1, 5)
        ]
    )
    aligned = alignment.align_analysis(out, set())
    assert [ep["priority"] for ep in aligned["entry_points"]] == [1, 2, 3]


def _base_talking_points_out(**overrides):
    out = {
        "candidate_snapshot": "候选人速览",
        "career_problem_type": "正常看机会",
        "career_problem_reason": "理由",
        "call_goal": "先建深度链接",
        "goal_reason": "目标理由",
        "entry_points": [
            {
                "priority": 1,
                "type": "个人成果",
                "basis_fact_ids": ["W1"],
                "script": "看到您的研究",
            }
        ],
        "motivations": _points([f"M{i}" for i in range(1, 11)]),
        "resistances": _points([f"R{i}" for i in range(1, 11)]),
        "closing_checks": [
            {
                "key": f"C{i}",
                "name": "乱写",
                "question": f"问法{i}",
                "answer_hint": "提示",
            }
            for i in range(1, 5)
        ],
        "notice_points": ["注意合规"],
    }
    out.update(overrides)
    return out


def test_align_talking_points_forces_closing_and_resets_verdict():
    aligned = alignment.align_talking_points(_base_talking_points_out(), {"W1"})
    assert [c["key"] for c in aligned["closing_checks"]] == ["C1", "C2", "C3", "C4"]
    assert [c["name"] for c in aligned["closing_checks"]] == [
        name for _key, name in constants.CLOSING_CHECKS
    ]
    assert aligned["career_problem_type"] == "正常看机会"
    assert aligned["call_goal"] == "先建深度链接"
    for p in aligned["motivations"] + aligned["resistances"]:
        assert p["verdict"] == "待确认"
        assert p["strength"] == ""
        assert p["evidence"] == ""


def test_align_talking_points_rejects_bad_closing():
    out = _base_talking_points_out()
    out["closing_checks"] = out["closing_checks"][:3]
    with pytest.raises(ModelOutputError):
        alignment.align_talking_points(out, {"W1"})

    out = _base_talking_points_out()
    out["closing_checks"][0]["question"] = "  "
    with pytest.raises(ModelOutputError):
        alignment.align_talking_points(out, {"W1"})


def test_align_talking_points_normalizes_enums():
    out = _base_talking_points_out(career_problem_type="???", call_goal="???")
    aligned = alignment.align_talking_points(out, set())
    assert aligned["career_problem_type"] == "其他"
    assert aligned["call_goal"] == "边聊边判断"


# ── 节点 5：script ─────────────────────────────────────────────────────────


def _base_script_out(**overrides):
    out = {
        "opening_30s": "开场不卖职位",
        "entry": "切入脚本",
        "transition": "过渡到排查",
        "motivation_probes": [
            {"key": "M1", "probe": "薪酬怎么权衡"},
            {"key": "M99", "probe": "未知 key 丢弃"},
            {"key": "M2", "probe": "  "},
        ],
        "resistance_reframes": [
            {"key": "R1", "reframe": "总包结构可以谈"},
            {"key": "R99", "reframe": "丢弃"},
        ],
        "objection_handling": [
            {"candidate_says": "只是看看", "response": "先接住"},
            {"candidate_says": "", "response": "丢弃"},
        ],
        "closing_next_step": "收尾与下一步",
        "structured_pitch": "结构化岗位推荐话术",
    }
    out.update(overrides)
    return out


def test_align_script_cleans_unknown_keys_and_keeps_required_fields():
    aligned = alignment.align_script(_base_script_out(), constants.POINT_KEYS)
    assert aligned["opening_30s"] == "开场不卖职位"
    assert aligned["motivation_probes"] == [{"key": "M1", "probe": "薪酬怎么权衡"}]
    assert aligned["resistance_reframes"] == [
        {"key": "R1", "reframe": "总包结构可以谈"}
    ]
    assert aligned["objection_handling"] == [
        {"candidate_says": "只是看看", "response": "先接住"}
    ]
    assert aligned["structured_pitch"] == "结构化岗位推荐话术"


@pytest.mark.parametrize(
    "field",
    ["opening_30s", "entry", "transition", "closing_next_step", "structured_pitch"],
)
def test_align_script_rejects_missing_required_field(field):
    out = _base_script_out(**{field: "  "})
    with pytest.raises(ModelOutputError):
        alignment.align_script(out, constants.POINT_KEYS)


def test_align_script_rejects_non_dict():
    with pytest.raises(ModelOutputError):
        alignment.align_script(["nope"], constants.POINT_KEYS)
