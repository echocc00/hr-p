from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Verdict


@admin.register(Verdict)
class VerdictAdmin(ModelAdmin):
    list_display = ["case", "round_no", "decision", "confirmed_by", "created_at"]
    list_filter = ["decision"]
    search_fields = ["case__code", "case__title"]
