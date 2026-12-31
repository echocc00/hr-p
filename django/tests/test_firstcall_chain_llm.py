# ruff: noqa: PLR2004
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from hrp.firstcall import alignment
from hrp.firstcall import constants
from hrp.firstcall import prompts
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import OpenAICompatibleClient
from hrp.integrations.llm import get_llm_client


def _resume_payload() -> dict:
    return {
        "candidate": {"name": "张三", "company": "某科技", "position": "后端工程师"},
        "resume_text": "五年后端经验\n负责支付核心服务",
        "jd_text": "负责核心服务设计与交付",
        "sources": [],
    }


def _materials() -> list[dict]:
    return [
        {
            "source_id": "S1",
            "source_type": "web_person",
            "title": "公开报道",
            "url": "https://example.com/a",
            "content": "主导过核心系统重构",
            "credibility": "高",
        }
    ]


def _web_payload() -> dict:
    return {
        "candidate": {"name": "张三"},
        "materials": _materials(),
        "jd_text": "负责核心服务设计与交付",
    }


def _analysis_payload() -> dict:
    return {
        "candidate": {"name": "张三"},
        "upstream": {
            "resume_analysis": {
                "candidate_snapshot": "某科技后端工程师",
                "career_problem_type": "正常看机会",
                "career_problem_reason": "稳定",
                "call_goal": "先建深度链接",
                "goal_reason": "先了解",
                "facts": [
                    {"id": "R1", "source": "简历", "content": "五年后端", "value": ""}
                ],
                "notice_points": [],
            },
            "web_research": {
                "facts": [
                    {
                        "id": "W1",
                        "source_id": "S1",
                        "source_type": "web_person",
                        "title": "公开报道",
                        "url": "",
                        "content": "主导重构",
                        "value": "",
                        "credibility": "高",
                    }
                ]
            },
        },
        "valid_fact_ids": ["R1", "W1"],
    }


def _talking_points_payload() -> dict:
    analysis = alignment.align_analysis(
        FakeLLMClient().chat_json(
            *prompts.build_prompt("analysis", _analysis_payload())
        ),
        {"R1", "W1"},
    )
    return {
        "candidate": {"name": "张三"},
        "upstream": {
            "resume_analysis": _analysis_payload()["upstream"]["resume_analysis"],
            "web_research": _analysis_payload()["upstream"]["web_research"],
            "analysis": analysis,
        },
        "valid_fact_ids": ["R1", "W1"],
    }


def _script_payload() -> dict:
    raw_points = alignment.align_talking_points(
        FakeLLMClient().chat_json(
            *prompts.build_prompt("talking_points", _talking_points_payload())
        ),
        {"R1", "W1"},
    )
    return {
        "candidate": {"name": "张三"},
        "upstream": {"talking_points": raw_points},
        "valid_point_keys": sorted(constants.POINT_KEYS),
    }


def test_fake_client_produces_alignable_output_for_all_nodes():
    client = FakeLLMClient()

    out1 = client.chat_json(*prompts.build_prompt("resume_analysis", _resume_payload()))
    aligned1 = alignment.align_resume_analysis(out1)
    assert aligned1["candidate_snapshot"]
    assert [f["id"] for f in aligned1["facts"]] == ["R1", "R2"]

    out2 = client.chat_json(*prompts.build_prompt("web_research", _web_payload()))
    aligned2 = alignment.align_web_research(out2, _materials())
    assert [f["id"] for f in aligned2["facts"]] == ["W1"]
    assert aligned2["facts"][0]["credibility"] == "高"

    out3 = client.chat_json(*prompts.build_prompt("analysis", _analysis_payload()))
    aligned3 = alignment.align_analysis(out3, {"R1", "W1"})
    assert len(aligned3["motivations"]) == 10
    assert len(aligned3["resistances"]) == 10
    assert all(p["verdict"] == "待确认" for p in aligned3["motivations"])
    assert aligned3["entry_points"][0]["script"]

    out4 = client.chat_json(
        *prompts.build_prompt("talking_points", _talking_points_payload())
    )
    aligned4 = alignment.align_talking_points(out4, {"R1", "W1"})
    assert [c["key"] for c in aligned4["closing_checks"]] == ["C1", "C2", "C3", "C4"]
    assert all(
        p["verdict"] == "待确认"
        for p in aligned4["motivations"] + aligned4["resistances"]
    )

    out5 = client.chat_json(*prompts.build_prompt("script", _script_payload()))
    aligned5 = alignment.align_script(out5, constants.POINT_KEYS)
    assert aligned5["opening_30s"]
    assert aligned5["structured_pitch"]
    assert aligned5["motivation_probes"]
    assert aligned5["resistance_reframes"]
    assert aligned5["objection_handling"]


