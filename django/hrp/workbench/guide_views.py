# ruff: noqa: RUF002
"""工作台「使用指南」视图：面向使用者的功能/场景说明与操作步骤（不含技术栈架构）。"""

from __future__ import annotations

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class GuideHomeView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/guide_home.html"
    extra_context = {"guide_page": "home"}


class GuideSignalView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/guide_signal.html"
    extra_context = {"guide_page": "signal"}


class GuideLeadView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/guide_lead.html"
    extra_context = {"guide_page": "lead"}


class GuideCaseView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/guide_case.html"
    extra_context = {"guide_page": "case"}


class GuideOutreachView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/guide_outreach.html"
    extra_context = {"guide_page": "outreach"}


class GuideCombinedView(LoginRequiredMixin, TemplateView):
    template_name = "workbench/guide_combined.html"
    extra_context = {"guide_page": "combined"}
