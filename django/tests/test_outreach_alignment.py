# ruff: noqa: RUF001, RUF003
from __future__ import annotations

import copy

import pytest

from hrp.integrations.llm import ModelOutputError
from hrp.outreach import alignment
from hrp.outreach.constants import ANGLE_MAX
from hrp.outreach.constants import BODY_MAX
from hrp.outreach.constants import CTA_MAX
from hrp.outreach.constants import SUBJECT_MAX

FACTS = [
    {
        "id": "F1",
        "title": "公开演讲：电池寿命预测模型",
        "content": "在峰会分享电池寿命预测模型，强调工程落地与线上验证。",
        "source_url": "https://example.com/news/f1",
        "credibility": "high",
    },
    {
        "id": "F2",
        "title": "开源项目 batlife",
        "content": "GitHub 开源电池寿命预测项目，1200+ star。",
        "source_url": "https://github.com/linjia-demo/batlife",
        "credibility": "medium",
    },
]


def _raw() -> dict:
    return {
        "touches": [
            {
                "round_no": 1,
                "angle": "事实切入",
                "subject": "标题一",
                "subject_alt": "备选一",
                "body": "正文一",
                "cta": "回复一个时间",
                "basis_fact_ids": ["F1"],
            },
            {
                "round_no": 2,
                "angle": "社交跟进",
                "subject": "社交不应有标题",
                "subject_alt": "社交备选",
                "body": "正文二",
                "cta": "这里回我",
                "basis_fact_ids": ["F1", "F999", "F1"],
            },
            {
                "round_no": 3,
                "angle": "补充价值",
                "subject": "标题三",
                "subject_alt": "备选三",
                "body": "正文三",
                "cta": "回复时间",
                "basis_fact_ids": ["F2"],
            },
            {
                "round_no": 4,
                "angle": "收尾",
                "subject": "标题四",
                "subject_alt": "备选四",
                "body": "正文四",
                "cta": "随时回我",
                "basis_fact_ids": [],
            },
        ]
    }


def test_align_valid_output_derives_basis_from_facts():
    result = alignment.align_llm_touches(_raw(), FACTS)
    assert [item["round_no"] for item in result] == [1, 2, 3, 4]
    assert [item["day_offset"] for item in result] == [1, 3, 5, 7]
    assert [item["channel"] for item in result] == ["email", "social", "email", "email"]
    assert [item["goal"] for item in result] == [
        "初次触达",
        "换渠道跟进",
        "补充价值",
        "收尾轻推",
    ]
    first = result[0]
    assert first["basis"] == [
        {
            "fact_id": "F1",
            "title": FACTS[0]["title"],
            "excerpt": FACTS[0]["content"][:160],
            "url": FACTS[0]["source_url"],
            "credibility": "high",
        }
    ]
    # 社交轮忽略标题；F999 不在白名单、重复 F1 去重
    second = result[1]
    assert second["subject"] == ""
    assert second["subject_alt"] == ""
    assert [b["fact_id"] for b in second["basis"]] == ["F1"]
    third = result[2]
    assert [b["fact_id"] for b in third["basis"]] == ["F2"]
    fourth = result[3]
    assert fourth["basis"] == []
    # 输出字段白名单（不含模型越权字段）
    assert set(first) == {
        "round_no",
        "day_offset",
        "channel",
        "goal",
        "angle",
        "subject",
        "subject_alt",
        "body",
        "cta",
        "basis",
    }


def test_align_ignores_model_invented_basis_text():
    raw = _raw()
    raw["touches"][0]["basis"] = [
        {
            "fact_id": "F1",
            "title": "模型编造标题",
            "excerpt": "编造摘要",
            "url": "https://evil.example.com",
        }
    ]
    result = alignment.align_llm_touches(raw, FACTS)
    basis = result[0]["basis"]
    assert basis[0]["title"] == FACTS[0]["title"]
    assert basis[0]["excerpt"] == FACTS[0]["content"][:160]
    assert basis[0]["url"] == FACTS[0]["source_url"]


def test_align_no_facts_yields_empty_basis():
    result = alignment.align_llm_touches(_raw(), [])
    for item in result:
        assert item["basis"] == []


