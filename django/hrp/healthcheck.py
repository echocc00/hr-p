# ruff: noqa: RUF002
"""容器健康检查：按 GUNICORN_BIND 探活，并用 ALLOWED_HOSTS 首项构造 Host。"""

from __future__ import annotations

import http.client
import os
import socket
import sys
from http import HTTPStatus

DEFAULT_BIND = "0.0.0.0:8000"
DEFAULT_HOST = "example.com"
PROBE_PATH = "/login/"
PROBE_TIMEOUT = 3.0


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path
        self._socket_timeout = timeout

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self._socket_timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def _healthcheck_host() -> str:
    raw = os.environ.get("DJANGO_ALLOWED_HOSTS", "")
    for entry in raw.split(","):
        host = entry.strip().lstrip(".")
        if host and host != "*":
            return host
    return DEFAULT_HOST


def _bind_target(bind: str) -> tuple[str, int] | str:
    value = bind.strip() or DEFAULT_BIND
    if value.startswith("unix:"):
        path = value[len("unix:") :]
        if path.startswith("//"):
            path = path[2:]
        return path
    if value.startswith("["):
        end = value.find("]")
        if end > 0:
            host = value[1:end]
            rest = value[end + 1 :]
            port_text = rest[1:] if rest.startswith(":") else ""
        else:
            host, port_text = value, ""
    else:
        host, sep, port_text = value.rpartition(":")
        if not sep:
            host, port_text = value, ""
    port = int(port_text or "8000")
    if host in ("", "0.0.0.0"):  # noqa: S104 - 仅解析配置; 不绑定端口
        host = "127.0.0.1"
    elif host in ("::", "[::]"):
        host = "::1"
    return host, port


def _connection(timeout: float = PROBE_TIMEOUT) -> http.client.HTTPConnection:
    target = _bind_target(os.environ.get("GUNICORN_BIND", DEFAULT_BIND))
    if isinstance(target, str):
        return _UnixHTTPConnection(target, timeout)
    host, port = target
    return http.client.HTTPConnection(host, port, timeout=timeout)


def main() -> int:
    host = _healthcheck_host()
    conn: http.client.HTTPConnection | None = None
    try:
        conn = _connection()
        conn.request("GET", PROBE_PATH, headers={"Host": host})
        response = conn.getresponse()
        status = response.status
        response.read()
    except OSError, ValueError, http.client.HTTPException:
        return 1
    finally:
        if conn is not None:
            conn.close()
    return 0 if HTTPStatus.OK <= status < HTTPStatus.BAD_REQUEST else 1


if __name__ == "__main__":
    sys.exit(main())
