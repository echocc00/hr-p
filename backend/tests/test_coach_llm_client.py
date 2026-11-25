"""LLM 网关客户端单元测试。

**全部 mock HTTP 层**（``app.plugin.module_coach.llm.client.httpx.AsyncClient``），
测试里不会真连任何模型端点 —— Task 4 是第一个依赖外部服务的模块。

覆盖六组：

1. **装配** —— 请求体（model / messages / response_format）、请求头、URL 拼装；
2. **端点选择（裁决 C 的两个分支）** —— 配了 ``LITELLM_BASE_URL`` 走 LiteLLM 网关；
   没配则退回底座 ``OPENAI_BASE_URL``；
3. **档位 → 模型名（裁决 B）** —— fast / default 各取各的模型名，模型名不写死在代码里；
4. **重试** —— 结构化输出不合法时按配置的次数重试；用尽后抛业务异常；
5. **失败形态** —— 端点未配置 / 模型名未配置 / 网关不可达 / 网关返回错误码 /
   响应结构不符合协议 —— 一律抛 ``CustomException``，**不静默降级**；
6. **密钥边界** —— 只读底座 ``settings.OPENAI_API_KEY``，业务层不另造密钥配置。
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.plugin.module_coach.llm.client import LLMClient
from app.plugin.module_coach.llm.schema import SimpleAnswer
from app.plugin.module_coach.setting import coach_settings

# 测试用的假端点与假模型名（都不指向真实服务）
GATEWAY_BASE_URL = "http://litellm-gateway:4000/v1"
OPENAI_BASE_URL = "https://openai-compatible.example.com/v1"
DEFAULT_MODEL = "coach-default-model"
FAST_MODEL = "coach-fast-model"
BASE_OPENAI_MODEL = "base-openai-model"
TEST_API_KEY = "test-gateway-key"


class _FakeResponse:
    """``httpx.Response`` 的最小替身。"""

    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        """返回预置的响应体（预置为异常时抛出，模拟非法 JSON）。"""
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    @property
    def text(self) -> str:
        """返回响应体文本。"""
        if isinstance(self._payload, Exception):
            return str(self._payload)
        return json.dumps(self._payload, ensure_ascii=False)


def _completion_payload(content: str) -> _FakeResponse:
    """构造 OpenAI 兼容的 chat/completions 响应。"""
    return _FakeResponse({"choices": [{"message": {"role": "assistant", "content": content}}]})


class _FakeHttp:
    """记录型 HTTP 替身：收集调用、按序返回预置响应。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.responses: list[Any] = []

    def respond(self, *responses: Any) -> None:
        """预置响应（可以是 ``_FakeResponse`` 或要抛出的异常实例）。"""
        self.responses = list(responses)

    @property
    def call_count(self) -> int:
        """已发起的请求数。"""
        return len(self.calls)


class _FakeAsyncClient:
    """``httpx.AsyncClient`` 的替身。"""

    def __init__(self, fake: _FakeHttp, init_kwargs: dict[str, Any]) -> None:
        self._fake = fake
        self._init_kwargs = init_kwargs

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *exc_info: Any) -> bool:
        return False

    async def post(self, url: str, headers: dict[str, str] | None = None, json: Any = None) -> _FakeResponse:
        """记录请求并返回预置响应。"""
        self._fake.calls.append(
            {
                "url": url,
                "headers": dict(headers or {}),
                "body": json,
                "client_kwargs": self._init_kwargs,
            }
        )
        index = len(self._fake.calls) - 1
        if index >= len(self._fake.responses):
            raise AssertionError(f"未预置第 {index + 1} 次响应")
        item = self._fake.responses[index]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake_http(monkeypatch: pytest.MonkeyPatch) -> _FakeHttp:
    """把 ``client.httpx.AsyncClient`` 换成记录型替身。

    依赖「client.py 直接导入 httpx 并以模块级名字引用」——
    否则这个 monkeypatch 路径不生效（派发裁决 D）。

    返回:
    - _FakeHttp: 调用记录与响应预置器。
    """
    fake = _FakeHttp()

    def _factory(*args: Any, **kwargs: Any) -> _FakeAsyncClient:
        return _FakeAsyncClient(fake, kwargs)

    monkeypatch.setattr("app.plugin.module_coach.llm.client.httpx.AsyncClient", _factory)
    return fake


