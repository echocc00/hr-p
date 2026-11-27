"""云端语音转写适配器（``recording/asr/cloud.py``）—— 行为守护。

**全部 mock HTTP 层**（``recording.asr.cloud.AsyncClient``），不真调云端。

覆盖四件事：

1. **verbose 形态才有时长与分说话人** —— 规范 §P3.3 的 ``duration_seconds`` /
   ``speakers_json`` 两列，默认形态（只回 text）下永远是空 → 请求必须带
   ``response_format=verbose_json``（配置项 ``ASR_RESPONSE_FORMAT``）；
2. **网关不支持 verbose 时显式降级**：退回默认形态再试一次，**不假装**有分说话人；
3. **端点/模型没配 → 明确报错**（不静默成功）；
4. **错误消息不回显响应体**（里面是转写原文 = 候选人 PII）。
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_coach.recording.asr import cloud
from app.plugin.module_coach.recording.asr.cloud import CloudAsrAdapter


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


class _FakeHttp:
    """记录型 HTTP 替身：收集调用、按序返回预置响应。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.responses: list[Any] = []

    def respond(self, *responses: Any) -> None:
        """预置响应。"""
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

    async def post(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        files: Any = None,
        data: Any = None,
    ) -> _FakeResponse:
        """记录请求并返回预置响应。"""
        self._fake.calls.append(
            {
                "url": url,
                "headers": dict(headers or {}),
                "files": files,
                "data": dict(data or {}),
                "client_kwargs": self._init_kwargs,
            }
        )
        index = len(self._fake.calls) - 1
        if index >= len(self._fake.responses):
            msg = f"未预置第 {index + 1} 次响应"
            raise AssertionError(msg)
        item = self._fake.responses[index]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake_http(monkeypatch: pytest.MonkeyPatch) -> _FakeHttp:
    """把 ``cloud.AsyncClient`` 换成记录型替身。

    参数:
    - monkeypatch (pytest.MonkeyPatch): pytest 夹具。

    返回:
    - _FakeHttp: 记录型替身。
    """
    fake = _FakeHttp()

    def _factory(*args: Any, **kwargs: Any) -> _FakeAsyncClient:
        return _FakeAsyncClient(fake, kwargs)

    monkeypatch.setattr("app.plugin.module_coach.recording.asr.cloud.AsyncClient", _factory)
    return fake


def _adapter(response_format: str = "verbose_json") -> CloudAsrAdapter:
    """构造一个配置好的云端适配器。

    参数:
    - response_format (str): 响应形态配置。

    返回:
    - CloudAsrAdapter: 适配器实例。
    """
    return CloudAsrAdapter(
        base_url="https://asr.example.com/v1",
        api_key="test-key",
        model="whisper-1",
        timeout=30.0,
        language="zh",
        response_format=response_format,
    )


def _wav(tmp_path) -> Any:
    """造一个最小 WAV 文件。

    参数:
    - tmp_path: pytest 临时目录。

    返回:
    - Any: WAV 文件路径。
    """
    path = tmp_path / "call.wav"
    path.write_bytes(b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 32)
    return path


async def test_cloud_asr_parses_duration_and_speakers(fake_http, tmp_path) -> None:
    """verbose 形态 → 时长与分说话人都被解析出来。

    参数:
    - fake_http (_FakeHttp): HTTP 替身。
    - tmp_path: pytest 临时目录。
    """
    fake_http.respond(
        _FakeResponse(
            {
                "text": "喂，你好。",
                "duration": 42.5,
                "segments": [{"speaker": "A", "text": "喂，你好。"}],
            }
        )
    )

    result = await _adapter().transcribe(_wav(tmp_path))

    assert result.text == "喂，你好。"
    assert result.duration_seconds == 42
    assert result.speakers == [{"speaker": "A", "text": "喂，你好。"}]
    # 请求必须带 response_format（否则网关只回 text，时长与分说话人拿不到）
    assert fake_http.calls[0]["data"].get("response_format") == "verbose_json"
    assert fake_http.calls[0]["url"].endswith("/audio/transcriptions")


async def test_cloud_asr_falls_back_when_verbose_unsupported(fake_http, tmp_path) -> None:
    """网关不支持 verbose（400）→ **退回默认形态再试一次**，且不假装有分说话人。

    参数:
    - fake_http (_FakeHttp): HTTP 替身。
    - tmp_path: pytest 临时目录。
    """
    fake_http.respond(
        _FakeResponse({"error": {"message": "response_format is not supported"}}, status_code=400),
        _FakeResponse({"text": "喂，你好。"}),
    )

    result = await _adapter().transcribe(_wav(tmp_path))

    assert result.text == "喂，你好。"
    assert result.duration_seconds is None
    assert result.speakers == []
    assert fake_http.call_count == 2
    # 第二次不带 response_format
    assert "response_format" not in fake_http.calls[1]["data"]


async def test_cloud_asr_requires_endpoint_and_model() -> None:
    """端点或模型没配 → 明确报错（不静默成功）。

    返回:
    - None。
    """
    with pytest.raises(CustomException):
        await CloudAsrAdapter(base_url="", api_key="", model="whisper-1", timeout=1.0).transcribe(None)
    with pytest.raises(CustomException):
        await CloudAsrAdapter(base_url="https://asr.example.com/v1", api_key="", model="", timeout=1.0).transcribe(None)


async def test_cloud_asr_error_does_not_echo_response_body(fake_http, tmp_path) -> None:
    """网关报错 → 错误消息**不含响应体**（里面是转写原文 = 候选人 PII）。

    参数:
    - fake_http (_FakeHttp): HTTP 替身。
    - tmp_path: pytest 临时目录。
    """
    pii = "候选人身份证 110101199001011234"
    fake_http.respond(_FakeResponse({"error": {"message": pii}}, status_code=500))

    with pytest.raises(CustomException) as excinfo:
        await _adapter(response_format="").transcribe(_wav(tmp_path))

    assert pii not in str(excinfo.value)
    assert "内部错误" not in json.dumps({"m": str(excinfo.value)}), "错误消息里不该出现响应体内容"


async def test_cloud_asr_server_error_is_not_retried_as_verbose_fallback(fake_http, tmp_path) -> None:
    """**5xx 不触发降级重试** —— 降级只针对 400（网关不认这个参数）。

    参数:
    - fake_http (_FakeHttp): HTTP 替身。
    - tmp_path: pytest 临时目录。
    """
    fake_http.respond(_FakeResponse({"error": {"message": "boom"}}, status_code=500))

    with pytest.raises(CustomException):
        await _adapter().transcribe(_wav(tmp_path))

    assert fake_http.call_count == 1, "服务端故障降级重试只会把一次故障变成两次"
