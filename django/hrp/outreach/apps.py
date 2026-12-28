from __future__ import annotations

from django.apps import AppConfig


class OutreachConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "hrp.outreach"
    verbose_name = "多轮个性化触达"
