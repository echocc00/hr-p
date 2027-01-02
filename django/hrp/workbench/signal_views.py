# ruff: noqa: RUF001, RUF002
"""工作台「市场信号」视图：列表 / 新建 / 详情 / 判断 / 审核 / 反馈 / 转线索。"""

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
from hrp.integrations.long_tasks import LongTaskBusyError
from hrp.integrations.long_tasks import long_task_slot
from hrp.leads.constants import PRIORITIES
from hrp.leads.constants import PRIORITY_LABELS
from hrp.signals import services as signal_services
from hrp.signals.constants import ACTION_LABELS
from hrp.signals.constants import INTERVENTION_LABELS
from hrp.signals.constants import INTERVENTION_STATUS_LABELS
from hrp.signals.constants import NEXT_STEP_KIND_LABELS
from hrp.signals.constants import PURPOSE_LABELS
from hrp.signals.constants import REASON_KIND_LABELS
from hrp.signals.constants import ROUTE_LABELS
from hrp.signals.constants import SCOPE_LABELS
from hrp.signals.constants import STATE_LABELS
from hrp.signals.constants import TARGET_CUSTOMER_LABELS
from hrp.signals.errors import SignalError
from hrp.signals.models import MarketSignal
from hrp.signals.models import SignalAssessmentRun

SIGNAL_NOTICES: dict[str, str] = {
    "created": "信号已创建，请点击「开始判断」让 AI 给出待审核建议。",
    "run_generated": "判断已完成（待审核）：AI 只给出建议，请审阅后采纳或驳回。",
    "run_revision": (
        "模型输出未通过服务端校验（需修订），不能采纳；请查看校验错误或重新判断。"
    ),
    "run_failed": "判断失败：未产生可用结论，请稍后重试。",
    "adopted": "已采纳该判断结果，可继续转为线索。",
    "rejected": "已驳回该判断结果。",
    "feedback": "反馈已留痕（不自动改规则、不触发模型）。",
}

INTERVENTION_ORDER = ("demand", "headhunter", "supplier", "mandate")


class _SignalAccessMixin(LoginRequiredMixin):
    """Resolve a signal by pk (404 if missing) and enforce row-level scope (403)."""

    request: Any

    def get_signal(self, pk: int, action: str = "view") -> MarketSignal:
        signal = get_object_or_404(
            MarketSignal.objects.select_related("owner", "team", "lead_post"), pk=pk
        )
        assert_can_access(self.request.user, signal, action=action)
        return signal


