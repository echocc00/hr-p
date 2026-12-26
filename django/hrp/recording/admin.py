from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Recording
from .models import Transcript


@admin.register(Recording)
class RecordingAdmin(ModelAdmin):
    list_display = [
        "file_name",
        "case",
        "duration_seconds",
        "status",
        "uploaded_by",
        "created_at",
    ]
    list_filter = ["status"]
    search_fields = ["file_name", "case__code"]


@admin.register(Transcript)
class TranscriptAdmin(ModelAdmin):
    list_display = ["recording", "language", "created_at"]
    search_fields = ["recording__file_name"]
