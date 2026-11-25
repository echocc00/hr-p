"""LLM 网关客户端单元测试。

**全部 mock HTTP 层**（``app.plugin.module_coach.llm.client.AsyncClient``），
测试里不会真连任何模型端点 —— Task 4 是第一个依赖外部服务的模块。

覆盖十二组：

1. **装配** —— 请求体（model / messages / response_format）、请求头、URL 拼装；
2. **端点选择（裁决 C 的两个分支）** —— 配了 ``LITELLM_BASE_URL`` 走 LiteLLM 网关；
   没配则退回底座 ``OPENAI_BASE_URL``；
3. **档位 → 模型名（裁决 B）** —— fast / default 各取各的模型名，模型名不写死在代码里；
4. **重试** —— 结构化输出不合法时按配置的次数重试；用尽后抛业务异常；
5. **失败形态** —— 端点未配置 / 模型名未配置 / 网关不可达 / 网关返回错误码 /
   响应结构不符合协议 —— 一律抛 ``CustomException``，**不静默降级**；
6. **密钥边界** —— 只读底座 ``settings.OPENAI_API_KEY``，业务层不另造密钥配置；
7. **错误语义（修复轮 1 / I-3）** —— 服务端侧故障按 5xx 上报（500/502/503/504），
   不再落到默认业务码的 400；
8. **脱敏（修复轮 1 / I-1、I-2）** —— 失败消息与日志都**不回显**模型原始输出、
   也不回显网关响应体（可能含密钥 / 简历原文）；
9. **URL 脱敏（修复轮 1 / I-4、Minor-2）** —— userinfo 与 query 里的凭据都不外泄；
10. **配置约束（修复轮 1 / Minor-1）** —— 病态配置启动期就被拒；
11. **脱敏守护补强（修复轮 2 / N-1、N-2）** —— 失败摘要**只由** ``loc`` + ``type``
    构成：``msg`` / ``ctx`` 里的用户内容不得出现，``loc`` 里的模型键名不得出现；
12. **query 掩码与档位回显（修复轮 2 / M1–M5）** —— 凭据名补全、正常参数不误伤、
    fragment 处理、未知档位的错误码与入参回显长度；
13. **档位零回显（修复轮 3 / 裁决 L）** —— 未知档位的消息与日志都**不含**传入的
    原始档位值（含 PII 的入参），但**保留**支持档位清单。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException, handle_exception
from app.core.logger import logger
from app.plugin.module_coach.llm.client import LLMClient, _describe_llm_failure, _redact_url
from app.plugin.module_coach.llm.schema import SimpleAnswer
from app.plugin.module_coach.setting import CoachSettings, coach_settings

# 测试用的假端点与假模型名（都不指向真实服务）
GATEWAY_BASE_URL = "http://litellm-gateway:4000/v1"
OPENAI_BASE_URL = "https://openai-compatible.example.com/v1"
DEFAULT_MODEL = "coach-default-model"
FAST_MODEL = "coach-fast-model"
BASE_OPENAI_MODEL = "base-openai-model"
TEST_API_KEY = "test-gateway-key"

# 脱敏守护用的敏感哨兵（三个敏感串**分开**断言 —— pydantic 的 str(ValidationError)
# 会保留 input_value 的首尾，「整段原文不在」的断言会假阴性）
PII_ID_CARD = "110101199001011234"
PII_PHONE = "13900139000"
PII_EMAIL = "zhangsan@example.com"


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


class _PiiProbeSchema(BaseModel):
    """脱敏探针 schema：三个字段的类型都不对，且各自携带一个敏感值。

    刻意让三个敏感值分散在**三条独立**的校验错误里 —— pydantic 的
    ``str(ValidationError)`` 对 ``input_value`` 是「保首尾、去中段」，
    分散后三个敏感串都会原样出现在错误文本里，才能逐个断言「不泄漏」。
    """

    id_cards: list[str]
    phones: list[str]
    emails: list[str]


def _pii_payload() -> dict[str, Any]:
    """构造「类型不符且携带敏感值」的模型输出载荷。"""
    return {"id_cards": int(PII_ID_CARD), "phones": PII_PHONE, "emails": PII_EMAIL}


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

    async def __aenter__(self) -> _FakeAsyncClient:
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
    """把 ``client.AsyncClient`` 换成记录型替身。

    依赖「client.py 以**模块级名字**引用 AsyncClient」（``from httpx import AsyncClient``）——
    否则这个 monkeypatch 路径不生效（派发裁决 D）。

    刻意**不**打 ``client.httpx.AsyncClient``（httpx 模块的全局属性）：
    那会影响同进程内所有 httpx 使用方（修复轮 1 / Minor-6）。

    返回:
    - _FakeHttp: 调用记录与响应预置器。
    """
    fake = _FakeHttp()

    def _factory(*args: Any, **kwargs: Any) -> _FakeAsyncClient:
        return _FakeAsyncClient(fake, kwargs)

    monkeypatch.setattr("app.plugin.module_coach.llm.client.AsyncClient", _factory)
    return fake


@pytest.fixture
def log_lines() -> Iterator[list[str]]:
    """捕获 loguru 日志行（底座 logger 是 loguru，pytest 的 caplog 抓不到）。

    返回:
    - list[str]: 已捕获的日志文本（按产生顺序追加）。
    """
    captured: list[str] = []
    handler_id = logger.add(lambda message: captured.append(str(message)), level="DEBUG")
    try:
        yield captured
    finally:
        logger.remove(handler_id)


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


# ============================================================
# ⑥ 错误语义（修复轮 1 / I-3）：服务端侧故障按 5xx 上报
# ============================================================


async def test_endpoint_not_configured_is_server_error(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """端点未配置是**服务端配置缺失**，不是调用方的错 → 500。"""
    monkeypatch.setattr(coach_settings, "LITELLM_BASE_URL", "")
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "")

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.SERVERERR.code
    assert exc.value.status_code == 500
    assert fake_http.call_count == 0


async def test_model_not_configured_is_server_error(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """模型名未配置同样是服务端配置缺失 → 500。"""
    monkeypatch.setattr(coach_settings, "LLM_MODEL", "")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "")

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.SERVERERR.code
    assert exc.value.status_code == 500
    assert fake_http.call_count == 0


async def test_gateway_unreachable_is_service_unavailable(fake_http: _FakeHttp, llm_config: None) -> None:
    """网关连不上 = 依赖不可用 → 503（不能报成 400，让 4xx 告警被污染）。"""
    fake_http.respond(httpx.ConnectError("connection refused"))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.SERVICE_UNAVAILABLE.code
    assert exc.value.status_code == 503


async def test_gateway_timeout_is_gateway_timeout(fake_http: _FakeHttp, llm_config: None) -> None:
    """网关超时单独归因 → 504（与普通连接错区分开）。"""
    fake_http.respond(httpx.ReadTimeout("timed out"))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.GATEWAY_TIMEOUT.code
    assert exc.value.status_code == 504


@pytest.mark.parametrize("status_code", [400, 401, 403, 429, 500, 502])
async def test_gateway_http_error_is_bad_gateway(fake_http: _FakeHttp, llm_config: None, status_code: int) -> None:
    """网关返回 4xx/5xx → 502（是我方配置/上游故障，不是调用方能修正的）。

    参数化 400/401/403/429 是为了补上「4xx 也算网关错误」这条零覆盖契约
    （原 M14-C 变异存活：只用 502 测过，4xx 路径没有守护）。
    """
    fake_http.respond(_FakeResponse({"error": {"message": "boom"}}, status_code=status_code))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.BAD_GATEWAY.code
    assert exc.value.status_code == 502
    # 正向对照：状态码仍要可见（不能清空成无信息的一句话）
    assert str(status_code) in str(exc.value)


async def test_protocol_mismatch_is_bad_gateway(fake_http: _FakeHttp, llm_config: None) -> None:
    """响应结构不符协议 = 上游契约被破坏 → 502。"""
    fake_http.respond(_FakeResponse({"unexpected": "shape"}))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.BAD_GATEWAY.code
    assert exc.value.status_code == 502


async def test_exhausted_retries_is_bad_gateway(fake_http: _FakeHttp, llm_config: None) -> None:
    """用尽重试仍拿不到合法结构化输出 → 502（上游返回了垃圾内容）。"""
    fake_http.respond(
        _completion_payload('{"wrong_key": "x"}'),
        _completion_payload('{"wrong_key": "y"}'),
    )

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert exc.value.code == RET.BAD_GATEWAY.code
    assert exc.value.status_code == 502


# ============================================================
# ⑦ 脱敏（修复轮 1 / I-1、I-2）：不回显模型原始输出与网关响应体
# ============================================================


async def test_schema_validation_failure_does_not_echo_model_output(
    fake_http: _FakeHttp, llm_config: None, log_lines: list[str]
) -> None:
    """模型输出不符合 schema 时，消息与日志都**不回显**模型原始输出（I-1）。

    pydantic 的 ``str(ValidationError)`` 会保留 ``input_value`` 的首尾 ——
    身份证号 / 手机号 / 邮箱会原样漏出去，故三个敏感串**逐个**断言
    （只断言「整段原文不在」会假阴性）。
    """
    payload = json.dumps(_pii_payload())
    fake_http.respond(_completion_payload(payload), _completion_payload(payload))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=_PiiProbeSchema)

    message = str(exc.value)
    for marker in (PII_ID_CARD, PII_PHONE, PII_EMAIL):
        assert marker not in message, f"异常消息回显了模型原始输出：{marker}"
        assert all(marker not in line for line in log_lines), f"日志回显了模型原始输出：{marker}"
    # 脱敏后仍要可定位：报得出是哪个字段、什么错误类型（但不含模型内容）
    assert "id_cards" in message


def _llm_probe_app(model_tier: str = "default") -> FastAPI:
    """构造只暴露一次 LLM 调用的探针应用（走底座真实异常处理器）。

    走真实处理器才能证明「消息会原样回传客户端」这一出口被堵住。

    参数:
    - model_tier (str): 探针调用使用的模型档位（默认 ``default``）。
    """
    app = FastAPI()
    handle_exception(app)

    @app.get("/llm")
    async def _llm() -> None:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier=model_tier)

    return app


async def test_gateway_error_body_is_not_echoed_to_client_or_log(
    fake_http: _FakeHttp, llm_config: None, log_lines: list[str]
) -> None:
    """网关 401 错误体回显的密钥不得进响应体，也不得进日志（I-2）。"""
    leaked_key = "sk-FAKEKEY-SHOULD-NEVER-APPEAR-0001"
    fake_http.respond(_FakeResponse({"error": {"message": f"invalid api key {leaked_key}"}}, status_code=401))

    response = TestClient(_llm_probe_app(), raise_server_exceptions=False).get("/llm")

    assert response.status_code == 502
    assert leaked_key not in response.text
    assert all(leaked_key not in line for line in log_lines)
    # 正向对照：状态码仍要可见（不能清空成无信息的一句话）
    assert "401" in response.text


async def test_gateway_error_body_is_never_echoed(
    fake_http: _FakeHttp, llm_config: None, log_lines: list[str]
) -> None:
    """网关 5xx 错误体（哪怕 10KB）不得有任何内容进响应体或日志（I-2）。

    原契约是「错误回显最多 300 字」；修复后响应体**一律不回显**，
    故守护改为「响应体内容完全不出现」。
    """
    sentinel = "CTRLPROBE-SENTINEL-身份证310101199202022345"
    resume_marker = "简历原文"
    fake_http.respond(_FakeResponse({"error": {"message": resume_marker * 2000 + sentinel}}, status_code=500))

    response = TestClient(_llm_probe_app(), raise_server_exceptions=False).get("/llm")

    assert response.status_code == 502
    assert sentinel not in response.text
    assert resume_marker not in response.text
    assert all(sentinel not in line for line in log_lines)
    assert all(resume_marker not in line for line in log_lines)
    # 正向对照：状态码仍要可见
    assert "500" in response.text


# ============================================================
# ⑧ URL 脱敏（修复轮 1 / I-4、Minor-2）
# ============================================================


async def test_redact_url_strips_userinfo(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """URL 里的 userinfo（含多 ``@`` 形态）必须被抹掉，不能出现在错误消息里。

    走**错误消息**这条真实路径（不是直接调内部函数）——
    否则「调用点改回原始 URL」这种变异仍会全绿。
    """
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "https://user:p@ss@host:8080/v1")
    fake_http.respond(httpx.ConnectError("connection refused"))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    message = str(exc.value)
    assert "user" not in message
    assert "p@ss" not in message
    assert "host:8080" in message


def test_redact_url_masks_secret_query_params() -> None:
    """query 里的 ``api_key`` / ``key`` / ``token`` / ``secret`` 形态必须被掩码（Minor-2）。"""
    redacted = _redact_url("https://host.example.com/v1?api_key=sk-SECRETKEY&token=tok-123&model=coach")

    assert "sk-SECRETKEY" not in redacted
    assert "tok-123" not in redacted
    assert "model=coach" in redacted


# ============================================================
# ⑨ 档位兜底链 / 重试次数钳位 / 档位大小写（修复轮 1 / I-4）
# ============================================================


async def test_fast_tier_falls_back_to_llm_model(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fast 档没配 ``LLM_MODEL_FAST`` 时退回 ``LLM_MODEL``（兜底链第 2 级）。"""
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", "")
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="fast")

    assert fake_http.calls[0]["body"]["model"] == DEFAULT_MODEL


