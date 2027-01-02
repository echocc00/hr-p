# ruff: noqa: RUF001
from __future__ import annotations

import re
from contextlib import nullcontext
from http import HTTPStatus
from typing import Any

from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView
from django.views.generic import ListView
from django.views.generic import TemplateView

from hrp.accounts.services import assert_can_access
from hrp.cases.models import Case
from hrp.firstcall import services as firstcall_services
from hrp.firstcall import social_search
from hrp.firstcall.constants import CREDIBILITIES
from hrp.firstcall.constants import NODE_ORDER
from hrp.firstcall.constants import POINT_KEYS
from hrp.firstcall.constants import SOURCE_TYPE_LABELS
from hrp.firstcall.constants import SOURCE_TYPES
from hrp.firstcall.models import FirstCallMaterial
from hrp.firstcall.services import NodeError
from hrp.integrations.long_tasks import LongTaskBusyError
from hrp.integrations.long_tasks import long_task_slot
from hrp.leads import services as lead_services
from hrp.leads.constants import PRIORITIES
from hrp.leads.constants import PRIORITY_LABELS
from hrp.leads.constants import SOURCE_KIND_LABELS
from hrp.leads.constants import STATUS_LABELS
from hrp.leads.features import build_search_queries
from hrp.leads.features import extract_features
from hrp.leads.models import LeadPost
from hrp.leads.services import LeadError
from hrp.outreach import services as outreach_services
from hrp.outreach.errors import OutreachError
from hrp.outreach.models import OutreachTarget
from hrp.rubric.models import RubricVersion
from hrp.signals import services as signal_services
from hrp.signals.models import MarketSignal

from .steps import STEP_HINTS
from .steps import STEP_KEYS
from .steps import STEP_LABELS
from .steps import steps_with_state

JUDGMENT_FIELD_RE = re.compile(r"^judgment-(.+)-(verdict|strength|evidence)$")

IMPORT_KINDS: tuple[str, ...] = ("paste", "url", "csv", "json", "html")

LEAD_NOTICES: dict[str, str] = {
    "match": "AI 比对已执行，请查看候选雇主并确认或排除。",
    "confirm": "已确认候选雇主。",
    "exclude": "已排除候选雇主。",
    "confirm_manual": "已手工确认雇主。",
    "priority": "优先级已更新。",
    "exclude_lead": "线索已排除。",
}


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/home.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["visible_case_count"] = Case.objects.for_user(user).count()
        context["rubric_version_count"] = RubricVersion.objects.count()
        visible_leads = LeadPost.objects.for_user(user)
        context["visible_lead_count"] = visible_leads.count()
        context["pending_lead_count"] = visible_leads.filter(
            status=LeadPost.Status.PENDING_CONFIRM
        ).count()
        visible_targets = OutreachTarget.objects.for_user(user)
        context["visible_outreach_count"] = visible_targets.count()
        context["phone_obtained_count"] = visible_targets.filter(
            status=OutreachTarget.Status.PHONE_OBTAINED
        ).count()
        context["visible_signal_count"] = MarketSignal.objects.for_user(user).count()
        context["pending_signal_count"] = signal_services.signal_stats(user)[
            "pending_review"
        ]
        return context


class LoginView(auth_views.LoginView):
    template_name = "workbench/login.html"
    redirect_authenticated_user = True


class LogoutView(auth_views.LogoutView):
    next_page = "workbench:login"


class CaseListView(LoginRequiredMixin, ListView):
    template_name = "workbench/case_list.html"
    context_object_name = "cases"

    def get_queryset(self):
        return Case.objects.for_user(self.request.user).select_related("owner", "team")


class _CaseAccessMixin(LoginRequiredMixin):
    """Resolve a case by pk (404 if missing) and enforce row-level data scope (403)."""

    request: Any

    def get_case(self, pk: int, action: str = "view") -> Case:
        case = get_object_or_404(Case.objects.select_related("owner", "team"), pk=pk)
        assert_can_access(self.request.user, case, action=action)
        return case


def _current_node(state: dict[str, Any]) -> str:
    for node in NODE_ORDER:
        if state["statuses"][node] in ("ready", "missing"):
            return node
    for node in NODE_ORDER:
        if state["statuses"][node] == "stale":
            return node
    return NODE_ORDER[-1]


