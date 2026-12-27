from __future__ import annotations

import re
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
from hrp.rubric.models import RubricVersion

from .steps import STEP_HINTS
from .steps import STEP_KEYS
from .steps import STEP_LABELS
from .steps import steps_with_state

JUDGMENT_FIELD_RE = re.compile(r"^judgment-(.+)-(verdict|strength|evidence)$")


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/home.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["visible_case_count"] = Case.objects.for_user(user).count()
        context["rubric_version_count"] = RubricVersion.objects.count()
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


def _render_chain_error(request: Any, case: Case, exc: NodeError, *, node: str = ""):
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
        except NodeError as exc:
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
        try:
            result = social_search.search_accounts(raw_query)
        except social_search.SocialSearchError as exc:
            error_message = exc.message
        if request.headers.get("HX-Request") == "true":
            context = {
                "case": case,
                "chain_page": chain_page,
                "social_search": result,
                "social_search_error": error_message,
            }
            return render(request, "workbench/_social_search_results.html", context)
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
        return render(request, template, context)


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