async def test_fast_tier_falls_back_to_openai_model(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fast 档前两级都没配时退回底座 ``OPENAI_MODEL``（兜底链第 3 级）。"""
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", "")
    monkeypatch.setattr(coach_settings, "LLM_MODEL", "")
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="fast")

    assert fake_http.calls[0]["body"]["model"] == BASE_OPENAI_MODEL


async def test_llm_max_attempts_zero_is_clamped_to_one(
    fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``LLM_MAX_ATTEMPTS`` 配 0 时钳到 1 次（不零次、不死循环）。"""
    monkeypatch.setattr(coach_settings, "LLM_MAX_ATTEMPTS", 0)
    fake_http.respond(_completion_payload('{"wrong_key": "x"}'))

    with pytest.raises(CustomException):
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer)

    assert fake_http.call_count == 1


async def test_model_tier_is_case_insensitive(fake_http: _FakeHttp, llm_config: None) -> None:
    """档位大小写归一化（``FAST`` 与 ``fast`` 等价）。"""
    fake_http.respond(_completion_payload('{"answer": "x"}'))

    await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="FAST")

    assert fake_http.calls[0]["body"]["model"] == FAST_MODEL


# ============================================================
# ⑩ 配置约束（修复轮 1 / Minor-1）：病态值启动期就被拒
# ============================================================


