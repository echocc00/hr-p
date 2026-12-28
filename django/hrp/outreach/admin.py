from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import OutreachEvent
from .models import OutreachFact
from .models import OutreachLookupCandidate
from .models import OutreachLookupRun
from .models import OutreachSequence
from .models import OutreachTarget
from .models import OutreachTouch


@admin.register(OutreachTarget)
class OutreachTargetAdmin(ModelAdmin):
    list_display = [
        "name",
        "company",
        "position",
        "status",
        "email",
        "phone",
        "owner",
        "team",
        "updated_at",
    ]
    list_filter = ["status", "team"]
    search_fields = ["name", "company", "position", "email", "phone"]


@admin.register(OutreachFact)
class OutreachFactAdmin(ModelAdmin):
    list_display = ["title", "target", "credibility", "created_by", "created_at"]
    list_filter = ["credibility"]
    search_fields = ["title", "content", "target__name"]


@admin.register(OutreachSequence)
class OutreachSequenceAdmin(ModelAdmin):
    list_display = ["target", "version", "status", "provider", "created_at"]
    list_filter = ["status", "provider"]
    search_fields = ["target__name"]


@admin.register(OutreachTouch)
class OutreachTouchAdmin(ModelAdmin):
    list_display = [
        "target",
        "sequence",
        "round_no",
        "day_offset",
        "channel",
        "status",
        "sent_via",
        "updated_at",
    ]
    list_filter = ["channel", "status"]
    search_fields = ["target__name", "subject", "body"]


@admin.register(OutreachEvent)
class OutreachEventAdmin(ModelAdmin):
    list_display = ["target", "kind", "channel", "phone", "actor", "created_at"]
    list_filter = ["kind", "channel"]
    search_fields = ["target__name", "phone", "detail"]


@admin.register(OutreachLookupRun)
class OutreachLookupRunAdmin(ModelAdmin):
    list_display = ["target", "sources", "created_by", "created_at"]
    search_fields = ["target__name"]


@admin.register(OutreachLookupCandidate)
class OutreachLookupCandidateAdmin(ModelAdmin):
    list_display = [
        "target",
        "source",
        "provider",
        "kind",
        "value",
        "status",
        "adopted_by",
        "created_at",
    ]
    list_filter = ["source", "kind", "status"]
    search_fields = ["target__name", "value", "label", "provider"]
