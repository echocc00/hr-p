# ruff: noqa: RUF001, RUF002, PLR2004
"""安全响应头（CSP）与 URL scheme 统一校验回归测试。"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from hrp.integrations.urls import is_http_url
from hrp.integrations.urls import validate_http_url

pytestmark = pytest.mark.django_db

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "hrp"
INLINE_SCRIPT_RE = re.compile(r"<script\b(?![^>]*\bsrc=)[^>]*>", re.IGNORECASE)


@pytest.mark.parametrize(
    "value",
    [
        "https://example.com",
        "http://example.com/path?q=1#frag",
        "https://sub.example.com:8443/a",
        "  https://example.com/trimmed  ",
    ],
)
def test_is_http_url_accepts_http_and_https(value):
    assert is_http_url(value) is True
    assert validate_http_url(value) == value.strip()


@pytest.mark.parametrize(
    "value",
    [
        "",
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://example.com/x",
        "//example.com/x",
        "http://",
        "https:///path",
        "http://user:pass@example.com/",
        "http://example.com/a b",
        "http://example.com/a\nb",
        "http://example.com:99999/",
        None,
        123,
        "https://example.com/" + "a" * 600,
    ],
)
def test_is_http_url_rejects_unsafe_or_malformed(value):
    assert is_http_url(value) is False
    assert validate_http_url(value) is None


def test_csp_header_present_on_login_and_admin_pages(client):
    for url in ["/login/", "/admin/login/"]:
        response = client.get(url)
        assert response.status_code == 200, url
        csp = response["Content-Security-Policy"]
        directives = {
            part.split(" ", 1)[0]: part
            for part in (piece.strip() for piece in csp.split(";"))
            if part
        }
        assert directives["default-src"] == "default-src 'self'"
        assert directives["script-src"] == "script-src 'self' 'unsafe-eval'"
        assert "'unsafe-inline'" not in directives["script-src"]
        assert directives["frame-ancestors"] == "frame-ancestors 'none'"
        assert directives["object-src"] == "object-src 'none'"


def test_csp_header_present_on_authenticated_workbench_page(client):
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    user = get_user_model().objects.create_user(username="csp-user")
    client.force_login(user)
    response = client.get("/")
    assert response.status_code == 200
    assert "script-src 'self' 'unsafe-eval'" in response["Content-Security-Policy"]


def test_workbench_templates_have_no_inline_scripts():
    offenders: list[str] = []
    for path in sorted(TEMPLATES_DIR.glob("workbench/templates/**/*.html")):
        text = path.read_text(encoding="utf-8")
        if INLINE_SCRIPT_RE.search(text):
            offenders.append(str(path.relative_to(TEMPLATES_DIR)))
    assert offenders == [], f"发现内联脚本（CSP 会阻止）：{offenders}"
    theme_init = (
        TEMPLATES_DIR / "workbench/templates/workbench/_theme_init.html"
    ).read_text(encoding="utf-8")
    assert "workbench/js/theme-init.js" in theme_init
    base = (TEMPLATES_DIR / "workbench/templates/workbench/base.html").read_text(
        encoding="utf-8"
    )
    assert "workbench/js/workbench.js" in base