def test_llm_max_attempts_must_be_at_least_one() -> None:
    """``LLM_MAX_ATTEMPTS`` 配 0 / 负数必须在**启动期**被拒（不允许静默钳位）。"""
    with pytest.raises(ValidationError):
        CoachSettings(LLM_MAX_ATTEMPTS=0)
    with pytest.raises(ValidationError):
        CoachSettings(LLM_MAX_ATTEMPTS=-1)


def test_llm_timeout_must_be_positive() -> None:
    """``LLM_TIMEOUT`` 配 0 / 负数必须在**启动期**被拒。"""
    with pytest.raises(ValidationError):
        CoachSettings(LLM_TIMEOUT=0)
    with pytest.raises(ValidationError):
        CoachSettings(LLM_TIMEOUT=-1.0)


# ============================================================
# ⑪ 脱敏守护补强（修复轮 2 / N-1、N-2）：摘要只由 loc + type 构成
# ============================================================
#
# 背景（复审 N-1 / N-2）：修复轮 1 的脱敏守护只用「类型不符」形态的探针 ——
# 那种形态下 pydantic 的 msg 是固定短语、ctx 为空，
# 于是「摘要多读一句 err.get("msg")」这一行改动能完整恢复 PII 泄漏，
# 而整轮门禁与全部守护测试照样全绿（区分力为 0）。
#
# 下面这组探针刻意换成**自定义校验器**形态：校验器把 PII 拼进 ValueError 文案，
# 这是唯一能让 msg / ctx 携带用户内容的形态 —— 守护的区分力从这里开始。


