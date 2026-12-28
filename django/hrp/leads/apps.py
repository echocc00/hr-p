from __future__ import annotations

from django.apps import AppConfig


class LeadsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "hrp.leads"
    verbose_name = "职位线索"
