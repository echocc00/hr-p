#!/usr/bin/env python3
# ============================================================================
# ⚠️⚠️⚠️ 仅供本地验收使用，绝不进生产 ⚠️⚠️⚠️
#
# 这是一个**假 ASR 网关**（OpenAI 兼容协议），只做一件事：
#   把 POST /v1/audio/transcriptions 的音频**转写成一段固定文字**，
#   并按 OpenAI 的 ``verbose_json`` 形态返回 text / duration / segments。
#
# 它存在的唯一理由：语音链路（录音 → ASR → AI 抽草稿 → 顾问确认 → 落沟通记录）
# 必须**真的过一次 ASR 协议**才算跑通 —— 单元测试里的假适配器只覆盖了
# 适配器**之后**的逻辑，没覆盖「httpx multipart 上传 → 网关 → 响应解析」这段。
#
# 边界（不要越界）：
#   - 不做鉴权、不限流、不落库、不记业务日志；
#   - 返回的转写文本是**它自己编的**，不是真实识别结果 → 不能用于任何业务判断；
#   - 永远不要把它指到生产网关地址，也不要在生产 compose 里起它。
#
# 用法（宿主机）：
#   python3 scripts/mock_asr_gateway.py --port 9098
#
# 后端接入（只改配置，不改代码 —— G3）：
#   ASR_BASE_URL=http://127.0.0.1:9098/v1
#   ASR_MODEL=mock-asr
#   ASR_API_KEY=mock-asr-key
#
# 容器访问（后端容器 → 宿主机）：
#   ASR_BASE_URL=http://host.docker.internal:9098/v1
#   （Linux 上需给 backend 服务加 extra_hosts: host.docker.internal:host-gateway）
#
# 约束：
#   G3 配置全外置：监听地址 / 端口 / 转写文本 / 时长全部从环境变量或命令行读；
#   G1 零硬编码绝对路径；
#   G4 不依赖 macOS 特性：只用 Python 标准库（http.server / email / json / argparse）。
# ============================================================================
"""本地验收用的假 ASR 网关（OpenAI 兼容的 ``/audio/transcriptions``）。

**仅供本地验收，绝不进生产**（见文件头）。

实现要点：
- 只用标准库 ``http.server``，不引任何依赖（G4）；
- 端点：``POST /v1/audio/transcriptions``（另兼容无 ``/v1`` 前缀的路径）、
  ``GET /health``（就绪探针）；
- multipart/form-data 用**手写解析**（不引 email.parser）—— 音频是二进制，
  交给邮件解析器容易被字符集规则搅浑；这里只取文件名与表单字段，不解析音频内容；
- 支持三个故障开关，用来覆盖后端适配器的三条分支：
  ``--no-verbose``（网关不认 response_format → 后端应退回默认形态重试）、
  ``--fail``（网关 500 → 后端应记失败且**材料仍在库**）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# ---------------------------------------------------------------------------
# 配置（全部外置，G3）
# ---------------------------------------------------------------------------

# 默认监听地址与端口：可用环境变量覆盖，也可用命令行参数覆盖
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 9098

# 默认转写文本：带 [mock-asr] 标记 → 验收脚本能断言「这段文字来自 ASR 而不是别处」
DEFAULT_TRANSCRIPT = "[mock-asr] 候选人：我关注团队规模与项目深度，也想了解业务线的技术栈。"

# 默认时长（秒）：与音频实际时长无关（假网关），但要让后端能解析出 duration
DEFAULT_DURATION = 3.0

# 转写路径（OpenAI 兼容）
_TRANSCRIPTIONS_PATH = "/audio/transcriptions"

# content-disposition 里的参数取值（name / filename）
_PARAM_RE = re.compile(r'(?P<key>[a-zA-Z-]+)="(?P<value>[^"]*)"')


def parse_multipart(
    content_type: str, body: bytes
) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """解析 multipart/form-data 请求体。

    **手写解析而不是用 email.parser**：音频部分是二进制，邮件解析器会按字符集
    规则去猜编码，容易把字节改写。这里只做「切分 + 取头 + 取原始字节」。

    参数:
    - content_type (str): 请求的 Content-Type（要含 boundary）。
    - body (bytes): 请求体原始字节。

    返回:
    - tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
      （表单字段, 文件字段）。文件字段的值是 (文件名, 字节内容)。
    """
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, bytes]] = {}

    match = re.search(r'boundary="?([^";]+)"?', content_type)
    if not match:
        return fields, files
    delimiter = b"--" + match.group(1).encode("utf-8")

    for chunk in body.split(delimiter)[1:]:
        if chunk.startswith(b"--"):  # 结束分隔符
            break
        chunk = chunk.lstrip(b"\r\n")
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]

        disposition = ""
        for line in head.decode("utf-8", "replace").splitlines():
            if line.lower().startswith("content-disposition:"):
                disposition = line.split(":", 1)[1].strip()
        params = {m.group("key").lower(): m.group("value") for m in _PARAM_RE.finditer(disposition)}
        name = params.get("name")
        if not name:
            continue
        if "filename" in params:
            files[name] = (params.get("filename", ""), data)
        else:
            fields[name] = data.decode("utf-8", "replace")
    return fields, files


class MockAsrHandler(BaseHTTPRequestHandler):
    """假 ASR 网关的请求处理类。"""

    server_version = "MockAsrGateway/1.0"
    protocol_version = "HTTP/1.1"

    # 由 serve() 注入
    transcript: str = DEFAULT_TRANSCRIPT
    duration: float = DEFAULT_DURATION
    reject_verbose: bool = False
    fail_mode: bool = False

    # ------------------------------------------------------------------
    # 路由
    # ------------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 的命名约定
        """处理 GET 请求（就绪探针）。"""
        if self.path.rstrip("/") in ("/health", "/v1/health"):
            self._send_json(200, {"status": "ok", "service": "mock-asr-gateway"})
            return
        self._send_json(404, {"error": {"message": f"未知路径 {self.path}"}})

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 的命名约定
        """处理 POST 请求（audio/transcriptions）。"""
        path = self.path.split("?", 1)[0].rstrip("/")
        if path not in ("/v1/audio/transcriptions", "/audio/transcriptions"):
            self._send_json(404, {"error": {"message": f"未知路径 {self.path}"}})
            return

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        fields, files = parse_multipart(self.headers.get("Content-Type", ""), raw)

        model = fields.get("model", "mock-asr")
        response_format = fields.get("response_format", "")
        filename, audio = files.get("file", ("", b""))

        # 故障开关①：网关整体故障（覆盖「后端记失败、但材料仍在库」这条语义）
        if self.fail_mode:
            self._send_json(500, {"error": {"message": "mock-asr-gateway: 强制故障模式"}})
            return

        # 故障开关②：网关不认 response_format=verbose_json
        # → 后端适配器应**退回默认形态重试一次**（只回 text，没有时长与分说话人）
        if self.reject_verbose and response_format == "verbose_json":
            self._send_json(400, {"error": {"message": "mock-asr-gateway: 不支持 response_format=verbose_json"}})
            return

        if not audio:
            self._send_json(400, {"error": {"message": "没有收到音频文件"}})
            return

        payload: dict[str, Any] = {
            "task": "transcribe",
            "language": fields.get("language", "zh"),
            "text": self.transcript,
        }
        # 默认形态（网关不支持 verbose 时，后端重试不带 response_format → 只有 text）
        if response_format != "verbose_json":
            self._send_json(200, payload)
            return

        payload["duration"] = self.duration
        payload["segments"] = [
            {
                "id": 0,
                "seek": 0,
                "start": 0.0,
                "end": round(self.duration / 2, 2),
                "text": self.transcript,
                "speaker": "SPEAKER_00",
                "temperature": 0.0,
                "avg_logprob": -0.2,
                "compression_ratio": 1.2,
                "no_speech_prob": 0.01,
            },
            {
                "id": 1,
                "seek": 0,
                "start": round(self.duration / 2, 2),
                "end": self.duration,
                "text": self.transcript,
                "speaker": "SPEAKER_01",
                "temperature": 0.0,
                "avg_logprob": -0.25,
                "compression_ratio": 1.1,
                "no_speech_prob": 0.02,
            },
        ]
        print(
            f"[mock-asr] POST {self.path} model={model} file={filename} "
            f"bytes={len(audio)} format={response_format}",
            file=sys.stderr,
            flush=True,
        )
        self._send_json(200, payload)

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        """回一个 JSON 响应。

        参数:
        - status (int): HTTP 状态码。
        - payload (dict[str, Any]): 响应体。
        """
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - 覆写父类签名
        """把访问日志写到 stderr（stdout 留给启动横幅）。

        参数:
            - format (str): 父类给的格式串。
            - *args (Any): 父类给的参数。
        """
        print(f"[mock-asr] {self.address_string()} {format % args}", file=sys.stderr, flush=True)


def parse_args(argv: list[str]) -> argparse.Namespace:
    """解析命令行参数。

    参数:
    - argv (list[str]): 命令行参数列表。

    返回:
    - argparse.Namespace: 解析结果。
    """
    parser = argparse.ArgumentParser(description="本地验收用的假 ASR 网关（仅供本地验收，绝不进生产）")
    parser.add_argument(
        "--host",
        default=os.environ.get("MOCK_ASR_HOST", DEFAULT_HOST),
        help=f"监听地址（默认 {DEFAULT_HOST}，可用 MOCK_ASR_HOST 覆盖）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MOCK_ASR_PORT", DEFAULT_PORT)),
        help=f"监听端口（默认 {DEFAULT_PORT}，可用 MOCK_ASR_PORT 覆盖）",
    )
    parser.add_argument(
        "--transcript",
        default=os.environ.get("MOCK_ASR_TRANSCRIPT", DEFAULT_TRANSCRIPT),
        help="返回的转写文本（默认带 [mock-asr] 标记，可用 MOCK_ASR_TRANSCRIPT 覆盖）",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=float(os.environ.get("MOCK_ASR_DURATION", DEFAULT_DURATION)),
        help=f"返回的时长秒数（默认 {DEFAULT_DURATION}，可用 MOCK_ASR_DURATION 覆盖）",
    )
    parser.add_argument(
        "--no-verbose",
        action="store_true",
        default=os.environ.get("MOCK_ASR_NO_VERBOSE", "") not in ("", "0", "false", "False"),
        help="不认 response_format=verbose_json（用来验证后端的 400 降级重试；MOCK_ASR_NO_VERBOSE=1 同样生效）",
    )
    parser.add_argument(
        "--fail",
        action="store_true",
        default=os.environ.get("MOCK_ASR_FAIL", "") not in ("", "0", "false", "False"),
        help="所有转写请求都回 500（用来验证「失败但材料仍在库」；MOCK_ASR_FAIL=1 同样生效）",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """入口。

    参数:
    - argv (list[str]): 命令行参数列表。

    返回:
    - int: 退出码（0 正常）。
    """
    args = parse_args(argv)

    handler = type(
        "BoundMockAsrHandler",
        (MockAsrHandler,),
        {
            "transcript": args.transcript,
            "duration": args.duration,
            "reject_verbose": bool(args.no_verbose),
            "fail_mode": bool(args.fail),
        },
    )
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    httpd.daemon_threads = True

    print("=" * 70, file=sys.stderr)
    print("[mock-asr] ⚠️  假 ASR 网关已启动 —— 仅供本地验收，绝不进生产 ⚠️", file=sys.stderr)
    print(f"[mock-asr] 监听：http://{args.host}:{args.port}{_TRANSCRIPTIONS_PATH}", file=sys.stderr)
    print(f"[mock-asr] 转写文本：{args.transcript}", file=sys.stderr)
    print(f"[mock-asr] 时长：{args.duration}s　verbose 降级：{bool(args.no_verbose)}　强制故障：{bool(args.fail)}", file=sys.stderr)
    print("[mock-asr] 后端接入：ASR_BASE_URL=http://127.0.0.1:%d/v1 ASR_MODEL=mock-asr" % args.port, file=sys.stderr)
    print("=" * 70, file=sys.stderr)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[mock-asr] 已停止", file=sys.stderr)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