class _ValidatorProbeSchema(BaseModel):
    """脱敏探针（自定义校验器形态）：校验器消息里带 PII。"""

    name: str

    @field_validator("name")
    @classmethod
    def _reject_pii(cls, value: str) -> str:
        """值过长就报错，并把**输入值**拼进消息（模拟真实业务校验器）。"""
        if len(value) > 3:
            raise ValueError(f"字段含疑似身份证号…{value}")
        return value


class _ForbidExtraProbeSchema(BaseModel):
    """脱敏探针（``extra='forbid'`` 形态）：``loc`` 会变成**模型返回的键名**。"""

    model_config = ConfigDict(extra="forbid")

    name: str


class _DictKeyProbeSchema(BaseModel):
    """脱敏探针（``dict[str, int]`` 形态）：``loc`` 会带上模型返回的键名。"""

    tags: dict[str, int]


class _NestedProbeSchema(BaseModel):
    """脱敏探针（正常嵌套路径）：正向对照用。"""

    experiences: list[dict[str, str]]


def _validation_error(schema: type[BaseModel], payload: dict[str, Any]) -> ValidationError:
    """跑一次校验并把 ``ValidationError`` 交回来（用于直接测摘要函数）。

    参数:
    - schema (type[BaseModel]): 探针 schema。
    - payload (dict[str, Any]): 故意不合法的载荷。

    返回:
    - ValidationError: pydantic 抛出的校验错误。
    """
    with pytest.raises(ValidationError) as exc_info:
        schema.model_validate(payload)
    return exc_info.value


