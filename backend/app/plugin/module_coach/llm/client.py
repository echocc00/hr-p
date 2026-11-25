"""LLM 网关客户端（OpenAI 兼容协议）。

所有 AI 调用都从这里出去 —— 换模型、换网关只改配置，不改业务代码（G3）。

**为什么不用 litellm 库**（派发裁决 A）：
方案文档把 LiteLLM 定位成**网关**（``docs/wheel-first-方案-20261125.md:529``
「密钥只存在网关」），应用若用 litellm 库直连云端 provider，就得自己持有
provider key —— 密钥边界就破了。底座 ``app/modules/ai/chat/service.py`` 也是
用 httpx 直连 OpenAI 兼容端点（全程没用 litellm 库），本模块与底座保持同款抽象。

**端点选择**（裁决 C）：
① ``LITELLM_BASE_URL`` 配了 → 走 LiteLLM 网关；
② 没配 → 退回底座 ``settings.OPENAI_BASE_URL``（直连 OpenAI 兼容端点）。

**密钥边界**：只读底座 ``settings.OPENAI_API_KEY``（网关场景是网关的 key，
直连场景是该端点的 key）—— 业务层不落库、不写死任何 key；
脱敏是网关职责，应用侧不重复实现（方案 :102）。

**出网边界（本模块不做脱敏 —— 硬前置）**：调用方拼进提示词的**业务原文**
（简历全文等）会**原样出网**到 ``LITELLM_BASE_URL`` 指向的网关，或退回时的
底座 ``OPENAI_BASE_URL``。应用侧**不实现**任何脱敏/掩码规则（方案 :102 已把
脱敏划归网关职责）—— **「网关必须已配置脱敏」是一条硬前置**，
未启用前不得用本链路处理真实简历（直连分支更是连网关都没有）。

应用侧只保证**不往外发敏感信息**：失败消息与日志**不回显**模型原始输出、
**不回显**网关响应体（两者都可能带密钥 / 简历原文）；排查靠网关自己的日志。

**失败摘要的构成（硬约束）**：失败摘要只由 pydantic 错误的**字段路径 + 错误类型**构成，
且字段路径经**与 schema 无关的白名单过滤**—— 模型输出、校验器消息、模型返回的键名
都不得进入摘要（否则 PII 会随异常消息与日志一起外泄）。

**数据权限（G8）**：本层是**纯出站调用** —— 不查库、不读用户数据，也没有对外接口；
业务数据的可见性由 Service 层（``case`` / ``resume`` / ``diagnosis``）承担。

**失败形态**：端点/模型名没配、网关不可达、网关超时、网关返回错误码、
响应结构不符协议、模型未给出合法结构化输出 —— 一律抛 ``CustomException``
并给出可定位的文案，**不静默降级**（不返回空结果、不偷偷换成别的模型）。

**错误语义**：失败按**故障性质**映射到 5xx（底座约定「4xx 是客户端可修正的
业务结果，5xx 才是服务端故障」）—— 配置缺失 → 500、网关不可达 → 503、
网关超时 → 504、网关返回错误 / 协议不符 / 输出不符 schema → 502。
"""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar
from urllib.parse import urlsplit, urlunsplit

from httpx import AsyncClient, HTTPError, TimeoutException
from pydantic import BaseModel, ValidationError

from app.common.enums import RET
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

# query 参数名**精确命中**这些名字（或以下列后缀结尾）才按凭据处理（大小写不敏感）—— 值一律掩码。
# 刻意**不用子串匹配**：子串匹配会把 keyword / monkey / tokenizer / keystone 这类正常参数
# （只含 key / token 子串）打成凭据；名单 + 后缀规则同时兼顾「漏网凭据」与「误伤正常参数」。
_SECRET_QUERY_NAMES: frozenset[str] = frozenset(
    {
        # key 系
        "key",
        "apikey",
        "api_key",
        "access_key",
        "accesskey",
        "awsaccesskeyid",
        # token 系
        "token",
        "access_token",
        "refresh_token",
        "id_token",
        # 口令系
        "secret",
        "client_secret",
        "password",
        "passwd",
        "pwd",
        # 签名系
        "sig",
        "signature",
        "x-amz-signature",
        "x_amz_signature",
        # 会话 / 凭据 / 认证系
        "auth",
        "authorization",
        "credential",
        "session",
        "session_id",
        "sessionid",
        "jwt",
    }
)

