"""简历结构化抽取单元测试。

**全部 mock HTTP 层**（``app.plugin.module_coach.llm.client.AsyncClient``），
测试里不会真连任何模型端点。

覆盖六组：

1. **提示词装配** —— 原文进提示词、JSON 结构说明在；
2. **载荷校验** —— 合法载荷转成领域模型，非法载荷报 ``ValidationError``；
3. **端到端（HTTP 层 mock）** —— 原文 → 提示词 → 结构化结果；
4. **领域模型落位（裁决 F）** —— ``ResumeStructure`` 住在 ``resume/schema.py``，
   ``llm/schema.py`` 只放传输层通用模型（不反向依赖业务层）；
5. **脱敏（修复轮 1 / I-1）** —— 抽取失败时，简历原文（含 PII）
   不得出现在异常消息与日志里；
6. **schema 侧守护（修复轮 2 / N-2）** —— 业务 schema 不得设 ``extra='forbid'``、
   不得引入 ``dict[...]`` 字段（否则 pydantic 的 ``loc`` 会带上模型返回的键名）。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import ValidationError

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.plugin.module_coach.llm import schema as llm_schema
from app.plugin.module_coach.resume.schema import ResumeExperience, ResumeStructure
from app.plugin.module_coach.resume.structure import (
    build_extraction_prompt,
    extract_resume_structure,
    parse_structure_payload,
)
from app.plugin.module_coach.setting import coach_settings

GATEWAY_BASE_URL = "http://litellm-gateway:4000/v1"
DEFAULT_MODEL = "coach-default-model"
FAST_MODEL = "coach-fast-model"
TEST_API_KEY = "test-gateway-key"

RAW_RESUME = "张三，某公司后端工程师，负责支付系统，熟悉 Python 与 PostgreSQL。"

# 脱敏守护用的敏感哨兵（三个敏感串**分开**断言 —— 「整段原文不在」的断言会假阴性）
PII_ID_CARD = "110101199001011234"
PII_PHONE = "13900139000"
PII_EMAIL = "zhangsan@example.com"
PII_RAW_RESUME = f"候选人张三 手机{PII_PHONE} 身份证{PII_ID_CARD} 邮箱{PII_EMAIL}"


class _FakeResponse:
    """``httpx.Response`` 的最小替身。"""

    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        """返回预置响应体。"""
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
        self._fake.calls.append({"url": url, "headers": dict(headers or {}), "body": json, "client_kwargs": self._init_kwargs})
        index = len(self._fake.calls) - 1
        if index >= len(self._fake.responses):
            raise AssertionError(f"未预置第 {index + 1} 次响应")
        item = self._fake.responses[index]
        if isinstance(item, Exception):
            raise item
        return item


class _FakeHttp:
    """记录型 HTTP 替身。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.responses: list[Any] = []

    def respond(self, *responses: Any) -> None:
        """预置响应。"""
        self.responses = list(responses)


@pytest.fixture
def fake_http(monkeypatch: pytest.MonkeyPatch) -> _FakeHttp:
    """把 ``client.AsyncClient`` 换成记录型替身（HTTP 层 mock）。

    刻意**不**打 ``client.httpx.AsyncClient``（httpx 模块的全局属性）：
    那会影响同进程内所有 httpx 使用方（修复轮 1 / Minor-6）。
    """
    fake = _FakeHttp()

    def _factory(*args: Any, **kwargs: Any) -> _FakeAsyncClient:
        return _FakeAsyncClient(fake, kwargs)

    monkeypatch.setattr("app.plugin.module_coach.llm.client.AsyncClient", _factory)
    return fake


@pytest.fixture
def log_lines() -> Iterator[list[str]]:
    """捕获 loguru 日志行（底座 logger 是 loguru，pytest 的 caplog 抓不到）。"""
    captured: list[str] = []
    handler_id = logger.add(lambda message: captured.append(str(message)), level="DEBUG")
    try:
        yield captured
    finally:
        logger.remove(handler_id)


