from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import IntegrationConfig


@admin.register(IntegrationConfig)
class IntegrationConfigAdmin(ModelAdmin):
    list_display = ["provider", "name", "endpoint", "api_key_env", "is_enabled"]
    list_filter = ["provider", "is_enabled"]
    search_fields = ["name", "endpoint"]
