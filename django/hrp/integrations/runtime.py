# ruff: noqa: RUF002
"""外部服务适配器的运行期策略（生产 fail-closed，本地/测试允许 Fake）。"""

from __future__ import annotations

from django.conf import settings


def fake_providers_allowed() -> bool:
    """是否允许 Fake LLM / Fake 搜索 / Fake 第三方数据适配器。

    本地与测试设置在 ``config.settings.base`` 显式允许
    （``ALLOW_FAKE_PROVIDERS=True``）；生产设置默认 ``False``，自定义设置未显式
    声明时也按 fail-closed 处理（缺省 ``False``），未配置真实服务时直接给出可读
    配置错误，仅显式设置 ``HRP_ALLOW_FAKE=1`` 才放行演示数据。
    """
    return bool(getattr(settings, "ALLOW_FAKE_PROVIDERS", False))
