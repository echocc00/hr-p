from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(ModelAdmin):
    list_display = [
        "created_at",
        "actor",
        "action",
        "object_type",
        "object_id",
        "request_id",
    ]
    list_filter = ["action", "object_type"]
    search_fields = ["action", "object_type", "object_id"]
    readonly_fields = [
        "actor",
        "action",
        "object_type",
        "object_id",
        "before",
        "after",
        "request_id",
        "ip_address",
        "created_at",
    ]
    fields = readonly_fields  # type: ignore[assignment]

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
