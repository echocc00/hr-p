from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import EmployerCandidate
from .models import LeadCrawlBatch
from .models import LeadMatchRun
from .models import LeadPost


@admin.register(LeadPost)
class LeadPostAdmin(ModelAdmin):
    list_display = [
        "title",
        "publisher",
        "city",
        "status",
        "priority",
        "owner",
        "team",
        "updated_at",
    ]
    list_filter = ["status", "priority", "source_kind", "team"]
    search_fields = ["title", "publisher", "confirmed_company", "external_id"]


@admin.register(LeadMatchRun)
class LeadMatchRunAdmin(ModelAdmin):
    list_display = [
        "lead",
        "version",
        "provider",
        "llm_provider",
        "result_count",
        "candidate_count",
        "created_at",
    ]
    list_filter = ["provider", "llm_provider"]
    search_fields = ["lead__title"]


@admin.register(EmployerCandidate)
class EmployerCandidateAdmin(ModelAdmin):
    list_display = [
        "company",
        "lead",
        "confidence",
        "score",
        "rank",
        "status",
        "created_at",
    ]
    list_filter = ["confidence", "status"]
    search_fields = ["company", "lead__title"]


@admin.register(LeadCrawlBatch)
class LeadCrawlBatchAdmin(ModelAdmin):
    list_display = [
        "created_by",
        "fetched",
        "imported",
        "duplicates",
        "skipped",
        "limit_reached",
        "created_at",
    ]
    list_filter = ["limit_reached"]