def _final_summary(points: dict[str, Any] | None) -> dict[str, Any] | None:
    if not points:
        return None
    motivations = points.get("motivations") or []
    resistances = points.get("resistances") or []
    all_points = motivations + resistances
    return {
        "hit_motivations": [p for p in motivations if p.get("verdict") == "命中"],
        "hit_resistances": [p for p in resistances if p.get("verdict") == "命中"],
        "pending_count": sum(
            1 for p in all_points if p.get("verdict", "待确认") == "待确认"
        ),
        "excluded_count": sum(1 for p in all_points if p.get("verdict") == "排除"),
    }


def _chain_context(  # noqa: PLR0913
    case: Case,
    *,
    chain_page: str,
    error_message: str = "",
    error_node: str = "",
    form_data: Any = None,
    social_search_result: Any = None,
    social_search_error: str = "",
    social_search_query: str = "",
    open_node: str = "",
    expand_all: bool = False,
) -> dict[str, Any]:
    state = firstcall_services.chain_state(case)
    materials = list(FirstCallMaterial.objects.filter(case=case).order_by("id"))
    resume_text_default = ""
    candidate = getattr(case, "candidate", None)
    if candidate is not None:
        resume = candidate.resumes.order_by("-is_primary", "-id").first()
        if resume is not None:
            resume_text_default = resume.raw_text or ""
    talking_node = state["by_key"].get("talking_points")
    script_node = state["by_key"].get("script")
    final_points = talking_node.output_payload if talking_node is not None else None
    final_script = script_node.output_payload if script_node is not None else None
    return {
        "case": case,
        "chain": state,
        "chain_page": chain_page,
        "materials": materials,
        "resume_text_default": resume_text_default,
        "jd_text_default": case.jd_text or "",
        "error_message": error_message,
        "error_node": error_node,
        "form_data": form_data if form_data is not None else {},
        "final_points": final_points,
        "final_summary": _final_summary(final_points),
        "final_talking_node": talking_node,
        "final_script": final_script,
        "final_script_node": script_node,
        "source_type_choices": [
            (value, SOURCE_TYPE_LABELS.get(value, value)) for value in SOURCE_TYPES
        ],
        "credibility_choices": [(value, value) for value in CREDIBILITIES],
        "social_search": social_search_result,
        "social_search_error": social_search_error,
        "social_search_query": social_search_query,
        "current_node": _current_node(state),
        "open_node": open_node,
        "expand_all": expand_all,
    }


def _render_chain_error(
    request: Any, case: Case, exc: NodeError | LongTaskBusyError, *, node: str = ""
):
    chain_page = (
        "first_call" if request.POST.get("page") == "first_call" else "case_detail"
    )
    template = (
        "workbench/first_call.html"
        if chain_page == "first_call"
        else "workbench/case_detail.html"
    )
    context = _chain_context(
        case,
        chain_page=chain_page,
        error_message=exc.message,
        error_node=node,
        form_data=request.POST,
        open_node=node,
    )
    return render(request, template, context, status=exc.status)


def _chain_redirect(request: Any, case: Case, node: str):
    if request.POST.get("page") == "first_call":
        base = reverse("workbench:first_call", args=[case.pk])
    else:
        base = reverse("workbench:case_detail", args=[case.pk])
    return redirect(f"{base}#node-{node}")


class CaseDetailView(_CaseAccessMixin, DetailView):
    template_name = "workbench/case_detail.html"
    context_object_name = "case"

    def get_object(self, queryset=None) -> Case:
        return self.get_case(self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            _chain_context(
                self.object,
                chain_page="case_detail",
                expand_all=self.request.GET.get("expand") == "all",
            )
        )
        return context


class FirstCallView(_CaseAccessMixin, DetailView):
    template_name = "workbench/first_call.html"
    context_object_name = "case"

    def get_object(self, queryset=None) -> Case:
        return self.get_case(self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            _chain_context(
                self.object,
                chain_page="first_call",
                expand_all=self.request.GET.get("expand") == "all",
            )
        )
        return context


