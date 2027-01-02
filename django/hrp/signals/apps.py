from __future__ import annotations

from django.apps import AppConfig


class SignalsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "hrp.signals"
    verbose_name = "市场信号判断"