# 以这些后缀结尾的参数名同样按凭据处理（覆盖 api_key / access_token / x-amz-signature 等命名风格）
_SECRET_QUERY_SUFFIXES: tuple[str, ...] = (
    "_key",
    "-key",
    "_token",
    "-token",
    "_secret",
    "-secret",
    "_password",
    "-password",
    "_pwd",
    "-pwd",
    "_sig",
    "-sig",
    "_signature",
    "-signature",
    "_credential",
    "-credential",
    "_session",
    "-session",
    "_auth",
    "-auth",
    "_jwt",
    "-jwt",
)

# 未知档位时回显入参的长度上限（档位名是调用方传的，超长入参原样回显会把内容带进错误消息）
_MODEL_TIER_ECHO_LIMIT = 64

# loc 的「安全段」白名单：只放行像标识符的段（schema 字段名）与整数下标；
# 其余（模型返回的键名、中文、含数字串、超长段……）一律替换成 <?>。
_LOC_SEGMENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_LOC_SEGMENT_MAX_LEN = 64
_LOC_MASK = "<?>"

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


def _is_secret_query_param(name: str) -> bool:
    """判断 query 参数名是否疑似凭据（**参数名精确匹配**，不用子串匹配）。

    参数:
    - name (str): 参数名（不含 ``=``）。

    返回:
    - bool: 名字命中凭据名单、或以凭据后缀结尾即为疑似凭据。

    说明:
    - 刻意不用子串匹配：``keyword`` / ``monkey`` / ``tokenizer`` / ``keystone``
      只含 ``key`` / ``token`` 子串却是正常参数，子串匹配会把它们误打成凭据（M-2）；
    - 名单 + 后缀规则兼顾两个方向：既不漏 ``auth`` / ``sig`` / ``signature`` /
      ``X-Amz-Signature`` / ``credential`` / ``session`` / ``jwt``（M-1），
      也不误伤上面那批正常参数。
    """
    lowered = name.strip().lower()
    if not lowered:
        return False
    if lowered in _SECRET_QUERY_NAMES:
        return True
    return lowered.endswith(_SECRET_QUERY_SUFFIXES)


def _redact_query(query: str) -> str:
    """把 query 里疑似凭据的参数值掩码。

    参数:
    - query (str): URL 的 query 串（不含 ``?``）。

    返回:
    - str: 掩码后的 query 串；没有 query 时原样返回。
    """
    if not query:
        return query
    parts: list[str] = []
    for part in query.split("&"):
        name, sep, _value = part.partition("=")
        if sep and _is_secret_query_param(name):
            parts.append(f"{name}=***")
        else:
            parts.append(part)
    return "&".join(parts)


def _redact_url(url: str) -> str:
    """去掉 URL 里的账号密码、query 里的疑似凭据与 fragment（错误消息不外泄凭据）。

    参数:
    - url (str): 原始 URL。

    返回:
    - str: 脱敏后的 URL；解析不了则原样返回。
    """
    try:
        parsed = urlsplit(url)
    except ValueError:
        return url
    netloc = parsed.netloc
    if netloc and "@" in netloc:
        netloc = netloc.rsplit("@", 1)[1]
    query = _redact_query(parsed.query)
    # fragment 整个丢弃：它不会发给服务器、对失败定位没有价值，
    # 却常被塞进 OAuth / 临时令牌（纯 query 规则拦不住「没有 = 的裸 token」形态）。
    if not netloc and not query and not parsed.fragment:
        return url
    return urlunsplit((parsed.scheme, netloc, parsed.path, query, ""))