class InterviewView(_CaseAccessMixin, DetailView):
    template_name = "workbench/interview.html"
    context_object_name = "case"

    def get_object(self, queryset=None) -> Case:
        return self.get_case(self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        case = self.object
        requested = self.request.GET.get("step", "")
        active_step = requested if requested in STEP_KEYS else case.stage
        if active_step not in STEP_KEYS:
            active_step = STEP_KEYS[0]
        context["steps"] = steps_with_state(case.stage)
        context["active_step"] = active_step
        context["active_step_label"] = STEP_LABELS[active_step]
        context["step_hint"] = STEP_HINTS[active_step]
        return context


class StepView(_CaseAccessMixin, View):
    """HTMX partial endpoint: returns only the step panel fragment."""

    def get(self, request, pk: int, step: str):
        if step not in STEP_KEYS:
            msg = "未知步骤"
            raise Http404(msg)
        case = self.get_case(pk)
        context = {
            "case": case,
            "steps": steps_with_state(case.stage),
            "active_step": step,
            "active_step_label": STEP_LABELS[step],
            "step_hint": STEP_HINTS[step],
        }
        return render(request, "workbench/_step_panel.html", context)


class FirstCallNodeGenerateView(_CaseAccessMixin, View):
    def post(self, request, pk: int, node: str):
        if node not in NODE_ORDER:
            msg = "未知节点"
            raise Http404(msg)
        case = self.get_case(pk, action="update")
        resume_text = (
            request.POST.get("resume_text") if node == "resume_analysis" else None
        )
        jd_text = request.POST.get("jd_text") if node == "resume_analysis" else None
        try:
            firstcall_services.generate_node(
                case=case,
                node=node,
                user=request.user,
                resume_text=resume_text,
                jd_text=jd_text,
            )
        except (NodeError, LongTaskBusyError) as exc:
            return _render_chain_error(request, case, exc, node=node)
        return _chain_redirect(request, case, node)


class FirstCallMaterialAddView(_CaseAccessMixin, View):
    def post(self, request, pk: int):
        case = self.get_case(pk, action="update")
        try:
            firstcall_services.add_material(
                case=case,
                user=request.user,
                source_type=request.POST.get("source_type", ""),
                title=request.POST.get("title", ""),
                content=request.POST.get("content", ""),
                url=request.POST.get("url", ""),
                credibility=request.POST.get("credibility", ""),
            )
        except NodeError as exc:
            return _render_chain_error(request, case, exc, node="web_research")
        return _chain_redirect(request, case, "web_research")


class FirstCallMaterialDeleteView(_CaseAccessMixin, View):
    def post(self, request, pk: int, material_id: int):
        case = self.get_case(pk, action="update")
        try:
            firstcall_services.delete_material(case=case, material_id=material_id)
        except NodeError as exc:
            return _render_chain_error(request, case, exc, node="web_research")
        return _chain_redirect(request, case, "web_research")


class FirstCallSocialSearchView(_CaseAccessMixin, View):
    """人工触发 Maigret 公开主页线索检索 (只读、不写材料与事实)。"""

    def post(self, request, pk: int):
        case = self.get_case(pk, action="update")
        chain_page = (
            "first_call" if request.POST.get("page") == "first_call" else "case_detail"
        )
        raw_query = request.POST.get("query", "")
        result: Any = None
        error_message = ""
        status_code = 200
        try:
            with long_task_slot(user=request.user):
                result = social_search.search_accounts(raw_query)
        except (social_search.SocialSearchError, LongTaskBusyError) as exc:
            error_message = exc.message
            status_code = getattr(exc, "status", 400)
        if request.headers.get("HX-Request") == "true":
            context = {
                "case": case,
                "chain_page": chain_page,
                "social_search": result,
                "social_search_error": error_message,
            }
            response = render(
                request,
                "workbench/_social_search_results.html",
                context,
                status=status_code,
            )
            if status_code >= HTTPStatus.BAD_REQUEST:
                response["X-HTMX-Error-Fragment"] = "1"
            return response
        template = (
            "workbench/first_call.html"
            if chain_page == "first_call"
            else "workbench/case_detail.html"
        )
        context = _chain_context(
            case,
            chain_page=chain_page,
            social_search_result=result,
            social_search_error=error_message,
            social_search_query=raw_query.strip(),
            open_node="web_research",
        )
        return render(request, template, context, status=status_code)


def _parse_judgments(post: Any) -> dict[str, dict[str, str]]:
    updates: dict[str, dict[str, str]] = {}
    for field_name in post:
        match = JUDGMENT_FIELD_RE.match(field_name)
        if match is None:
            continue
        key, field = match.groups()
        if key not in POINT_KEYS:
            msg = "存在未知要点 key"
            raise NodeError(msg)
        change = updates.setdefault(
            key, {"verdict": "", "strength": "", "evidence": ""}
        )
        change[field] = post.get(field_name, "")
    if not updates:
        msg = "没有需要保存的判定"
        raise NodeError(msg)
    return updates


class FirstCallTalkingPointJudgmentsView(_CaseAccessMixin, View):
    def post(self, request, pk: int):
        case = self.get_case(pk, action="update")
        try:
            updates = _parse_judgments(request.POST)
            firstcall_services.update_talking_points(case=case, updates=updates)
        except NodeError as exc:
            return _render_chain_error(request, case, exc, node="talking_points")
        return _chain_redirect(request, case, "talking_points")


class RubricListView(LoginRequiredMixin, ListView):
    template_name = "workbench/rubric_list.html"
    context_object_name = "rubric_versions"

    def get_queryset(self):
        return RubricVersion.objects.prefetch_related("criteria")


# ── 职位线索挖掘 (leads) ────────────────────────────────────────────────────


class _LeadAccessMixin(LoginRequiredMixin):
    """Resolve a lead by pk (404 if missing) and enforce row-level data scope (403)."""

    request: Any

    def get_lead(self, pk: int, action: str = "view") -> LeadPost:
        lead = get_object_or_404(
            LeadPost.objects.select_related(
                "owner", "team", "converted_case", "confirmed_candidate", "confirmed_by"
            ),
            pk=pk,
        )
        assert_can_access(self.request.user, lead, action=action)
        return lead


def _lead_detail_context(
    lead: LeadPost,
    *,
    notice: str = "",
    error_message: str = "",
) -> dict[str, Any]:
    latest = lead_services.latest_run(lead)
    candidates = list(latest.candidates.all()) if latest is not None else []
    runs = list(lead.match_runs.order_by("-version", "-id")[:5])
    features = extract_features(
        title=lead.title,
        description=lead.description,
        city=lead.city,
        education=lead.education,
        experience=lead.experience,
    )
    queries = build_search_queries(features, city=lead.city, title=lead.title)
    notice_message = LEAD_NOTICES.get(notice, "")
    if notice == "match" and latest is not None and latest.candidate_count == 0:
        notice_message = (
            "AI 比对完成，但本次未找到有证据的候选雇主，可手工确认或稍后重试。"
        )
    return {
        "lead": lead,
        "latest_run": latest,
        "candidates": candidates,
        "runs": runs,
        "features": features,
        "queries": queries,
        "notice_message": notice_message,
        "error_message": error_message,
        "priority_options": [(value, PRIORITY_LABELS[value]) for value in PRIORITIES],
        "source_signals": list(lead.source_signals.order_by("id")),
        "outreach_targets": list(lead.outreach_targets.order_by("-id")),
        "judgment_context": lead.judgment_context,
    }


def _render_lead_detail(
    request: Any,
    lead: LeadPost,
    *,
    error_message: str = "",
    status: int = 200,
):
    context = _lead_detail_context(
        lead,
        notice=request.GET.get("notice", ""),
        error_message=error_message,
    )
    return render(request, "workbench/lead_detail.html", context, status=status)


def _lead_detail_redirect(lead: LeadPost, notice: str):
    return redirect(
        f"{reverse('workbench:lead_detail', args=[lead.pk])}?notice={notice}"
    )


class LeadListView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/lead_list.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        selected_status = params.get("status", "").strip()
        selected_priority = params.get("priority", "").strip()
        selected_q = params.get("q", "").strip()
        context["stats"] = lead_services.lead_stats(self.request.user)
        context["leads"] = lead_services.leads_queryset(
            self.request.user,
            status=selected_status,
            priority=selected_priority,
            q=selected_q,
        )
        context["status_options"] = [
            (value, STATUS_LABELS[value]) for value in STATUS_LABELS
        ]
        context["priority_options"] = [
            (value, PRIORITY_LABELS[value]) for value in PRIORITIES
        ]
        context["selected_status"] = selected_status
        context["selected_priority"] = selected_priority
        context["selected_q"] = selected_q
        imported_raw = params.get("imported", "")
        duplicates_raw = params.get("duplicates", "")
        notice_message = ""
        if imported_raw.isdigit():
            imported = int(imported_raw)
            duplicates = int(duplicates_raw) if duplicates_raw.isdigit() else 0
            notice_message = f"已导入 {imported} 条线索，跳过重复 {duplicates} 条。"
        context["notice_message"] = notice_message
        return context


class LeadImportView(LoginRequiredMixin, View):
    template_name = "workbench/lead_import.html"

    def _render(
        self,
        request: Any,
        *,
        form_data: dict[str, str],
        error_message: str = "",
        status: int = 200,
    ):
        context = {
            "source_kind_options": [
                (value, SOURCE_KIND_LABELS[value]) for value in IMPORT_KINDS
            ],
            "form_data": form_data,
            "error_message": error_message,
        }
        return render(request, self.template_name, context, status=status)

    def get(self, request: Any):
        return self._render(
            request,
            form_data={"source_kind": IMPORT_KINDS[0], "raw_text": ""},
        )

    def post(self, request: Any):
        source_kind = request.POST.get("source_kind", "").strip()
        raw_text = request.POST.get("raw_text", "")
        slot = (
            long_task_slot(user=request.user) if source_kind == "url" else nullcontext()
        )
        try:
            with slot:
                result = lead_services.import_posts(
                    raw_text=raw_text, source_kind=source_kind, user=request.user
                )
        except (LeadError, LongTaskBusyError) as exc:
            return self._render(
                request,
                form_data={"source_kind": source_kind, "raw_text": raw_text},
                error_message=exc.message,
                status=exc.status,
            )
        url = reverse("workbench:lead_list")
        return redirect(
            f"{url}?imported={result.imported}&duplicates={result.duplicates}"
        )


class LeadDetailView(_LeadAccessMixin, DetailView):
    template_name = "workbench/lead_detail.html"
    context_object_name = "lead"

    def get_object(self, queryset=None) -> LeadPost:
        return self.get_lead(self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            _lead_detail_context(self.object, notice=self.request.GET.get("notice", ""))
        )
        return context


class LeadMatchView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int):
        lead = self.get_lead(pk, action="update")
        try:
            lead_services.match_lead(lead=lead, user=request.user)
        except (LeadError, LongTaskBusyError) as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return _lead_detail_redirect(lead, "match")


