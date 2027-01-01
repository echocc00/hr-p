from __future__ import annotations

import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from hrp import healthcheck


def _start_http_probe(status: int):
    seen_hosts: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen_hosts.append(self.headers.get("Host", ""))
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, seen_hosts


@pytest.mark.parametrize("status", [200, 301, 302, 399])
def test_healthcheck_accepts_2xx_3xx_with_allowed_host(monkeypatch, status):
    server, thread, seen_hosts = _start_http_probe(status)
    try:
        port = int(server.server_address[1])
        monkeypatch.setenv("GUNICORN_BIND", f"127.0.0.1:{port}")
        monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "hrp.example.com, localhost")
        assert healthcheck.main() == 0
        assert seen_hosts == ["hrp.example.com"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize("status", [400, 403, 404, 500])
def test_healthcheck_rejects_non_2xx_3xx(monkeypatch, status):
    server, thread, seen_hosts = _start_http_probe(status)
    try:
        port = int(server.server_address[1])
        monkeypatch.setenv("GUNICORN_BIND", f"127.0.0.1:{port}")
        monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "hrp.example.com")
        assert healthcheck.main() == 1
        assert seen_hosts == ["hrp.example.com"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_healthcheck_allowed_host_strips_dot_and_falls_back(monkeypatch):
    server, thread, seen_hosts = _start_http_probe(301)
    try:
        port = int(server.server_address[1])
        monkeypatch.setenv("GUNICORN_BIND", f"127.0.0.1:{port}")
        monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", " .example.com , localhost")
        assert healthcheck.main() == 0
        monkeypatch.delenv("DJANGO_ALLOWED_HOSTS", raising=False)
        assert healthcheck.main() == 0
        assert seen_hosts == ["example.com", "example.com"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    ("bind", "expected"),
    [
        ("0.0.0.0:8000", ("127.0.0.1", 8000)),
        ("0.0.0.0:18000", ("127.0.0.1", 18000)),
        ("[::]:8000", ("::1", 8000)),
        ("127.0.0.1:9000", ("127.0.0.1", 9000)),
        ("", ("127.0.0.1", 8000)),
    ],
)
def test_healthcheck_bind_target_parses_wildcard_and_ipv6(bind, expected):
    assert healthcheck._bind_target(bind) == expected  # noqa: SLF001


def test_healthcheck_supports_unix_socket_bind(monkeypatch):
    socket_path = f"/tmp/hrp-hc-{os.getpid()}-{time.time_ns()}.sock"  # noqa: S108
    seen: list[str] = []

    def serve() -> None:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(socket_path)
            server.listen(1)
            conn, _ = server.accept()
            with conn:
                seen.append(conn.recv(4096).decode("latin1", "replace"))
                conn.sendall(
                    b"HTTP/1.1 301 Moved Permanently\r\nContent-Length: 0\r\n\r\n"
                )

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if Path(socket_path).exists():
                break
            time.sleep(0.01)
        monkeypatch.setenv("GUNICORN_BIND", f"unix://{socket_path}")
        monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "hrp.example.com")
        assert healthcheck.main() == 0
    finally:
        thread.join(timeout=2)
        Path(socket_path).unlink(missing_ok=True)
    assert any("host: hrp.example.com" in request.lower() for request in seen)
