#!/usr/bin/env python3
# ruff: noqa: RUF001, RUF003
# ============================================================================
# ⚠️⚠️⚠️ 仅供本地验收使用，绝不进生产 ⚠️⚠️⚠️
#
# 假「第三方联系人数据网关」（通用 HTTP JSON 协议），只做两件事：
#   ① GET /health 就绪探针；
#   ② POST /contact/enrich：按目标姓名返回固定的合成演示候选
#      （周明 → 邮箱/领英/X；陈岚 → 电话；其他 → 空列表）。
#
# 存在理由：本地没有真实第三方数据服务 Key，隔离金路径脚本
# （scripts/verify_outreach_lookup_flow.sh）必须走一次真实 HTTP 适配器
# （HRP_CONTACT_PROVIDER=http_json），否则「跑得通」只是断言不是事实。
#
# 边界：不做鉴权、不限流、不落库、不记业务日志；返回内容全是合成演示数据，
# 不能用于任何业务判断；绝不指向生产地址。
#
# 用法：python3 scripts/mock_lookup_gateway.py --host 127.0.0.1 --port 9098
# ============================================================================
"""本地验收用的假第三方联系人数据网关（仅供本地验收，绝不进生产）。"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def results_for(payload: dict[str, Any]) -> list[dict[str, str]]:
    """按姓名返回固定的合成演示候选（不含真实个人信息）。"""
    name = str(payload.get("name") or "")
    if "周明" in name:
        return [
            {
                "kind": "email",
                "value": "zhou.ming@example.com",
                "label": "工作邮箱",
                "source_url": "https://example.com/team/zhouming",
                "evidence": "本地 mock 网关合成数据（仅用于验收）",
            },
            {
                "kind": "linkedin",
                "value": "https://www.linkedin.com/in/zhouming-demo",
                "label": "领英",
                "source_url": "https://www.linkedin.com/in/zhouming-demo",
                "evidence": "本地 mock 网关合成数据（仅用于验收）",
            },
            {
                "kind": "social",
                "value": "https://x.com/zhouming_demo",
                "label": "X（Twitter）",
                "source_url": "https://x.com/zhouming_demo",
                "evidence": "本地 mock 网关合成数据（仅用于验收）",
            },
        ]
    if "陈岚" in name:
        return [
            {
                "kind": "phone",
                "value": "+86 138 0000 1234",
                "label": "工作电话",
                "source_url": "https://example.com/contact",
                "evidence": "本地 mock 网关合成数据（仅用于验收）",
            }
        ]
    return []


class LookupGatewayHandler(BaseHTTPRequestHandler):
    server_version = "MockLookupGateway/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/contact/enrich":
            self._send_json(404, {"error": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "invalid_json"})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "invalid_payload"})
            return
        self._send_json(200, {"results": results_for(payload)})


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="本地验收用假第三方联系人数据网关")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9098)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    httpd = ThreadingHTTPServer((args.host, args.port), LookupGatewayHandler)
    httpd.daemon_threads = True
    print("=" * 70, file=sys.stderr)
    print("[mock-lookup] ⚠️  假第三方联系人网关已启动 —— 仅供本地验收 ⚠️", file=sys.stderr)
    print(
        f"[mock-lookup] 监听：http://{args.host}:{args.port}/contact/enrich",
        file=sys.stderr,
    )
    print("=" * 70, file=sys.stderr)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[mock-lookup] 已停止", file=sys.stderr)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
