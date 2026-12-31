from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DJANGO_DIR = Path(__file__).resolve().parent.parent


def _load_local_settings(env_file: Path, *, disable: bool) -> list[str]:
    env = os.environ.copy()
    for key in (
        "DATABASE_URL",
        "DJANGO_ACCOUNT_ALLOW_REGISTRATION",
        "DJANGO_READ_DOT_ENV_FILE",
    ):
        env.pop(key, None)
    env["HRP_LOCAL_ENV_FILE"] = str(env_file)
    if disable:
        env["HRP_DISABLE_LOCAL_ENV"] = "1"
    else:
        env.pop("HRP_DISABLE_LOCAL_ENV", None)
    script = (
        "import config.settings.local as local\n"
        "print(local.ACCOUNT_ALLOW_REGISTRATION)\n"
        "print(local.DATABASES['default']['ENGINE'])\n"
        "print(local.DATABASES['default'].get('NAME', ''))\n"
    )
    completed = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script],
        cwd=DJANGO_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip().splitlines()


def test_local_settings_load_dotenv_before_base(tmp_path):
    env_file = tmp_path / ".env.test"
    db_path = tmp_path / "from-env.sqlite3"
    env_file.write_text(
        f"DATABASE_URL=sqlite:///{db_path}\nDJANGO_ACCOUNT_ALLOW_REGISTRATION=true\n",
        encoding="utf-8",
    )
    lines = _load_local_settings(env_file, disable=False)
    assert lines[0] == "True"
    assert lines[1].endswith("sqlite3")
    assert lines[2] == str(db_path)


def test_local_settings_skip_dotenv_when_disabled(tmp_path):
    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "DJANGO_ACCOUNT_ALLOW_REGISTRATION=true\n"
        "DATABASE_URL=sqlite:////tmp/should-not-load.sqlite3\n",
        encoding="utf-8",
    )
    lines = _load_local_settings(env_file, disable=True)
    assert lines[0] == "False"
    assert lines[1].endswith("sqlite3")
    assert not lines[2].endswith("should-not-load.sqlite3")