@pytest.fixture
def llm_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """固定 LLM 相关配置（端点 / 密钥 / 模型名 / 重试次数 / 超时）。

    配置在**调用时**读取，故这里直接替换配置单例上的字段。
    """
    monkeypatch.setattr(coach_settings, "LITELLM_BASE_URL", "")
    monkeypatch.setattr(coach_settings, "LLM_MODEL", DEFAULT_MODEL)
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", FAST_MODEL)
    monkeypatch.setattr(coach_settings, "LLM_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(coach_settings, "LLM_TIMEOUT", 12.5)
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", OPENAI_BASE_URL)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", TEST_API_KEY)
    monkeypatch.setattr(settings, "OPENAI_MODEL", BASE_OPENAI_MODEL)


# ============================================================
# ① 装配
# ============================================================


async def test_chat_json_returns_parsed_model(fake_http: _FakeHttp, llm_config: None) -> None:
    """返回结构化结果，并按 OpenAI 兼容协议装配请求。"""
    fake_http.respond(_completion_payload('{"answer": "测试答案"}'))

    out = await LLMClient().chat_json(system="你是一个助手", user="你好", schema=SimpleAnswer)

    assert out.answer == "测试答案"
    assert fake_http.call_count == 1
    call = fake_http.calls[0]
    assert call["url"] == f"{OPENAI_BASE_URL}/chat/completions"
    assert call["body"]["messages"][0] == {"role": "system", "content": "你是一个助手"}
    assert call["body"]["messages"][1] == {"role": "user", "content": "你好"}
    assert call["body"]["response_format"] == {"type": "json_object"}
    assert call["body"]["model"] == DEFAULT_MODEL


async def test_chat_json_sends_bearer_token_from_base_settings(fake_http: _FakeHttp, llm_config: None) -> None:
    """密钥只读底座 ``settings.OPENAI_API_KEY``（业务层不另造密钥配置）。"""
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.calls[0]["headers"]["Authorization"] == f"Bearer {TEST_API_KEY}"


async def test_chat_json_uses_configured_timeout(fake_http: _FakeHttp, llm_config: None) -> None:
    """超时走配置，不写死在代码里。"""
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.calls[0]["client_kwargs"]["timeout"] == 12.5


async def test_chat_json_accepts_code_fenced_json(fake_http: _FakeHttp, llm_config: None) -> None:
    """模型带 Markdown 代码围栏时也能解析。"""
    fake_http.respond(_completion_payload('```json\n{"answer": "带围栏"}\n```'))

    out = await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert out.answer == "带围栏"


# ============================================================
# ② 端点选择（裁决 C 的两个分支）
# ============================================================


