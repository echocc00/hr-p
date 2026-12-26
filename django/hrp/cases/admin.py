from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Candidate
from .models import Case
from .models import Resume


@admin.register(Case)
class CaseAdmin(ModelAdmin):
    list_display = ["code", "title", "stage", "status", "owner", "team", "updated_at"]
    list_filter = ["stage", "status", "team"]
    search_fields = ["code", "title"]


@admin.register(Candidate)
class CandidateAdmin(ModelAdmin):
    list_display = ["name", "company", "position", "case"]
    search_fields = ["name", "company", "position"]


@admin.register(Resume)
class ResumeAdmin(ModelAdmin):
    list_display = ["file_name", "candidate", "is_primary", "uploaded_at"]
    list_filter = ["is_primary"]
    search_fields = ["file_name"]