class LeadCandidateConfirmView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int, candidate_id: int):
        lead = self.get_lead(pk, action="update")
        try:
            lead_services.confirm_candidate(
                lead=lead, candidate_id=candidate_id, user=request.user
            )
        except LeadError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return _lead_detail_redirect(lead, "confirm")


class LeadCandidateExcludeView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int, candidate_id: int):
        lead = self.get_lead(pk, action="update")
        try:
            lead_services.exclude_candidate(
                lead=lead, candidate_id=candidate_id, user=request.user
            )
        except LeadError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return _lead_detail_redirect(lead, "exclude")


class LeadConfirmManualView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int):
        lead = self.get_lead(pk, action="update")
        try:
            lead_services.confirm_manual_company(
                lead=lead, company=request.POST.get("company", ""), user=request.user
            )
        except LeadError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return _lead_detail_redirect(lead, "confirm_manual")


class LeadPriorityView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int):
        lead = self.get_lead(pk, action="update")
        try:
            lead_services.set_priority(
                lead=lead, priority=request.POST.get("priority", ""), user=request.user
            )
        except LeadError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return _lead_detail_redirect(lead, "priority")


class LeadExcludeView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int):
        lead = self.get_lead(pk, action="update")
        try:
            lead_services.exclude_lead(lead=lead, user=request.user)
        except LeadError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return _lead_detail_redirect(lead, "exclude_lead")


class LeadConvertView(_LeadAccessMixin, View):
    def post(self, request: Any, pk: int):
        lead = self.get_lead(pk, action="update")
        try:
            case = lead_services.convert_to_case(lead=lead, user=request.user)
        except LeadError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        return redirect("workbench:case_detail", case.pk)


class LeadOutreachCreateView(_LeadAccessMixin, View):
    """Create an outreach target from a lead and import source-signal items as facts."""

    def post(self, request: Any, pk: int):
        lead = self.get_lead(pk, action="update")
        try:
            target = outreach_services.create_target_from_lead(
                lead=lead,
                user=request.user,
                name=request.POST.get("name", ""),
                position=request.POST.get("position", ""),
                email=request.POST.get("email", ""),
                linkedin_url=request.POST.get("linkedin_url", ""),
                github_url=request.POST.get("github_url", ""),
                notes=request.POST.get("notes", ""),
            )
        except OutreachError as exc:
            return _render_lead_detail(
                request, lead, error_message=exc.message, status=exc.status
            )
        url = reverse("workbench:outreach_detail", args=[target.pk])
        return redirect(f"{url}?notice=from_lead")
