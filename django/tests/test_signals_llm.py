# ruff: noqa: RUF001, RUF002
"""signals LLM 节点：提示词标记 + FakeLLM lead_judgment 分发 + 输出通过校验。"""

from __future__ import annotations

import json

import pytest

from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import _parse_prompt_markers
from hrp.signals import prompts
from hrp.signals import validators


def _snapshot() -> dict[str, object]:
    return {
        "material": "某期货公司总部拟新设 AI 应用团队，公开招聘算法负责人。",
        "judgment_at": "2026-10-10",
        "client_context": "该客户属于我们想进入的目标客户。",
        "team_context": "团队擅长期货 AI 方向交付。",
        "sources": [
            {
                "id": "S1",
                "text": "某期货公司总部拟新设 AI 应用团队，公开招聘算法负责人。",
                "origin": "用户输入",
                "known_at": "2026-10-10",
            },
            {
                "id": "S2",
                "text": "该客户属于我们想进入的目标客户。",
                "origin": "用户背景",
                "known_at": "2026-10-10",
            },
            {
                "id": "S3",
                "text": "团队擅长期货 AI 方向交付。",
                "origin": "用户背景",
                "known_at": "2026-10-10",
            },
        ],
    }


def test_build_prompt_marks_node_and_input_json():
    system, user = prompts.build_prompt(_snapshot())
    assert "lead_judgment" in system
    node, payload = _parse_prompt_markers(user)
    assert node == "lead_judgment"
    assert payload["sources"][0]["id"] == "S1"
    assert "只输出" in system or "只输出一个合法 JSON" in system


def test_build_prompt_contains_reference_and_contradiction_discipline():
    system, _ = prompts.build_prompt(_snapshot())
    assert "sources" in system
    assert "refs" in system
    assert "next_step" in system
    assert "不" in system


def test_fake_llm_lead_judgment_output_passes_validator():
    system, user = prompts.build_prompt(_snapshot())
    raw = FakeLLMClient().chat_json(system, user)
    assert isinstance(raw, dict)
    assert validators.validate_output(_snapshot()["sources"], raw) == []


def test_fake_llm_lead_judgment_uses_first_source_ref():
    system, user = prompts.build_prompt(_snapshot())
    raw = FakeLLMClient().chat_json(system, user)
    assert raw["decision_path"]["investment"]["route"] == "identify_first"
    assert raw["assessment"]["actions"] == ["light_verify"]
    assert raw["next_step"]["kind"] == "material_review"
    assert raw["next_step"]["refs"] == ["S1"]
    assert raw["reasons"]["support"][0]["refs"] == ["S1"]


def test_unknown_node_still_rejected_by_fake_llm():
    with pytest.raises(LLMError):
        FakeLLMClient().chat_json(
            "system", 'NODE_KEY: unknown_node\nINPUT_JSON: {"a": 1}'
        )


def test_missing_markers_rejected():
    with pytest.raises(LLMError):
        _parse_prompt_markers("no markers here")


def test_fake_llm_output_is_deterministic():
    system, user = prompts.build_prompt(_snapshot())
    first = FakeLLMClient().chat_json(system, user)
    second = FakeLLMClient().chat_json(system, user)
    assert json.dumps(first, sort_keys=True, ensure_ascii=False) == json.dumps(
        second, sort_keys=True, ensure_ascii=False
    )