def test_describe_failure_ignores_validator_message() -> None:
    """摘要**不得**带出 pydantic 的 ``msg``（N-1）。

    ``msg`` 在 ``value_error`` 形态下**必然**包含校验器抛出的消息，
    而校验器消息常把**输入值**拼进去 —— 读它就是一次 PII 泄漏。
    """
    exc = _validation_error(_ValidatorProbeSchema, {"name": f"张三{PII_ID_CARD}"})

    summary = _describe_llm_failure(exc)

    assert PII_ID_CARD not in summary, f"摘要带出了校验器消息里的用户内容：{summary}"
    assert "Value error" not in summary, f"摘要带出了校验器消息：{summary}"
    # 正向对照：脱敏后仍要可定位（哪个字段、什么错误类型）
    assert "name" in summary
    assert "value_error" in summary


def test_describe_failure_ignores_validator_context() -> None:
    """摘要**不得**带出 pydantic 的 ``ctx``（N-1）。

    ``ctx`` 形如 ``{'error': ValueError('…张三110101199001011234')}`` —— 同样带输入值。
    """
    exc = _validation_error(_ValidatorProbeSchema, {"name": f"张三{PII_ID_CARD}"})

    summary = _describe_llm_failure(exc)

    assert PII_ID_CARD not in summary, f"摘要带出了 ctx 里的用户内容：{summary}"
    assert "ValueError" not in summary, f"摘要带出了 ctx 里的异常对象：{summary}"