@pytest.fixture
def llm_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """固定 LLM 相关配置。"""
    monkeypatch.setattr(coach_settings, "LITELLM_BASE_URL", GATEWAY_BASE_URL)
    monkeypatch.setattr(coach_settings, "LLM_MODEL", DEFAULT_MODEL)
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", FAST_MODEL)
    monkeypatch.setattr(coach_settings, "LLM_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(coach_settings, "LLM_TIMEOUT", 12.5)
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", TEST_API_KEY)
    monkeypatch.setattr(settings, "OPENAI_MODEL", "")


# ============================================================
# ① 提示词装配
# ============================================================


def test_build_extraction_prompt_includes_text_and_json_contract() -> None:
    """提示词要带原文，并说明 JSON 结构。"""
    prompt = build_extraction_prompt(RAW_RESUME)

    assert "张三" in prompt
    assert "JSON" in prompt
    assert "experiences" in prompt


# ============================================================
# ② 载荷校验
# ============================================================


def test_parse_structure_payload_ok() -> None:
    """合法载荷转成领域模型。"""
    payload = {
        "name": "张三",
        "experiences": [{"company": "某公司", "title": "后端", "period": "2020-2024", "bullets": ["做了支付系统"]}],
        "skills": ["Python"],
    }

    out = parse_structure_payload(payload)

    assert isinstance(out, ResumeStructure)
    assert out.name == "张三"
    assert out.experiences[0].company == "某公司"
    assert out.experiences[0].bullets == ["做了支付系统"]
    assert out.skills == ["Python"]


def test_parse_structure_payload_rejects_bad_type() -> None:
    """类型不对的载荷报校验错误。"""
    with pytest.raises(ValidationError):
        parse_structure_payload({"experiences": "not-a-list"})


def test_parse_structure_payload_fills_defaults() -> None:
    """缺字段用默认值补齐（模型少给字段不算致命）。"""
    out = parse_structure_payload({"name": "李四"})

    assert out.summary is None
    assert out.experiences == []
    assert out.education == []
    assert out.skills == []
    assert out.projects == []


# ============================================================
# ③ 端到端（HTTP 层 mock）
# ============================================================


async def test_extract_resume_structure_returns_structure(fake_http: _FakeHttp, llm_config: None) -> None:
    """原文 → 提示词 → 结构化结果。"""
    fake_http.respond(
        _completion_payload(
            json.dumps(
                {
                    "name": "张三",
                    "summary": "后端工程师",
                    "experiences": [{"company": "某公司", "title": "后端", "period": "2020-2024", "bullets": ["做了支付系统"]}],
                    "education": ["某大学 计算机"],
                    "skills": ["Python", "PostgreSQL"],
                    "projects": [],
                },
                ensure_ascii=False,
            )
        )
    )

    out = await extract_resume_structure(RAW_RESUME)

    assert isinstance(out, ResumeStructure)
    assert out.name == "张三"
    assert out.experiences[0] == ResumeExperience(company="某公司", title="后端", period="2020-2024", bullets=["做了支付系统"])
    assert out.skills == ["Python", "PostgreSQL"]

    call = fake_http.calls[0]
    assert call["url"] == f"{GATEWAY_BASE_URL}/chat/completions"
    assert call["body"]["model"] == FAST_MODEL  # 抽取类走 fast 档（省成本）
    assert RAW_RESUME in call["body"]["messages"][1]["content"]


async def test_extract_resume_structure_raises_when_gateway_not_configured(fake_http: _FakeHttp, llm_config: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """端点没配 → 明确报错，不静默返回空结构。"""
    monkeypatch.setattr(coach_settings, "LITELLM_BASE_URL", "")
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "")

    with pytest.raises(CustomException) as exc:
        await extract_resume_structure(RAW_RESUME)

    assert "端点" in str(exc.value)
    assert fake_http.calls == []


async def test_extract_resume_structure_raises_when_model_returns_garbage(fake_http: _FakeHttp, llm_config: None) -> None:
    """模型返回非 JSON → 报错，不返回半成品结构。"""
    fake_http.respond(_completion_payload("模型跑偏了"), _completion_payload("还是跑偏了"))

    with pytest.raises(CustomException) as exc:
        await extract_resume_structure(RAW_RESUME)

    assert "结构化" in str(exc.value)


# ============================================================
# ④ 领域模型落位（裁决 F）
# ============================================================


def test_resume_structure_lives_in_resume_schema() -> None:
    """``ResumeStructure`` 是简历领域模型，住在 ``resume/schema.py``。"""
    assert ResumeStructure.__module__ == "app.plugin.module_coach.resume.schema"
    assert ResumeExperience.__module__ == "app.plugin.module_coach.resume.schema"


def test_llm_schema_has_no_resume_domain_model() -> None:
    """``llm/schema.py`` 只放传输层通用模型，不反向依赖业务领域模型。"""
    assert not hasattr(llm_schema, "ResumeStructure")
    assert not hasattr(llm_schema, "ResumeExperience")


# ============================================================
# ⑤ 脱敏（修复轮 1 / I-1）：抽取失败不得回显简历原文
# ============================================================


async def test_extract_resume_structure_failure_does_not_leak_resume_text(
    fake_http: _FakeHttp, llm_config: None, log_lines: list[str]
) -> None:
    """抽取失败时，异常消息与日志都**不得**出现简历原文里的敏感串（I-1）。

    模型返回「合法 JSON 但不符合 schema」是重试逻辑要处理的常态，
    pydantic 的 ``str(ValidationError)`` 会把 ``input_value`` 的首尾原样带出来 ——
    三个敏感串**逐个**断言（只断言「整段原文不在」会假阴性）。
    """
    payload = json.dumps({"experiences": PII_RAW_RESUME}, ensure_ascii=False)
    fake_http.respond(_completion_payload(payload), _completion_payload(payload))

    with pytest.raises(CustomException) as exc:
        await extract_resume_structure(PII_RAW_RESUME)

    message = str(exc.value)
    for marker in (PII_ID_CARD, PII_PHONE, PII_EMAIL):
        assert marker not in message, f"异常消息回显了简历原文：{marker}"
        assert all(marker not in line for line in log_lines), f"日志回显了简历原文：{marker}"


# ============================================================
# ⑥ schema 侧守护（修复轮 2 / N-2）：loc 不得带模型返回的键名
# ============================================================


def test_resume_schema_declares_no_forbid_extra_and_no_dict_fields() -> None:
    """业务 schema 不得设 ``extra='forbid'``、不得引入 ``dict[...]`` 字段。

    这两种形态会让 pydantic 的 ``loc`` 变成**模型返回的键名**（即用户数据）——
    失败摘要侧已加白名单过滤兜底，这里再从**源头**锁一道（防回归）。
    """
    for schema in (ResumeStructure, ResumeExperience):
        assert schema.model_config.get("extra") != "forbid", f"{schema.__name__} 设了 extra='forbid'：loc 会带上模型返回的键名"
        for name, field in schema.model_fields.items():
            annotation = str(field.annotation).lower().replace(" ", "")
            assert "dict[" not in annotation, f"{schema.__name__}.{name} 用了 dict 类型：loc 会带上模型返回的键名"
