from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import MarketSignal
from .models import SignalAssessmentFeedback
from .models import SignalAssessmentRun


@admin.register(MarketSignal)
class MarketSignalAdmin(ModelAdmin):
    list_display = ["pk", "judgment_at", "owner", "team", "lead_post", "updated_at"]
    list_filter = ["team"]
    search_fields = ["raw_material", "client_context", "team_context"]


@admin.register(SignalAssessmentRun)
class SignalAssessmentRunAdmin(ModelAdmin):
    list_display = [
        "signal",
        "version",
        "status",
        "review_status",
        "llm_provider",
        "created_at",
    ]
    list_filter = ["status", "review_status", "llm_provider"]
    search_fields = ["signal__raw_material"]


@admin.register(SignalAssessmentFeedback)
class SignalAssessmentFeedbackAdmin(ModelAdmin):
    list_display = ["run", "reviewer", "rules_changed", "created_at"]
    list_filter = ["rules_changed"]
    search_fields = ["feedback_text"]