def _safe_loc(loc: tuple[Any, ...]) -> str:
    """把 ``loc`` 压成不含用户数据的路径。

    ``loc`` 的每一段可能是：schema 字段名（安全）、列表下标（int，安全），
    或**模型返回的键名**（``extra='forbid'`` / ``dict`` 字段时）—— 后者一律替换成 ``<?>``。

    「loc 不含用户数据」**不是 pydantic 的保证**，只是当前 schema 形状的巧合，
    故这里做一层**与 schema 无关**的白名单过滤（只放行像标识符的段与整数下标）。

    参数:
    - loc (tuple[Any, ...]): pydantic 错误的字段路径。

    返回:
    - str: 脱敏后的路径（段之间用 ``.`` 连接）；空路径返回 ``(root)``。
    """
    parts: list[str] = []
    for seg in loc:
        if isinstance(seg, bool):
            # bool 是 int 的子类，必须先判 —— 否则 True/False 会被当成下标放行
            parts.append(_LOC_MASK)
        elif isinstance(seg, int):
            parts.append(str(seg))
        elif isinstance(seg, str) and len(seg) <= _LOC_SEGMENT_MAX_LEN and _LOC_SEGMENT_RE.fullmatch(seg):
            parts.append(seg)
        else:
            parts.append(_LOC_MASK)
    return ".".join(parts) or "(root)"


def _describe_llm_failure(exc: Exception) -> str:
    """把 LLM 失败压成**不含模型输出内容**的摘要。

    pydantic 的 ``str(ValidationError)`` 会嵌入 ``input_value``（模型原始输出，
    可能是简历 PII）→ 必须走 ``errors(include_input=False)``；
    ``JSONDecodeError`` 的 ``str()`` 实测不含内容，但统一走固定文案更稳。

    **只允许读 pydantic 错误的 ``loc`` 与 ``type``；禁止读 ``msg`` 与 ``ctx``。**
    理由：``msg`` 在 ``value_error`` 形态下**必然**包含校验器抛出的消息，
    而校验器消息常把**输入值**拼进去；``ctx`` 同理（``{'error': ValueError(...)}``）。
    ``include_context=False`` **关不掉** ``msg``（实测无效）——
    故这条约束只能靠「不读」来保证，并由守护测试（自定义校验器形态）锁住。

    **``loc`` 也不是天然安全的**：``extra='forbid'`` 或 ``dict`` 字段会让它带上
    **模型返回的键名** → 一律经 :func:`_safe_loc` 白名单过滤。

    参数:
    - exc (Exception): 捕获到的异常。

    返回:
    - str: 可定位（哪个字段、什么错误类型）且不含任何模型内容的摘要。
    """
    if isinstance(exc, ValidationError):
        parts: list[str] = []
        for err in exc.errors(include_input=False):
            # ↓ 只取 loc 与 type 两个字段 —— 多读一个字段就是多开一个泄漏面
            loc = _safe_loc(err.get("loc", ()))
            err_type = err.get("type", "unknown")
            parts.append(f"{loc}: {err_type}")
        return "；".join(parts) or "字段结构不匹配"
    if isinstance(exc, json.JSONDecodeError):
        return f"响应不是合法 JSON（{exc.msg}）"
    return type(exc).__name__


def _tier_echo(model_tier: Any) -> str:
    """把未知档位的入参回显截断到合理长度。

    档位名是**调用方自己传的**（4xx 语义），但原样回显超长入参等于把内容
    整段带进错误消息与日志 → 截断到 :data:`_MODEL_TIER_ECHO_LIMIT` 字符。

    参数:
    - model_tier (Any): 调用方传入的档位名。

    返回:
    - str: 截断后的回显文本（超长时以 ``…`` 结尾）。
    """
    text = str(model_tier or "").strip()
    if len(text) <= _MODEL_TIER_ECHO_LIMIT:
        return text
    return text[:_MODEL_TIER_ECHO_LIMIT] + "…"


