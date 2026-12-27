#!/usr/bin/env python3
"""UI 审计用本地静态服务器。

把渲染好的快照 HTML 与 Django staticfiles（含本地 woff2 字体）放在同一源下，
供 design-audit / mobile-audit / ui_1280_guard 通过 http:// 访问，
避免 file:// 页面跨域加载字体被 CORS 拦截。
"""

from __future__ import annotations

import argparse
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
DJANGO_DIR = REPO_ROOT / "django"
# Django admin 的 JS 依赖 jsi18n 提供 interpolate/gettext；静态快照里用等价桩替代动态视图
JSI18N_STUB = (
    "window.gettext = window.gettext || function (s) { return s; };\n"
    "window.ngettext = window.ngettext || function (s, p, n) { return n === 1 ? s : p; };\n"
    "window.interpolate = window.interpolate || function (fmt, obj, named) {\n"
    "  if (named) {\n"
    "    return String(fmt).replace(/%\\((\\w+)\\)s/g, function (m, k) {\n"
    "      return k in obj ? obj[k] : m;\n"
    "    });\n"
    "  }\n"
    "  var i = 0;\n"
    "  return String(fmt).replace(/%s/g, function () {\n"
    "    return i < obj.length ? obj[i++] : '';\n"
    "  });\n"
    "};\n"
)
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve UI snapshots + Django static")
    parser.add_argument("--root", required=True, help="快照目录")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    sys.path.insert(0, str(DJANGO_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
    import django

    django.setup()
    from django.contrib.staticfiles import finders

    root = Path(args.root).resolve()

    def resolve(rel: str) -> Path | None:
        if rel.startswith("static/"):
            found = finders.find(rel[len("static/") :])
            if found:
                return Path(found)
        candidate = (root / rel).resolve()
        if candidate == root or root in candidate.parents:
            if candidate.is_file():
                return candidate
        return None

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802
            path = unquote(urlsplit(self.path).path)
            if path.startswith("/admin/jsi18n/"):
                data = JSI18N_STUB.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
                return
            rel = path.lstrip("/") or "login.html"
            file_path = resolve(rel)
            if file_path is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            data = file_path.read_bytes()
            ctype = CONTENT_TYPES.get(file_path.suffix) or (
                mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            )
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"serving snapshots {root} at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
