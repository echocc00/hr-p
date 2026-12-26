from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import RubricCriterion
from .models import RubricVersion


@admin.register(RubricVersion)
class RubricVersionAdmin(ModelAdmin):
    list_display = ["name", "version", "status", "published_at", "created_at"]
    list_filter = ["status"]
    search_fields = ["name", "version"]


@admin.register(RubricCriterion)
class RubricCriterionAdmin(ModelAdmin):
    list_display = ["version", "key", "title", "weight", "order", "is_required"]
    list_filter = ["is_required"]
    search_fields = ["key", "title"]