def _reason_rows(rows: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "")
        result.append(
            {
                "text": str(row.get("text") or ""),
                "refs": row.get("refs") if isinstance(row.get("refs"), list) else [],
                "kind_label": REASON_KIND_LABELS.get(kind, kind),
            }
        )
    return result


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _run_view(run: SignalAssessmentRun | None) -> dict[str, Any] | None:
    """把运行输出转成模板友好结构（标签中文化）；失败/空输出返回 None。"""
    if run is None:
        return None
    payload = _as_dict(run.output_payload)
    decision = _as_dict(payload.get("decision_path"))
    assessment = _as_dict(payload.get("assessment"))
    if not decision or not assessment:
        return None
    company = _as_dict(decision.get("company"))
    target = _as_dict(decision.get("target_customer"))
    investment = _as_dict(decision.get("investment"))
    reasons = _as_dict(payload.get("reasons"))
    raw_intervention = _as_dict(payload.get("intervention"))
    interventions: list[dict[str, Any]] = []
    for key in INTERVENTION_ORDER:
        state = _as_dict(raw_intervention.get(key))
        status = str(state.get("status") or "")
        refs = state.get("refs")
        interventions.append(
            {
                "key": key,
                "label": INTERVENTION_LABELS[key],
                "status_label": INTERVENTION_STATUS_LABELS.get(status, status),
                "basis": str(state.get("basis") or ""),
                "refs": refs if isinstance(refs, list) else [],
            }
        )
    step = payload.get("next_step")
    step_view: dict[str, Any] | None = None
    if isinstance(step, dict):
        kind = str(step.get("kind") or "")
        step_refs = step.get("refs")
        step_view = {
            "kind_label": NEXT_STEP_KIND_LABELS.get(kind, kind),
            "target": str(step.get("target") or ""),
            "entry": str(step.get("entry") or ""),
            "question": str(step.get("question") or ""),
            "refs": step_refs if isinstance(step_refs, list) else [],
        }
    conditions = _as_dict(payload.get("change_conditions"))

    def _text_list(value: Any) -> list[str]:
        return [str(item) for item in value] if isinstance(value, list) else []

    company_refs = company.get("refs")
    target_refs = target.get("refs")
    route_refs = investment.get("refs")
    company_name = company.get("name")
    return {
        "company_name": company_name or "（匿名／未识别）",
        "company_prefill": company_name or "",
        "company_refs": company_refs if isinstance(company_refs, list) else [],
        "target_customer_label": TARGET_CUSTOMER_LABELS.get(
            str(target.get("status") or ""), str(target.get("status") or "")
        ),
        "target_customer_basis": str(target.get("basis") or ""),
        "target_customer_refs": target_refs if isinstance(target_refs, list) else [],
        "route_label": ROUTE_LABELS.get(
            str(investment.get("route") or ""), str(investment.get("route") or "")
        ),
        "route_basis": str(investment.get("basis") or ""),
        "route_refs": route_refs if isinstance(route_refs, list) else [],
        "purposes": [
            PURPOSE_LABELS.get(str(item), str(item))
            for item in (assessment.get("purposes") or [])
            if isinstance(item, str)
        ],
        "scope_label": SCOPE_LABELS.get(
            str(assessment.get("scope") or ""), str(assessment.get("scope") or "")
        ),
        "actions": [
            ACTION_LABELS.get(str(item), str(item))
            for item in (assessment.get("actions") or [])
            if isinstance(item, str)
        ],
        "summary": str(assessment.get("summary") or ""),
        "support": _reason_rows(reasons.get("support")),
        "opposition": _reason_rows(reasons.get("opposition")),
        "interventions": interventions,
        "next_step": step_view,
        "stop": _text_list(conditions.get("stop")),
        "restart": _text_list(conditions.get("restart")),
        "limitations": _text_list(payload.get("limitations")),
    }


def _signal_detail_context(
    signal: MarketSignal,
    *,
    notice: str = "",
    error_message: str = "",
) -> dict[str, Any]:
    runs = list(
        signal.runs.select_related("reviewed_by", "created_by").order_by(
            "-version", "-id"
        )[:10]
    )
    latest = runs[0] if runs else None
    feedbacks = (
        list(
            latest.feedbacks.select_related("reviewer").order_by("-created_at", "-id")[
                :10
            ]
        )
        if latest is not None
        else []
    )
    return {
        "signal": signal,
        "runs": runs,
        "latest_run": latest,
        "run_view": _run_view(latest),
        "feedbacks": feedbacks,
        "source_items": signal.source_items,
        "notice_message": SIGNAL_NOTICES.get(notice, ""),
        "error_message": error_message,
        "priority_options": [(value, PRIORITY_LABELS[value]) for value in PRIORITIES],
        "can_review": latest is not None and latest.is_reviewable,
        "can_convert": (
            latest is not None
            and latest.review_status == SignalAssessmentRun.ReviewStatus.ADOPTED
            and signal.lead_post_id is None
        ),
    }


def _render_signal_detail(
    request: Any,
    signal: MarketSignal,
    *,
    error_message: str = "",
    status: int = 200,
):
    context = _signal_detail_context(
        signal,
        notice=request.GET.get("notice", ""),
        error_message=error_message,
    )
    return render(request, "workbench/signal_detail.html", context, status=status)


def _signal_detail_redirect(signal: MarketSignal, notice: str):
    return redirect(
        f"{reverse('workbench:signal_detail', args=[signal.pk])}?notice={notice}"
    )


class SignalListView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/signal_list.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        selected_status = params.get("status", "").strip()
        selected_q = params.get("q", "").strip()
        context["stats"] = signal_services.signal_stats(self.request.user)
        context["signals"] = signal_services.signals_queryset(
            self.request.user, status=selected_status, q=selected_q
        )
        context["status_options"] = [
            (value, label) for value, label in STATE_LABELS.items()
        ]
        context["selected_status"] = selected_status
        context["selected_q"] = selected_q
        return context


