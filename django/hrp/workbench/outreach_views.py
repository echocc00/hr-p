# ruff: noqa: RUF001, RUF002
"""工作台「多轮个性化触达」视图：目标库、新建目标、目标事实与 4 轮序列操作。"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView
from django.views.generic import TemplateView

from hrp.accounts.services import assert_can_access
from hrp.leads import search_providers
from hrp.outreach import lookup_providers
from hrp.outreach import lookup_services
from hrp.outreach import services as outreach_services
from hrp.outreach.constants import CREDIBILITIES
from hrp.outreach.constants import CREDIBILITY_LABELS
from hrp.outreach.constants import LOOKUP_SOURCE_LABELS
from hrp.outreach.constants import LOOKUP_SOURCES
from hrp.outreach.constants import TARGET_STATUS_LABELS
from hrp.outreach.constants import TARGET_STATUSES
from hrp.outreach.errors import OutreachError
from hrp.outreach.models import OutreachTarget

OUTREACH_NOTICES: dict[str, str] = {
    "target_created": "目标已创建，请先补充事实素材再生成触达序列。",
    "fact_add": "事实素材已添加。",
    "fact_delete": "事实素材已删除。",
    "generate": "已生成 4 轮触达序列草稿，请检查/编辑后确认。",
    "touch_edit": "触达轮次已保存。",
    "confirm": "序列已确认，目标进入触达中；可人工外发后标记已发送。",
    "sent": "已标记该轮为已发送。",
    "email_sent": "已通过已配置邮箱发送并记录。",
    "reply": "已记录回复，剩余待执行轮次已停止。",
    "phone_obtained": "已记录拿到电话，目标完成转化，剩余轮次已停止。",
    "declined": "已记录拒绝，剩余待执行轮次已停止。",
    "lookup_run": "自动查找已完成：候选仅供参考，请逐条核实后采纳或忽略。",
    "lookup_adopt": "候选已采纳并写入目标。",
    "lookup_dismiss": "候选已忽略。",
}

LOOKUP_SOURCE_DESCRIPTIONS: dict[str, str] = {
    "public_web": "抓取你贴入或搜索返回的公网页面（跳过社交平台站内）",
    "third_party": "调用已配置的第三方数据服务（未配置时只提示，不伪造）",
    "social": "复用 Maigret 按英文用户名/邮箱前缀检索公开主页",
}


class _OutreachAccessMixin(LoginRequiredMixin):
    """Resolve a target by pk (404 if missing) and enforce row-level scope (403)."""

    def get_target(self, pk: int, action: str = "view") -> OutreachTarget:
        target = get_object_or_404(
            OutreachTarget.objects.select_related("owner", "team"), pk=pk
        )
        assert_can_access(self.request.user, target, action=action)
        return target


def _outreach_detail_context(
    target: OutreachTarget,
    *,
    notice: str = "",
    error_message: str = "",
) -> dict[str, Any]:
    latest = outreach_services.latest_sequence(target)
    touches = list(latest.touches.order_by("round_no")) if latest is not None else []
    sequences = list(target.sequences.order_by("-version", "-id")[:5])
    facts = list(target.facts.order_by("id"))
    events = outreach_services.latest_events(target)
    latest_lookup_run = lookup_services.latest_lookup_run(target)
    lookup_errors = []
    if latest_lookup_run is not None:
        lookup_errors = [
            {
                "source": str(item.get("source") or ""),
                "source_label": LOOKUP_SOURCE_LABELS.get(
                    str(item.get("source") or ""), str(item.get("source") or "")
                ),
                "message": str(item.get("message") or ""),
            }
            for item in (latest_lookup_run.errors or [])
            if isinstance(item, dict)
        ]
    provider_configured, provider_hint = lookup_providers.contact_provider_status()
    search_configured, search_hint = search_providers.search_provider_status()
    return {
        "target": target,
        "facts": facts,
        "latest_sequence": latest,
        "touches": touches,
        "sequences": sequences,
        "events": events,
        "notice_message": OUTREACH_NOTICES.get(notice, ""),
        "error_message": error_message,
        "credibility_options": [
            (value, CREDIBILITY_LABELS[value]) for value in CREDIBILITIES
        ],
        "is_editable_sequence": latest is not None and latest.status == "draft",
        "is_sendable_sequence": latest is not None and latest.status == "confirmed",
        "lookup_source_options": [
            {
                "value": value,
                "label": LOOKUP_SOURCE_LABELS[value],
                "description": LOOKUP_SOURCE_DESCRIPTIONS[value],
                "checked": True,
            }
            for value in LOOKUP_SOURCES
        ],
        "lookup_provider_configured": provider_configured,
        "lookup_provider_hint": provider_hint,
        "lookup_search_provider_configured": search_configured,
        "lookup_search_provider_hint": search_hint,
        "latest_lookup_run": latest_lookup_run,
        "lookup_run_errors": lookup_errors,
        "lookup_candidates": lookup_services.pending_candidates(target),
        "lookup_processed": lookup_services.processed_candidates(target),
    }


def _render_outreach_detail(
    request: Any,
    target: OutreachTarget,
    *,
    error_message: str = "",
    status: int = 200,
):
    context = _outreach_detail_context(
        target,
        notice=request.GET.get("notice", ""),
        error_message=error_message,
    )
    return render(request, "workbench/outreach_detail.html", context, status=status)


def _outreach_detail_redirect(target: OutreachTarget, notice: str):
    return redirect(
        f"{reverse('workbench:outreach_detail', args=[target.pk])}?notice={notice}"
    )


class OutreachListView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/outreach_list.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        selected_status = params.get("status", "").strip()
        selected_q = params.get("q", "").strip()
        context["stats"] = outreach_services.target_stats(self.request.user)
        targets = list(
            outreach_services.targets_queryset(
                self.request.user, status=selected_status, q=selected_q
            )
        )
        for target in targets:
            sequence = outreach_services.latest_sequence(target)
            target.latest_seq = sequence
            target.latest_sent_count = (
                sequence.touches.filter(status="sent").count()
                if sequence is not None
                else 0
            )
        context["targets"] = targets
        context["status_options"] = [
            (value, TARGET_STATUS_LABELS[value]) for value in TARGET_STATUSES
        ]
        context["selected_status"] = selected_status
        context["selected_q"] = selected_q
        return context


class OutreachNewView(LoginRequiredMixin, View):
    template_name = "workbench/outreach_new.html"

    def _render(
        self,
        request: Any,
        *,
        form_data: dict[str, str],
        error_message: str = "",
        status: int = 200,
    ):
        context = {
            "form_data": form_data,
            "error_message": error_message,
        }
        return render(request, self.template_name, context, status=status)

    def get(self, request: Any):
        return self._render(
            request,
            form_data={
                "name": "",
                "company": "",
                "position": "",
                "email": "",
                "linkedin_url": "",
                "github_url": "",
                "notes": "",
            },
        )

    def post(self, request: Any):
        form_data = {
            "name": request.POST.get("name", ""),
            "company": request.POST.get("company", ""),
            "position": request.POST.get("position", ""),
            "email": request.POST.get("email", ""),
            "linkedin_url": request.POST.get("linkedin_url", ""),
            "github_url": request.POST.get("github_url", ""),
            "notes": request.POST.get("notes", ""),
        }
        try:
            target = outreach_services.create_target(
                user=request.user,
                name=form_data["name"],
                company=form_data["company"],
                position=form_data["position"],
                email=form_data["email"],
                linkedin_url=form_data["linkedin_url"],
                github_url=form_data["github_url"],
                notes=form_data["notes"],
            )
        except OutreachError as exc:
            return self._render(
                request,
                form_data=form_data,
                error_message=exc.message,
                status=exc.status,
            )
        return _outreach_detail_redirect(target, "target_created")


class OutreachDetailView(_OutreachAccessMixin, DetailView):
    template_name = "workbench/outreach_detail.html"
    context_object_name = "target"

    def get_object(self, queryset=None) -> OutreachTarget:
        return self.get_target(self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            _outreach_detail_context(
                self.object, notice=self.request.GET.get("notice", "")
            )
        )
        return context


class OutreachFactAddView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.add_fact(
                target=target,
                user=request.user,
                title=request.POST.get("title", ""),
                content=request.POST.get("content", ""),
                source_url=request.POST.get("source_url", ""),
                credibility=request.POST.get("credibility", "medium"),
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "fact_add")


class OutreachFactDeleteView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, fact_id: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.delete_fact(
                target=target, fact_id=fact_id, user=request.user
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "fact_delete")


class OutreachGenerateView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.generate_sequence(target=target, user=request.user)
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "generate")


class OutreachTouchEditView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, touch_id: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.edit_touch(
                target=target,
                touch_id=touch_id,
                user=request.user,
                angle=request.POST.get("angle", ""),
                subject=request.POST.get("subject", ""),
                subject_alt=request.POST.get("subject_alt", ""),
                body=request.POST.get("body", ""),
                cta=request.POST.get("cta", ""),
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "touch_edit")


class OutreachSequenceConfirmView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, sequence_id: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.confirm_sequence(
                target=target, sequence_id=sequence_id, user=request.user
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "confirm")


class OutreachTouchSendView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, touch_id: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.mark_touch_sent(
                target=target, touch_id=touch_id, user=request.user
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "sent")


class OutreachTouchEmailSendView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int, touch_id: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.send_touch_email(
                target=target, touch_id=touch_id, user=request.user
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "email_sent")


class OutreachReplyView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.record_reply(
                target=target, user=request.user, note=request.POST.get("note", "")
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "reply")


class OutreachPhoneView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.record_phone_obtained(
                target=target,
                user=request.user,
                phone=request.POST.get("phone", ""),
                note=request.POST.get("note", ""),
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "phone_obtained")


class OutreachDeclineView(_OutreachAccessMixin, View):
    def post(self, request: Any, pk: int):
        target = self.get_target(pk, action="update")
        try:
            outreach_services.record_declined(
                target=target, user=request.user, note=request.POST.get("note", "")
            )
        except OutreachError as exc:
            return _render_outreach_detail(
                request, target, error_message=exc.message, status=exc.status
            )
        return _outreach_detail_redirect(target, "declined")
