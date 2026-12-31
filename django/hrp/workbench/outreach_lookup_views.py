# ruff: noqa: RUF002
"""工作台「自动查找联系方式」视图：运行查找、采纳候选、忽略候选。"""

from __future__ import annotations

from typing import Any

from django.views import View

from hrp.integrations.long_tasks import LongTaskBusyError
from hrp.integrations.long_tasks import long_task_slot
from hrp.outreach import lookup_services
from hrp.outreach.errors import OutreachError

from .outreach_views import _outreach_detail_redirect
from .outreach_views import _OutreachAccessMixin
from .outreach_views import _render_outreach_detail


class OutreachLookupRunView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int):
        target = self.get_target(pk, action="update")
        try:
            with long_task_slot(user=request.user):
                lookup_services.run_lookup(
                    target=target,
                    user=request.user,
                    sources=list(request.POST.getlist("sources")),
                    public_urls=request.POST.get("public_urls", ""),
                    usernames=request.POST.get("usernames", ""),
                )
        except LongTaskBusyError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "lookup_run")


class OutreachLookupAdoptView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, candidate_id: int):
        target = self.get_target(pk, action="update")
        try:
            lookup_services.adopt_candidate(
                target=target, candidate_id=candidate_id, user=request.user
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "lookup_adopt")


class OutreachLookupDismissView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, candidate_id: int):
        target = self.get_target(pk, action="update")
        try:
            lookup_services.dismiss_candidate(
                target=target, candidate_id=candidate_id, user=request.user
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "lookup_dismiss")
