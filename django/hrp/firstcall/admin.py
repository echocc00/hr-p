from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import FirstCallBrief
from .models import FirstCallMaterial
from .models import FirstCallNode
from .models import FirstCallPoint


@admin.register(FirstCallMaterial)
class FirstCallMaterialAdmin(ModelAdmin):
    list_display = ["title", "source_type", "case", "created_by", "created_at"]
    list_filter = ["source_type"]
    search_fields = ["title"]


@admin.register(FirstCallNode)
class FirstCallNodeAdmin(ModelAdmin):
    list_display = ["case", "node", "version", "is_stale", "created_by", "created_at"]
    list_filter = ["node", "is_stale"]
    search_fields = ["case__code", "node"]


@admin.register(FirstCallBrief)
class FirstCallBriefAdmin(ModelAdmin):
    list_display = ["case", "version", "status", "created_by", "created_at"]
    list_filter = ["status"]
    search_fields = ["case__code", "case__title"]


@admin.register(FirstCallPoint)
class FirstCallPointAdmin(ModelAdmin):
    list_display = ["brief", "kind", "key", "name", "decision", "strength", "order"]
    list_filter = ["kind", "decision"]
    search_fields = ["key", "name"]
