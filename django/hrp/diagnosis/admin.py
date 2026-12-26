from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Diagnosis
from .models import DiagnosisItem


@admin.register(Diagnosis)
class DiagnosisAdmin(ModelAdmin):
    list_display = ["case", "version", "status", "created_by", "created_at"]
    list_filter = ["status"]
    search_fields = ["case__code", "case__title"]


@admin.register(DiagnosisItem)
class DiagnosisItemAdmin(ModelAdmin):
    list_display = ["diagnosis", "dimension", "decision", "order"]
    list_filter = ["decision"]
    search_fields = ["dimension"]