class SignalNewView(LoginRequiredMixin, View):
    template_name = "workbench/signal_new.html"

    def _render(
        self,
        request: Any,
        *,
        form_data: dict[str, str],
        error_message: str = "",
        status: int = 200,
    ):
        context = {"form_data": form_data, "error_message": error_message}
        return render(request, self.template_name, context, status=status)

    def get(self, request: Any):
        return self._render(
            request,
            form_data={
                "material": "",
                "judgment_at": "",
                "client_context": "",
                "team_context": "",
            },
        )

    def post(self, request: Any):
        form_data = {
            key: request.POST.get(key, "")
            for key in ("material", "judgment_at", "client_context", "team_context")
        }
        try:
            signal = signal_services.create_signal(user=request.user, **form_data)
        except SignalError as exc:
            return self._render(
                request,
                form_data=form_data,
                error_message=exc.message,
                status=exc.status,
            )
        url = reverse("workbench:signal_detail", args=[signal.pk])
        return redirect(f"{url}?notice=created")


class SignalDetailView(_SignalAccessMixin, DetailView):
    template_name = "workbench/signal_detail.html"
    context_object_name = "signal"

    def get_object(self, queryset=None) -> MarketSignal:
        return self.get_signal(self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            _signal_detail_context(
                self.object, notice=self.request.GET.get("notice", "")
            )
        )
        return context


class SignalRunView(_SignalAccessMixin, View):
    def post(self, request: Any, pk: int):
        signal = self.get_signal(pk, action="update")
        try:
            with long_task_slot(user=request.user):
                run = signal_services.run_assessment(signal=signal, user=request.user)
        except (SignalError, LongTaskBusyError) as exc:
            return _render_signal_detail(
                request, signal, error_message=exc.message, status=exc.status
            )
        notice_map: dict[str, str] = {
            SignalAssessmentRun.Status.GENERATED: "run_generated",
            SignalAssessmentRun.Status.NEEDS_REVISION: "run_revision",
        }
        notice = notice_map.get(run.status, "run_failed")
        return _signal_detail_redirect(signal, notice)


class SignalReviewView(_SignalAccessMixin, View):
    def post(self, request: Any, pk: int, run_id: int):
        signal = self.get_signal(pk, action="update")
        run = get_object_or_404(signal.runs, pk=run_id)
        try:
            signal_services.review_run(
                run=run,
                user=request.user,
                decision=request.POST.get("decision", ""),
                note=request.POST.get("note", ""),
            )
        except SignalError as exc:
            return _render_signal_detail(
                request, signal, error_message=exc.message, status=exc.status
            )
        notice = "adopted" if run.review_status == "adopted" else "rejected"
        return _signal_detail_redirect(signal, notice)


class SignalFeedbackView(_SignalAccessMixin, View):
    def post(self, request: Any, pk: int, run_id: int):
        signal = self.get_signal(pk, action="update")
        run = get_object_or_404(signal.runs, pk=run_id)
        try:
            signal_services.add_feedback(
                run=run, user=request.user, text=request.POST.get("feedback", "")
            )
        except SignalError as exc:
            return _render_signal_detail(
                request, signal, error_message=exc.message, status=exc.status
            )
        return _signal_detail_redirect(signal, "feedback")


class SignalConvertLeadView(_SignalAccessMixin, View):
    def post(self, request: Any, pk: int, run_id: int):
        signal = self.get_signal(pk, action="update")
        run = get_object_or_404(signal.runs, pk=run_id)
        try:
            lead = signal_services.convert_to_lead(
                run=run,
                user=request.user,
                title=request.POST.get("title", ""),
                description=request.POST.get("description", ""),
                priority=request.POST.get("priority", "medium"),
                confirmed_company=request.POST.get("confirmed_company", ""),
            )
        except SignalError as exc:
            return _render_signal_detail(
                request, signal, error_message=exc.message, status=exc.status
            )
        return redirect("workbench:lead_detail", lead.pk)