def test_align_string_basis_id_and_basis_cap():
    facts = [
        {
            "id": f"F{index}",
            "title": f"事实{index}",
            "content": f"内容{index}",
            "source_url": f"https://example.com/{index}",
            "credibility": "low",
        }
        for index in range(1, 6)
    ]
    raw = _raw()
    raw["touches"][0]["basis_fact_ids"] = ["F1", "F2", "F3", "F4", "F5"]
    raw["touches"][1]["basis_fact_ids"] = "F2"
    raw["touches"][2]["basis_fact_ids"] = "not-a-list-unknown"
    raw["touches"][3]["basis_fact_ids"] = None
    result = alignment.align_llm_touches(raw, facts)
    assert [b["fact_id"] for b in result[0]["basis"]] == ["F1", "F2", "F3"]
    assert [b["fact_id"] for b in result[1]["basis"]] == ["F2"]
    assert result[2]["basis"] == []
    assert result[3]["basis"] == []


def test_align_truncates_overlong_fields_and_falls_back():
    raw = _raw()
    raw["touches"][0]["angle"] = "角" * 300
    raw["touches"][0]["subject"] = "标" * 300
    raw["touches"][0]["body"] = "文" * 5000
    raw["touches"][0]["cta"] = "C" * 300
    raw["touches"][1]["angle"] = "   "
    raw["touches"][1]["cta"] = ""
    result = alignment.align_llm_touches(raw, FACTS)
    assert len(result[0]["angle"]) == ANGLE_MAX
    assert len(result[0]["subject"]) == SUBJECT_MAX
    assert len(result[0]["body"]) == BODY_MAX
    assert len(result[0]["cta"]) == CTA_MAX
    assert result[1]["angle"] == "换渠道跟进"
    assert result[1]["cta"] == "方便的话在这里回我一句，我发您详细一点的信息。"


@pytest.mark.parametrize(
    "mutator",
    [
        lambda raw: raw.clear(),
        lambda raw: raw.__setitem__("touches", "not-a-list"),
        lambda raw: raw["touches"].pop(),
        lambda raw: raw["touches"].__setitem__(1, "not-a-dict"),
        lambda raw: raw["touches"][1].__setitem__("round_no", 1),
        lambda raw: raw["touches"][0].__setitem__("round_no", 9),
        lambda raw: raw["touches"][0].pop("round_no"),
        lambda raw: raw["touches"][0].__setitem__("subject", "  "),
        lambda raw: raw["touches"][0].pop("subject"),
        lambda raw: raw["touches"][0].__setitem__("body", " "),
        lambda raw: raw["touches"][1].__setitem__("body", ""),
    ],
)
def test_align_rejects_invalid_structure(mutator):
    raw = _raw()
    mutator(raw)
    with pytest.raises(ModelOutputError):
        alignment.align_llm_touches(raw, FACTS)


def test_align_ignores_status_fields_and_does_not_mutate_input():
    raw = _raw()
    raw["status"] = "confirmed"
    raw["sequence_status"] = "confirmed"
    for item in raw["touches"]:
        item["status"] = "sent"
        item["confirmed"] = True
    snapshot = copy.deepcopy(raw)
    result = alignment.align_llm_touches(raw, FACTS)
    assert raw == snapshot
    for item in result:
        assert "status" not in item
        assert "confirmed" not in item


def test_align_email_channel_on_round_two_requires_subject():
    specs = [dict(spec) for spec in alignment.default_round_specs()]
    specs[1]["channel"] = "email"
    raw = _raw()
    raw["touches"][1]["subject"] = ""
    with pytest.raises(ModelOutputError) as exc_info:
        alignment.align_llm_touches(raw, FACTS, specs)
    assert "邮件缺少标题" in str(exc_info.value)
    raw["touches"][1]["subject"] = "回落邮件标题"
    raw["touches"][1]["subject_alt"] = "回落备选"
    result = alignment.align_llm_touches(raw, FACTS, specs)
    assert result[1]["channel"] == "email"
    assert result[1]["subject"] == "回落邮件标题"
    assert result[1]["subject_alt"] == "回落备选"
