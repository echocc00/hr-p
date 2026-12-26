from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import CallPrep
from .models import CallPrepItem


@admin.register(CallPrep)
class CallPrepAdmin(ModelAdmin):
    list_display = ["case", "version", "status", "created_by", "created_at"]
    list_filter = ["status"]
    search_fields = ["case__code", "case__title"]


@admin.register(CallPrepItem)
class CallPrepItemAdmin(ModelAdmin):
    list_display = ["callprep", "section", "order"]
    search_fields = ["section"]
