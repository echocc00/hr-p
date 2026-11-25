"""LLM 网关客户端（OpenAI 兼容协议）。

所有 AI 调用都从这里出去 —— 换模型、换网关只改配置，不改业务代码（G3）。

**为什么不用 litellm 库**（派发裁决 A）：
方案文档把 LiteLLM 定位成**网关**（``docs/wheel-first-方案-20261125.md:515``
「密钥只存在网关」），应用若用 litellm 库直连云端 provider，就得自己持有
provider key —— 密钥边界就破了。底座 ``app/modules/ai/chat/service.py`` 也是
用 httpx 直连 OpenAI 兼容端点（全程没用 litellm 库），本模块与底座保持同款抽象。

**端点选择**（裁决 C）：
① ``LITELLM_BASE_URL`` 配了 → 走 LiteLLM 网关；
② 没配 → 退回底座 ``settings.OPENAI_BASE_URL``（直连 OpenAI 兼容端点）。

**密钥边界**：只读底座 ``settings.OPENAI_API_KEY``（网关场景是网关的 key，
直连场景是该端点的 key）—— 业务层不落库、不写死任何 key；
脱敏是网关职责，应用侧不重复实现（方案 :102）。

**数据权限（G8）**：本层是**纯出站调用** —— 不查库、不读用户数据，也没有对外接口；
业务数据的可见性由 Service 层（``case`` / ``resume`` / ``diagnosis``）承担。

**失败形态**：端点/模型名没配、网关不可达、网关返回错误码、响应结构不符协议、
模型未给出合法结构化输出 —— 一律抛 ``CustomException`` 并给出可定位的文案，
**不静默降级**（不返回空结果、不偷偷换成别的模型）。
"""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar
from urllib.parse import urlsplit, urlunsplit

import httpx
from pydantic import BaseModel, ValidationError

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import logger

from ..setting import coach_settings

T = TypeVar("T", bound=BaseModel)

# 模型档位（裁决 B：档位 → 模型名的映射在配置里，代码不写死模型名）
MODEL_TIER_FAST = "fast"
MODEL_TIER_DEFAULT = "default"
SUPPORTED_MODEL_TIERS: frozenset[str] = frozenset({MODEL_TIER_FAST, MODEL_TIER_DEFAULT})

# OpenAI 兼容的 chat/completions 路径
_CHAT_COMPLETIONS_PATH = "/chat/completions"

# 网关错误回显的最大长度（避免把整段响应体塞进异常消息）
_ERROR_SNIPPET_LIMIT = 300

# 模型有时会给 Markdown 代码围栏（```json ... ```），剥掉再解析
_FENCE_HEAD_RE = re.compile(r"^```[a-zA-Z0-9_+-]*\s*")
_FENCE_TAIL_RE = re.compile(r"```\s*$")


def _strip_code_fence(text: str) -> str:
    """剥掉 Markdown 代码围栏。

    参数:
    - text (str): 模型返回的原始文本。

    返回:
    - str: 去掉围栏后的文本。
    """
    stripped = text.strip()
    stripped = _FENCE_HEAD_RE.sub("", stripped)
    stripped = _FENCE_TAIL_RE.sub("", stripped)
    return stripped.strip()


def _first_non_empty(*candidates: Any) -> str:
    """取第一个非空字符串。

    参数:
    - candidates (Any): 候选值（按优先级排列）。

    返回:
    - str: 第一个去空白后非空的值；都没有则返回空串。
    """
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


def _redact_url(url: str) -> str:
    """去掉 URL 里的账号密码（错误消息不外泄凭据）。

    参数:
    - url (str): 原始 URL。

    返回:
    - str: 去掉 userinfo 的 URL；解析不了则原样返回。
    """
    try:
        parsed = urlsplit(url)
    except ValueError:
        return url
    if not parsed.netloc or "@" not in parsed.netloc:
        return url
    host = parsed.netloc.rsplit("@", 1)[1]
    return urlunsplit((parsed.scheme, host, parsed.path, parsed.query, parsed.fragment))


def _response_snippet(response: Any) -> str:
    """取响应体的可读片段（用于错误消息）。

    参数:
    - response (Any): httpx 响应对象。

    返回:
    - str: 压缩空白并截断后的响应体文本；取不到时返回占位文案。
    """
    try:
        raw = str(response.text or "")
    except Exception:  # noqa: BLE001 - 取不到响应体不该盖掉原始错误
        raw = ""
    text = " ".join(raw.split())
    if len(text) > _ERROR_SNIPPET_LIMIT:
        text = text[:_ERROR_SNIPPET_LIMIT] + "…"
    return text or "（无响应体）"


def _extract_message_content(response: Any) -> str:
    """从 OpenAI 兼容响应里取出 ``choices[0].message.content``。

    参数:
    - response (Any): httpx 响应对象。

    返回:
    - str: 模型返回的文本内容。

    异常:
    - CustomException: 响应不是合法 JSON，或结构不符合 OpenAI 兼容协议。
    """
    try:
        payload = response.json()
    except ValueError as exc:
        raise CustomException(msg="模型网关返回的不是合法 JSON 响应") from exc
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise CustomException(msg="模型网关响应结构不符合 OpenAI 兼容协议（缺少 choices[0].message.content）") from exc
    if not isinstance(content, str):
        raise CustomException(msg="模型网关响应结构不符合 OpenAI 兼容协议（message.content 不是字符串）")
    return content


