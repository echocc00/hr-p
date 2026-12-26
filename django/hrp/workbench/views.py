from __future__ import annotations

from typing import Any

from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import render
from django.views import View
from django.views.generic import DetailView
from django.views.generic import ListView
from django.views.generic import TemplateView

from hrp.accounts.services import assert_can_access
from hrp.cases.models import Case
from hrp.rubric.models import RubricVersion

from .steps import STEP_HINTS
from .steps import STEP_KEYS
from .steps import STEP_LABELS
from .steps import steps_with_state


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

    def get_case(self, pk: int) -> Case:
        case = get_object_or_404(Case.objects.select_related("owner", "team"), pk=pk)
        assert_can_access(self.request.user, case, action="view")
        return case


class CaseDetailView(_CaseAccessMixin, DetailView):
    template_name = "workbench/case_detail.html"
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


class FirstCallView(_CaseAccessMixin, DetailView):
    template_name = "workbench/first_call.html"
    context_object_name = "case"

    def get_object(self, queryset=None) -> Case:
        return self.get_case(self.kwargs["pk"])


class RubricListView(LoginRequiredMixin, ListView):
    template_name = "workbench/rubric_list.html"
    context_object_name = "rubric_versions"

    def get_queryset(self):
        return RubricVersion.objects.prefetch_related("criteria")
