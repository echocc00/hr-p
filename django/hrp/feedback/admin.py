from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Feedback


@admin.register(Feedback)
class FeedbackAdmin(ModelAdmin):
    list_display = ["case", "author", "rating", "created_at"]
    search_fields = ["case__code", "content"]