class LLMClient:
    """统一的 LLM 调用入口。

    只作内部实现 —— 对外一律走 Service（接口双入口，裁决 D）。
    """

    # ============================================================
    # 配置读取（调用时读，便于测试替换）
    # ============================================================

    @staticmethod
    def base_url() -> str:
        """返回本次调用使用的 OpenAI 兼容端点前缀。

        顺序（裁决 C）：``LITELLM_BASE_URL``（LiteLLM 网关）→ ``OPENAI_BASE_URL``（底座直连）。

        返回:
        - str: 端点前缀（不带尾部斜杠）；两者都没配时返回空串。
        """
        gateway = _first_non_empty(coach_settings.LITELLM_BASE_URL)
        if gateway:
            return gateway.rstrip("/")
        return _first_non_empty(settings.OPENAI_BASE_URL).rstrip("/")

    @staticmethod
    def api_key() -> str:
        """返回调用密钥。

        返回:
        - str: 底座配置里的密钥；未配置时返回空串（此时不发 Authorization 头）。
        """
        return _first_non_empty(settings.OPENAI_API_KEY)

    @staticmethod
    def model_for(model_tier: str) -> str:
        """按档位取模型名。

        映射写在配置里（裁决 B）：
        - fast → ``LLM_MODEL_FAST`` → ``LLM_MODEL`` → ``OPENAI_MODEL``；
        - default → ``LLM_MODEL`` → ``OPENAI_MODEL``。

        参数:
        - model_tier (str): 模型档位（``fast`` / ``default``）。

        返回:
        - str: 模型名；都没配时返回空串。

        异常:
        - CustomException: 档位不在支持列表里（不静默换成别的模型 —— 成本治理要显式）。
        """
        tier = str(model_tier or "").strip().lower()
        if tier not in SUPPORTED_MODEL_TIERS:
            raise CustomException(msg=f"未知的模型档位：{model_tier}（支持：{'、'.join(sorted(SUPPORTED_MODEL_TIERS))}）")
        if tier == MODEL_TIER_FAST:
            return _first_non_empty(coach_settings.LLM_MODEL_FAST, coach_settings.LLM_MODEL, settings.OPENAI_MODEL)
        return _first_non_empty(coach_settings.LLM_MODEL, settings.OPENAI_MODEL)

    # ============================================================
    # 调用
    # ============================================================

    async def chat_json(self, system: str, user: str, schema: type[T], model_tier: str = "default") -> T:
        """调用模型并要求返回符合 schema 的 JSON。

        参数:
        - system (str): 系统提示词。
        - user (str): 用户提示词。
        - schema (type[T]): 期望的 Pydantic 模型。
        - model_tier (str): 模型档位（``fast`` 抽取类 / ``default`` 诊断类）。

        返回:
        - T: 校验通过的模型实例。

        异常:
        - CustomException: 档位未知、端点或模型名未配置、网关不可达、网关返回错误码、
          响应结构不符合协议，或用尽配置的重试次数后仍未拿到合法结构化输出。
        """
        model = self.model_for(model_tier)
        base_url = self.base_url()
        if not base_url:
            raise CustomException(msg="未配置模型端点：请设置 LITELLM_BASE_URL（LiteLLM 网关）或 OPENAI_BASE_URL（OpenAI 兼容端点）")
        if not model:
            tier_key = "LLM_MODEL_FAST" if str(model_tier).strip().lower() == MODEL_TIER_FAST else "LLM_MODEL"
            raise CustomException(msg=f"未配置模型名：请设置 {tier_key}（或 OPENAI_MODEL）")

        url = f"{base_url}{_CHAT_COMPLETIONS_PATH}"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        api_key = self.api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
        }

        attempts = max(1, int(coach_settings.LLM_MAX_ATTEMPTS))
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            content = await self._request_content(url=url, headers=headers, body=body)
            try:
                payload = json.loads(_strip_code_fence(content))
                return schema.model_validate(payload)
            except (json.JSONDecodeError, ValidationError) as exc:
                # 只重试「输出格式不对」；传输/协议故障不重试（重试只会放大故障）
                last_error = exc
                logger.warning(f"LLM 结构化输出校验失败（第 {attempt}/{attempts} 次）：{exc!s}")
        raise CustomException(msg=f"模型未返回合法的结构化输出（已尝试 {attempts} 次）：{last_error!s}")

    async def _request_content(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> str:
        """发一次 chat/completions 请求并取回模型文本。

        参数:
        - url (str): 请求地址。
        - headers (dict[str, str]): 请求头。
        - body (dict[str, Any]): 请求体。

        返回:
        - str: 模型返回的文本内容。

        异常:
        - CustomException: 网关不可达、返回错误码、响应不是合法 JSON 或结构不符协议。
        """
        timeout = float(coach_settings.LLM_TIMEOUT)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise CustomException(msg=f"模型网关不可达（{_redact_url(url)}）：{type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise CustomException(msg=f"模型网关返回错误：HTTP {response.status_code}（{_response_snippet(response)}）")
        return _extract_message_content(response)