def _extract_message_content(response: Any) -> str:
    """从 OpenAI 兼容响应里取出 ``choices[0].message.content``。

    参数:
    - response (Any): httpx 响应对象。

    返回:
    - str: 模型返回的文本内容。

    异常:
    - CustomException: 响应不是合法 JSON，或结构不符合 OpenAI 兼容协议（502）。
    """
    try:
        payload = response.json()
    except ValueError as exc:
        raise CustomException(msg="模型网关返回的不是合法 JSON 响应", code=RET.BAD_GATEWAY.code) from exc
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise CustomException(
            msg="模型网关响应结构不符合 OpenAI 兼容协议（缺少 choices[0].message.content）",
            code=RET.BAD_GATEWAY.code,
        ) from exc
    if not isinstance(content, str):
        raise CustomException(
            msg="模型网关响应结构不符合 OpenAI 兼容协议（message.content 不是字符串）",
            code=RET.BAD_GATEWAY.code,
        )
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
            raise CustomException(msg=f"未知的模型档位：{_tier_echo(model_tier)}（支持：{'、'.join(sorted(SUPPORTED_MODEL_TIERS))}）")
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
        - CustomException: 档位未知、端点或模型名未配置（500）、网关不可达（503）、
          网关超时（504）、网关返回错误码（502）、响应结构不符合协议（502），
          或用尽配置的重试次数后仍未拿到合法结构化输出（502）。
        """
        model = self.model_for(model_tier)
        base_url = self.base_url()
        if not base_url:
            raise CustomException(
                msg="未配置模型端点：请设置 LITELLM_BASE_URL（LiteLLM 网关）或 OPENAI_BASE_URL（OpenAI 兼容端点）",
                code=RET.SERVERERR.code,
            )
        if not model:
            tier_key = "LLM_MODEL_FAST" if str(model_tier).strip().lower() == MODEL_TIER_FAST else "LLM_MODEL"
            raise CustomException(msg=f"未配置模型名：请设置 {tier_key}（或 OPENAI_MODEL）", code=RET.SERVERERR.code)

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
        last_summary = "未知原因"
        for attempt in range(1, attempts + 1):
            content = await self._request_content(url=url, headers=headers, body=body)
            try:
                payload = json.loads(_strip_code_fence(content))
                return schema.model_validate(payload)
            except (json.JSONDecodeError, ValidationError) as exc:
                # 只重试「输出格式不对」；传输/协议故障不重试（重试只会放大故障）
                # 摘要**不含模型原始输出**（input_value 里可能有简历 PII）
                last_summary = _describe_llm_failure(exc)
                logger.warning(f"LLM 结构化输出校验失败（第 {attempt}/{attempts} 次）：{last_summary}")
        raise CustomException(
            msg=f"模型未返回合法的结构化输出（已尝试 {attempts} 次）：{last_summary}",
            code=RET.BAD_GATEWAY.code,
        )

    async def _request_content(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> str:
        """发一次 chat/completions 请求并取回模型文本。

        参数:
        - url (str): 请求地址。
        - headers (dict[str, str]): 请求头。
        - body (dict[str, Any]): 请求体。

        返回:
        - str: 模型返回的文本内容。

        异常:
        - CustomException: 网关不可达（503）、网关超时（504）、网关返回错误码（502）、
          响应不是合法 JSON 或结构不符协议（502）。
        """
        timeout = float(coach_settings.LLM_TIMEOUT)
        try:
            async with AsyncClient(timeout=timeout) as client:
                response = await client.post(url, headers=headers, json=body)
        except TimeoutException as exc:
            raise CustomException(
                msg=f"模型网关超时（{_redact_url(url)}）：{type(exc).__name__}",
                code=RET.GATEWAY_TIMEOUT.code,
            ) from exc
        except HTTPError as exc:
            raise CustomException(
                msg=f"模型网关不可达（{_redact_url(url)}）：{type(exc).__name__}",
                code=RET.SERVICE_UNAVAILABLE.code,
            ) from exc
        if response.status_code >= 400:
            # 网关错误响应体**一律不回显**（可能含密钥 / 简历原文），只报状态码；
            # 排查靠网关自己的日志。
            raise CustomException(msg=f"模型网关返回错误：HTTP {response.status_code}", code=RET.BAD_GATEWAY.code)
        return _extract_message_content(response)
