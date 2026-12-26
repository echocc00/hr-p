"""生产环境 SECRET_KEY 启动强校验。

背景：``app/config/setting.py`` 的 SECRET_KEY 有公开字面默认值且全文件没有针对它的
启动校验；生产若漏配环境变量，JWT 会用公开默认值签名（与 CVE-2026-111642 同一风险模式）。
"""

from __future__ import annotations

import pytest

from app.common.enums import EnvironmentEnum
from app.config.setting import Settings

DEFAULT_SECRET_KEY = Settings.model_fields["SECRET_KEY"].default


def test_prod_rejects_default_secret_key() -> None:
    with pytest.raises(ValueError) as excinfo:
        Settings(_env_file=None, ENVIRONMENT=EnvironmentEnum.PROD, SECRET_KEY=DEFAULT_SECRET_KEY)
    assert "SECRET_KEY" in str(excinfo.value)


def test_prod_rejects_empty_secret_key() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, ENVIRONMENT=EnvironmentEnum.PROD, SECRET_KEY="")


def test_prod_accepts_custom_secret_key() -> None:
    s = Settings(_env_file=None, ENVIRONMENT=EnvironmentEnum.PROD, SECRET_KEY="a-strong-prod-secret")
    assert s.SECRET_KEY == "a-strong-prod-secret"


def test_dev_allows_default_secret_key() -> None:
    s = Settings(_env_file=None, ENVIRONMENT=EnvironmentEnum.DEV, SECRET_KEY=DEFAULT_SECRET_KEY)
    assert s.SECRET_KEY == DEFAULT_SECRET_KEY