async def test_validator_failure_does_not_leak_pii_to_message_or_log(
    fake_http: _FakeHttp, llm_config: None, log_lines: list[str]
) -> None:
    """自定义校验器形态：校验器消息里的 PII 不得进异常消息与日志（N-1，端到端）。

    走**真实调用链**（模型输出 → 校验 → 重试 → 抛异常），
    而不是直接调内部函数 —— 否则「摘要多读一句 msg」这种变异仍会全绿。
    """
    payload = json.dumps({"name": f"张三{PII_ID_CARD}"}, ensure_ascii=False)
    fake_http.respond(_completion_payload(payload), _completion_payload(payload))

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=_ValidatorProbeSchema)

    message = str(exc.value)
    assert PII_ID_CARD not in message, f"异常消息回显了校验器消息里的用户内容：{message}"
    assert all(PII_ID_CARD not in line for line in log_lines), "日志回显了校验器消息里的用户内容"
    # 正向对照：仍要能定位到字段
    assert "name" in message


def test_describe_failure_masks_extra_forbidden_key() -> None:
    """``extra='forbid'`` 形态：``loc`` 里的**模型键名**不得原样进摘要（N-2）。

    「loc 不含用户数据」不是 pydantic 的保证，只是当前 schema 形状的巧合；
    摘要侧必须有一层与 schema 无关的白名单过滤。
    """
    exc = _validation_error(_ForbidExtraProbeSchema, {"name": "张三", f"身份证{PII_ID_CARD}": 1})

    summary = _describe_llm_failure(exc)

    assert PII_ID_CARD not in summary, f"摘要带出了模型返回的键名：{summary}"
    assert "extra_forbidden" in summary
    # 正向对照：键名被**替换**掉（而不是原样保留），错误类型仍在
    assert "<?>" in summary


def test_describe_failure_masks_non_identifier_loc_segment() -> None:
    """``dict[str, int]`` 形态：非标识符的路径段被替换成 ``<?>``，字段名仍保留（N-2）。"""
    exc = _validation_error(_DictKeyProbeSchema, {"tags": {f"身份证{PII_ID_CARD}": "不是数字"}})

    summary = _describe_llm_failure(exc)

    assert PII_ID_CARD not in summary, f"摘要带出了模型返回的键名：{summary}"
    assert "tags" in summary, f"顶层字段名应保留（否则失去可定位性）：{summary}"
    assert "<?>" in summary


def test_describe_failure_keeps_identifier_loc_segments() -> None:
    """正向对照：正常字段名与列表下标**仍然保留**（不能为了脱敏把路径弄成全 ``<?>``）。"""
    exc = _validation_error(_NestedProbeSchema, {"experiences": [{"bullets": 1}]})

    summary = _describe_llm_failure(exc)

    assert "experiences.0.bullets" in summary
    assert "<?>" not in summary


# ============================================================
# ⑫ query 掩码（修复轮 2 / M1、M2、M3）
# ============================================================


def test_redact_url_masks_additional_secret_query_params() -> None:
    """凭据名补全（M-1）：``auth`` / ``sig`` / ``signature`` / ``X-Amz-Signature`` /
    ``credential`` / ``session`` / ``jwt`` —— 漏一个就是一次凭据外泄。
    """
    secrets = {
        "auth": "auth-SECRET",
        "sig": "sig-SECRET",
        "signature": "signature-SECRET",
        "X-Amz-Signature": "amz-SECRET",
        "credential": "cred-SECRET",
        "session": "sess-SECRET",
        "jwt": "jwt-SECRET",
    }
    query = "&".join(f"{name}={value}" for name, value in secrets.items())

    redacted = _redact_url(f"https://host.example.com/v1?{query}")

    for value in secrets.values():
        assert value not in redacted, f"query 凭据未掩码：{value}"


