"""云端语音转写（OpenAI 兼容 ``/audio/transcriptions``）—— 默认后端。

**为什么用 httpx 而不是 openai SDK**：本模块与 ``coach/llm/client.py`` 保持**同款抽象**
—— 那边直连 OpenAI 兼容端点也是 httpx（没用 litellm 库），换 SDK 只会多一层依赖
与一层版本风险，而转写接口的报文本身就很简单（multipart 一发一收）。

**端点与模型名全部来自配置**（G3）：``ASR_BASE_URL`` / ``ASR_MODEL`` / ``ASR_API_KEY``，
留空时分别退回底座 ``OPENAI_BASE_URL`` / ``OPENAI_MODEL`` / ``OPENAI_API_KEY``。
换服务商只改配置，不改代码。

**失败语义与 ``llm/client.py`` 一致**：配置缺失 → 500、网关不可达 → 503、
超时 → 504、网关返回错误 / 响应结构不符 → 502。**不回显响应体**
（里面是转写原文 = 候选人 PII）。
"""

from pathlib import Path
from typing import Any

from httpx import AsyncClient, HTTPError, TimeoutException

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import logger

from ...setting import coach_settings
from .base import AsrResult

# OpenAI 兼容的转写路径
_TRANSCRIPTIONS_PATH = "/audio/transcriptions"

# 常见音频后缀 → MIME（端点一般按内容判断，给准了更稳）
_MIME_BY_SUFFIX: dict[str, str] = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}


def _first_non_empty(*candidates: object) -> str:
    """取第一个非空字符串。

    参数:
    - candidates (object): 候选值（按优先级排列）。

    返回:
    - str: 第一个去空白后非空的值；都没有则返回空串。
    """
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


class CloudAsrAdapter:
    """云端转写适配器（OpenAI 兼容协议）。"""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float,
        language: str = "",
        response_format: str = "",
    ) -> None:
        """初始化云端转写适配器。

        参数:
        - base_url (str): OpenAI 兼容端点前缀（不带尾部斜杠）。
        - api_key (str): 调用密钥（空串则不发 Authorization 头）。
        - model (str): 转写模型名。
        - timeout (float): 超时秒数。
        - language (str): 语种提示（空串 = 自动识别）。
        - response_format (str): 响应形态（``verbose_json`` 才有 duration / segments；
            空串 = 不带该参数，走端点默认形态）。
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.language = language
        self.response_format = response_format

    async def transcribe(self, path: Path) -> AsrResult:
        """把音频文件转写成文字。

        参数:
        - path (Path): 音频文件的本地路径。

        返回:
        - AsrResult: 转写结果。

        异常:
        - CustomException: 端点或模型名未配置（500）、网关不可达（503）、
          网关超时（504）、网关返回错误码（502）、响应结构不符协议（502）。
        """
        if not self.base_url:
            raise CustomException(
                msg="未配置语音转写端点：请设置 ASR_BASE_URL（或底座 OPENAI_BASE_URL）",
                code=RET.SERVERERR.code,
            )
        if not self.model:
            raise CustomException(
                msg="未配置语音转写模型名：请设置 ASR_MODEL（或底座 OPENAI_MODEL）",
                code=RET.SERVERERR.code,
            )

        url = f"{self.base_url}{_TRANSCRIPTIONS_PATH}"
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        files = {"file": (path.name, path.read_bytes(), _MIME_BY_SUFFIX.get(path.suffix.lower(), "application/octet-stream"))}
        data: dict[str, str] = {"model": self.model}
        if self.language:
            data["language"] = self.language
        if self.response_format:
            data["response_format"] = self.response_format

        payload, status = await self._post(url=url, headers=headers, files=files, data=data)
        if payload is None and self.response_format and status == 400:
            # **只有 400 才降级**：网关说「这个参数我不认」（response_format 不支持）。
            # 5xx 是服务端故障 → 降级重试只会把一次故障变成两次。
            # 有些 OpenAI 兼容网关不支持 verbose 形态 → 退回默认形态再试一次
            # （不带 response_format 就只有 text，时长与分说话人会缺 —— 记进日志，不假装有）
            logger.warning("语音转写网关不支持 verbose 形态，已退回默认形态（无时长与分说话人）")
            data.pop("response_format", None)
            payload, status = await self._post(url=url, headers=headers, files=files, data=data)
        if payload is None:
            raise CustomException(msg=f"语音转写网关返回错误（HTTP {status}）", code=RET.BAD_GATEWAY.code)

        text = payload.get("text")
        if not isinstance(text, str):
            raise CustomException(msg="语音转写网关响应缺少 text 字段", code=RET.BAD_GATEWAY.code)

        duration = payload.get("duration")
        duration_seconds: int | None = None
        if isinstance(duration, (int, float)) and not isinstance(duration, bool):
            duration_seconds = int(duration)

        speakers = payload.get("segments")
        speaker_list: list[dict[str, object]] = []
        if isinstance(speakers, list):
            speaker_list = [item for item in speakers if isinstance(item, dict)]

        return AsrResult(text=text, duration_seconds=duration_seconds, speakers=speaker_list)

    async def _post(
        self,
        url: str,
        headers: dict[str, str],
        files: dict[str, tuple[str, bytes, str]],
        data: dict[str, str],
    ) -> tuple[dict[str, Any] | None, int]:
        """发一次转写请求。

        参数:
        - url (str): 请求地址。
        - headers (dict[str, str]): 请求头。
        - files (dict[str, tuple[str, bytes, str]]): multipart 文件部分。
        - data (dict[str, str]): 表单字段。

        返回:
        - tuple[dict[str, Any] | None, int]: （响应体, 状态码）；网关返回错误码时响应体为 None。
        """
        try:
            async with AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, headers=headers, files=files, data=data)
        except TimeoutException as exc:
            raise CustomException(msg="语音转写网关超时", code=RET.GATEWAY_TIMEOUT.code) from exc
        except HTTPError as exc:
            raise CustomException(msg="语音转写网关不可达", code=RET.SERVICE_UNAVAILABLE.code) from exc

        if response.status_code >= 400:
            # 只记状态码，**不回显响应体**（里面是转写原文 = 候选人 PII）
            logger.warning(f"语音转写网关返回错误状态：{response.status_code}")
            return None, response.status_code

        try:
            payload = response.json()
        except ValueError as exc:
            raise CustomException(msg="语音转写网关返回的不是合法 JSON", code=RET.BAD_GATEWAY.code) from exc
        if not isinstance(payload, dict):
            raise CustomException(msg="语音转写网关响应结构不符合协议", code=RET.BAD_GATEWAY.code)
        return payload, response.status_code


def build_cloud_adapter() -> CloudAsrAdapter:
    """按配置构造云端转写适配器。

    返回:
    - CloudAsrAdapter: 适配器实例。
    """
    base_url = _first_non_empty(coach_settings.ASR_BASE_URL, settings.OPENAI_BASE_URL)
    api_key = _first_non_empty(coach_settings.ASR_API_KEY, settings.OPENAI_API_KEY)
    model = _first_non_empty(coach_settings.ASR_MODEL, settings.OPENAI_MODEL)
    return CloudAsrAdapter(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=float(coach_settings.ASR_TIMEOUT),
        language=str(coach_settings.ASR_LANGUAGE or "").strip(),
        response_format=str(coach_settings.ASR_RESPONSE_FORMAT or "").strip(),
    )