async def test_chat_json_uses_litellm_gateway_when_configured(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """配了 ``LITELLM_BASE_URL`` 就走 LiteLLM 网关。"""
    monkeypatch.setattr(coach_settings, "LITELLM_BASE_URL", GATEWAY_BASE_URL)
    fake_http.respond(_completion_payload('{"answer": "网关"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.calls[0]["url"] == f"{GATEWAY_BASE_URL}/chat/completions"


async def test_chat_json_falls_back_to_openai_base_url_when_gateway_absent(fake_http: _FakeHttp, llm_config: None) -> None:
    """没配 ``LITELLM_BASE_URL`` 就退回底座 ``OPENAI_BASE_URL``（直连 OpenAI 兼容端点）。"""
    fake_http.respond(_completion_payload('{"answer": "直连"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.calls[0]["url"] == f"{OPENAI_BASE_URL}/chat/completions"


# ============================================================
# ③ 档位 → 模型名（裁决 B）
# ============================================================


async def test_chat_json_fast_tier_uses_fast_model(fake_http: _FakeHttp, llm_config: None) -> None:
    """fast 档（抽取类）用便宜的模型。"""
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="fast")

    assert fake_http.calls[0]["body"]["model"] == FAST_MODEL


async def test_chat_json_default_tier_uses_default_model(fake_http: _FakeHttp, llm_config: None) -> None:
    """default 档（诊断类）用强模型。"""
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="default")

    assert fake_http.calls[0]["body"]["model"] == DEFAULT_MODEL


async def test_chat_json_falls_back_to_base_openai_model(fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """tier 模型名没配时退回底座 ``OPENAI_MODEL``（直连分支的默认模型）。"""
    monkeypatch.setattr(coach_settings, "LLM_MODEL", "")
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", "")
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.calls[0]["body"]["model"] == BASE_OPENAI_MODEL


async def test_chat_json_rejects_unknown_model_tier(fake_http: _FakeHttp, llm_config: None) -> None:
    """未知档位直接报错 —— 不静默换一个模型（成本治理要显式）。"""
    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="ultra")

    assert "档位" in str(exc.value)
    assert fake_http.call_count == 0


# ============================================================
# ④ 重试
# ============================================================


async def test_chat_json_retries_on_invalid_json(fake_http: _FakeHttp, llm_config: None) -> None:
    """结构化输出不合法时重试（次数走配置）。"""
    fake_http.respond(
        _completion_payload("这不是 JSON"),
        _completion_payload('{"answer": "第二次成功"}'),
    )

    out = await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert out.answer == "第二次成功"
    assert fake_http.call_count == 2


async def test_chat_json_retries_on_schema_mismatch(fake_http: _FakeHttp, llm_config: None) -> None:
    """JSON 合法但不符合 schema 时也重试。"""
    fake_http.respond(
        _completion_payload('{"wrong_key": "x"}'),
        _completion_payload('{"answer": "第二次成功"}'),
    )

    out = await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert out.answer == "第二次成功"
    assert fake_http.call_count == 2


async def test_chat_json_raises_after_attempts_exhausted(fake_http: _FakeHttp, llm_config: None) -> None:
    """用尽配置的重试次数后抛业务异常（消息点明是「结构化输出」问题）。"""
    fake_http.respond(
        _completion_payload('{"wrong_key": "x"}'),
        _completion_payload('{"wrong_key": "y"}'),
    )

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert "结构化" in str(exc.value)
    assert fake_http.call_count == 2


async def test_chat_json_attempt_count_follows_config(fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """重试次数走配置（改成 3 次就真的试 3 次）。"""
    monkeypatch.setattr(coach_settings, "LLM_MAX_ATTEMPTS", 3)
    fake_http.respond(
        _completion_payload('{"wrong_key": "1"}'),
        _completion_payload('{"wrong_key": "2"}'),
        _completion_payload('{"wrong_key": "3"}'),
    )

    with pytest.raises(CustomException):
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.call_count == 3


# ============================================================
# ⑤ 失败形态（不静默降级）
# ============================================================


async def test_chat_json_raises_when_endpoint_not_configured(fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """端点与网关都没配 → 直接报错，不发请求。"""
    monkeypatch.setattr(coach_settings, "LITELLM_BASE_URL", "")
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "")

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert "端点" in str(exc.value)
    assert fake_http.call_count == 0


async def test_chat_json_raises_when_model_not_configured(fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """模型名没配 → 直接报错，不发请求（避免把空模型名发出去再拿一个看不懂的网关错误）。"""
    monkeypatch.setattr(coach_settings, "LLM_MODEL", "")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "")

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert "模型名" in str(exc.value)
    assert fake_http.call_count == 0


async def test_chat_json_maps_gateway_unreachable(fake_http: _FakeHttp, llm_config: None) -> None:
    """网关地址配了但服务没起来 → 报「不可达」，并带上端点便于定位。"""
    fake_http.respond(httpx.ConnectError("connection refused"))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert "不可达" in str(exc.value)
    assert OPENAI_BASE_URL in str(exc.value)
    assert fake_http.call_count == 1


async def test_chat_json_does_not_retry_transport_error(fake_http: _FakeHttp, llm_config: None) -> None:
    """传输故障不重试（重试只会放大故障），直接失败。"""
    fake_http.respond(httpx.ConnectError("connection refused"))

    with pytest.raises(CustomException):
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.call_count == 1


async def test_chat_json_maps_gateway_http_error(fake_http: _FakeHttp, llm_config: None) -> None:
    """网关返回 4xx/5xx → 业务异常带上状态码。"""
    fake_http.respond(_FakeResponse({"error": {"message": "boom"}}, status_code=502))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert "502" in str(exc.value)


async def test_chat_json_rejects_unexpected_response_shape(fake_http: _FakeHttp, llm_config: None) -> None:
    """响应不是 OpenAI 兼容结构 → 明确报错（不静默当成空结果）。"""
    fake_http.respond(_FakeResponse({"unexpected": "shape"}))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert "OpenAI 兼容协议" in str(exc.value)