def test_redact_url_keeps_normal_query_params() -> None:
    """正常参数名不得被误伤（M-2）：子串匹配会把 ``keyword`` / ``monkey`` /
    ``tokenizer`` / ``keystone`` 打成凭据（它们只含 ``key`` / ``token`` 子串）。
    """
    redacted = _redact_url("https://host.example.com/v1?keyword=secretary&monkey=1&tokenizer=gpt2&keystone=abc")

    assert "keyword=secretary" in redacted
    assert "monkey=1" in redacted
    assert "tokenizer=gpt2" in redacted
    assert "keystone=abc" in redacted


def test_redact_url_handles_fragment() -> None:
    """fragment 也要处理（M-3）：它不会发给服务器，却常被塞进临时令牌。"""
    redacted = _redact_url("https://host.example.com/v1#access_token=FRAGMENT-SECRET")

    assert "FRAGMENT-SECRET" not in redacted
    # 正向对照：定位信息（host 与路径）不能被一起抹掉
    assert "host.example.com/v1" in redacted


# ============================================================
# ⑬ 未知模型档位（修复轮 2 / M-4、M-5；修复轮 3 / 裁决 L）
# ============================================================


async def test_unknown_model_tier_is_client_error(fake_http: _FakeHttp, llm_config: None) -> None:
    """未知档位是**调用方传参错误** → 400（M-4 补守护，实现不动）。

    原实现没有这条断言 → 把它改成 500 也会全绿。
    """
    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier="ultra")

    assert exc.value.code == RET.EXCEPTION.code
    assert exc.value.status_code == 400
    assert fake_http.call_count == 0


async def test_unknown_model_tier_message_does_not_echo_input(fake_http: _FakeHttp, llm_config: None) -> None:
    """未知档位的消息**零回显**入参（裁决 L）。

    修复轮 2 只把回显截断到 64 字符 —— 但 **18 位身份证号只有 18 个字符**，
    仍在限额内 → 「截断」拦不住 PII，任何按形状放行的白名单也一样拦不住
    纯数字的身份证号。只有**不回显**才干净。
    """
    pii_tier = "张三" + PII_ID_CARD

    with pytest.raises(CustomException) as exc:
        await LLMClient().chat_json(system="s", user="u", schema=SimpleAnswer, model_tier=pii_tier)

    message = str(exc.value)
    assert pii_tier not in message, f"回显了原始入参：{message}"
    assert PII_ID_CARD not in message, f"回显了入参里的身份证号：{message}"
    assert "张三" not in message, f"回显了入参里的姓名：{message}"
    # 正向对照：支持档位清单必须保留 —— 那才是调用方真正需要的信息
    assert "档位" in message
    assert "支持" in message
    assert "default" in message
    assert "fast" in message


async def test_unknown_model_tier_pii_is_not_echoed_to_log(
    fake_http: _FakeHttp, llm_config: None, log_lines: list[str]
) -> None:
    """含 PII 的档位入参不得进日志（裁决 L：零回显）。

    走底座真实异常处理器 —— 消息**确实会被记进日志**，故这条守护不是空断言，
    能真的杀掉「把回显加回来」的变异。
    """
    pii_tier = "张三" + PII_ID_CARD

    response = TestClient(_llm_probe_app(model_tier=pii_tier), raise_server_exceptions=False).get("/llm")

    assert response.status_code == 400
    assert pii_tier not in response.text, f"响应体回显了原始入参：{response.text}"
    assert PII_ID_CARD not in response.text, f"响应体回显了入参里的身份证号：{response.text}"
    # 自检：异常处理器确实记了日志 —— 否则上面的日志断言是空断言
    assert log_lines, "异常处理器没有记录日志，本条守护会退化成空断言"
    assert all(PII_ID_CARD not in line for line in log_lines), "日志回显了档位入参里的身份证号"
    assert all("张三" not in line for line in log_lines), "日志回显了档位入参里的姓名"
    # 正向对照：档位清单仍要出现在消息里（信息不能一起抹掉）
    assert "支持" in response.text
    assert fake_http.call_count == 0