@pytest.mark.parametrize("node", constants.NODE_ORDER)
def test_prompts_include_markers_and_template(node):
    system, user = prompts.build_prompt(node, {"candidate": {"name": "张三"}})
    assert system
    assert f"NODE_KEY: {node}" in user
    assert "INPUT_JSON:" in user
    if node in ("analysis", "talking_points", "script"):
        assert "M1" in user
        assert "M10" in user
        assert "R1" in user
        assert "R10" in user
    if node == "talking_points":
        assert "C1" in user
        assert "C4" in user


def test_fake_client_rejects_prompt_without_markers():
    with pytest.raises(LLMError):
        FakeLLMClient().chat_json("sys", "no markers here")
    with pytest.raises(LLMError):
        FakeLLMClient().chat_json("sys", "NODE_KEY: unknown\nINPUT_JSON: {}")


class _FakeResponse:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            data, self._data = self._data, b""
            return data
        data, self._data = self._data[:size], self._data[size:]
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _gateway_payload(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_openai_client_sends_request_and_parses_fenced_json(monkeypatch):
    captured: dict = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        content = '```json\n{"ok": true}\n```'
        return _FakeResponse(_gateway_payload(content))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAICompatibleClient(
        "http://gateway.test/v1/",
        api_key="sk-test",
        model="m-1",
        timeout=12.0,
    )
    result = client.chat_json("sys", "user")
    assert result == {"ok": True}
    assert captured["url"] == "http://gateway.test/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-test"
    assert captured["body"]["model"] == "m-1"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert captured["body"]["messages"][1] == {"role": "user", "content": "user"}
    assert captured["timeout"] == 12.0


def test_openai_client_raises_readable_error_on_http_500(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 500, "Server Error", None, io.BytesIO(b"secret-body")
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAICompatibleClient("http://gateway.test/v1")
    with pytest.raises(LLMError) as exc_info:
        client.chat_json("sys", "user")
    assert "HTTP 500" in str(exc_info.value)
    assert "secret-body" not in str(exc_info.value)


def test_openai_client_raises_readable_error_on_timeout(monkeypatch):
    def fake_urlopen(request, timeout=None):
        msg = "timed out"
        raise TimeoutError(msg)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAICompatibleClient("http://gateway.test/v1")
    with pytest.raises(LLMError) as exc_info:
        client.chat_json("sys", "user")
    assert "超时" in str(exc_info.value) or "失败" in str(exc_info.value)


def test_openai_client_rejects_non_json_and_non_object(monkeypatch):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=None: _FakeResponse(_gateway_payload("not json")),
    )
    client = OpenAICompatibleClient("http://gateway.test/v1")
    with pytest.raises(LLMError):
        client.chat_json("sys", "user")

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=None: _FakeResponse(_gateway_payload("[1, 2]")),
    )
    with pytest.raises(LLMError):
        client.chat_json("sys", "user")


def test_get_llm_client_switches_by_env(monkeypatch):
    monkeypatch.delenv("HRP_LLM_BASE_URL", raising=False)
    assert isinstance(get_llm_client(), FakeLLMClient)

    monkeypatch.setenv("HRP_LLM_BASE_URL", "http://gateway.test/v1")
    monkeypatch.setenv("HRP_LLM_API_KEY", "sk-env")
    monkeypatch.setenv("HRP_LLM_MODEL", "env-model")
    monkeypatch.setenv("HRP_LLM_TIMEOUT", "7")
    client = get_llm_client()
    assert isinstance(client, OpenAICompatibleClient)
    assert client.base_url == "http://gateway.test/v1"
    assert client.model == "env-model"
    assert client.timeout == 7.0
