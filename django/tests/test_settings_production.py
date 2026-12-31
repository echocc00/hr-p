"""生产配置回归: DEBUG 强制关闭, Fake 适配器默认 fail-closed, 可信代理解析."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DJANGO_DIR = Path(__file__).resolve().parent.parent

_SCRUB_KEYS = (
    "DJANGO_DEBUG",
    "HRP_ALLOW_FAKE",
    "HRP_TRUSTED_PROXY_IPS",
    "HRP_LOCAL_ENV_FILE",
)


def _load_production_settings(**extra: str) -> dict[str, str]:
    env = os.environ.copy()
    for key in _SCRUB_KEYS:
        env.pop(key, None)
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.production",
            "DJANGO_SECRET_KEY": "production-settings-test-key-not-real",
            "DJANGO_ADMIN_URL": "admin/",
            "DATABASE_URL": "postgres://user:pass@127.0.0.1:5432/hrp",
            "HRP_DISABLE_LOCAL_ENV": "1",
        }
    )
    env.update(extra)
    script = (
        "import config.settings.production as prod\n"
        "print(prod.DEBUG)\n"
        "print(prod.ALLOW_FAKE_PROVIDERS)\n"
        "print(','.join(item.strip() for item in prod.TRUSTED_PROXY_IPS))\n"
    )
    completed = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script],
        cwd=DJANGO_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = completed.stdout.strip().splitlines()
    return {
        "DEBUG": lines[0],
        "ALLOW_FAKE_PROVIDERS": lines[1],
        "TRUSTED_PROXY_IPS": lines[2],
    }


def test_production_forces_debug_off_and_fake_disabled():
    loaded = _load_production_settings(DJANGO_DEBUG="true", HRP_ALLOW_FAKE="")
    assert loaded["DEBUG"] == "False"
    assert loaded["ALLOW_FAKE_PROVIDERS"] == "False"
    assert loaded["TRUSTED_PROXY_IPS"] == "127.0.0.1,::1"


def test_production_requires_explicit_hrp_allow_fake_and_trusted_proxy():
    loaded = _load_production_settings(
        HRP_ALLOW_FAKE="1",
        HRP_TRUSTED_PROXY_IPS="10.0.0.0/8, 172.16.0.1",
    )
    assert loaded["ALLOW_FAKE_PROVIDERS"] == "True"
    assert loaded["TRUSTED_PROXY_IPS"] == "10.0.0.0/8,172.16.0.1"
