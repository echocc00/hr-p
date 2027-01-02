# ruff: noqa: RUF002
from __future__ import annotations

from django.conf import settings
from django.db import models

from hrp.accounts.scoping import ScopedQuerySet

from .constants import REVIEW_STATUS_LABELS
from .constants import RUN_STATUS_LABELS
from .constants import STATE_LABELS


class MarketSignal(models.Model):
    """一条市场信号（人工输入）：原始材料 + 判断时点 + 来源 + 客户/团队背景。"""

    class Source(models.TextChoices):
        PASTE = "paste", "人工录入"

    team = models.ForeignKey(
        "accounts.Team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="market_signals",
        verbose_name="所属团队",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_market_signals",
        verbose_name="负责人",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="创建人",
    )
    raw_material = models.TextField("线索原文")
    judgment_at = models.CharField("判断时点", max_length=50, blank=True)
    source_items = models.JSONField("来源列表", default=list, blank=True)
    client_context = models.TextField("客户背景", blank=True)
    team_context = models.TextField("团队背景", blank=True)
    lead_post = models.ForeignKey(
        "leads.LeadPost",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="source_signals",
        verbose_name="已转线索",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    objects = ScopedQuerySet.as_manager()

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "市场信号"
        verbose_name_plural = "市场信号"

    def __str__(self) -> str:
        first_line = next(
            (
                line.strip()
                for line in (self.raw_material or "").splitlines()
                if line.strip()
            ),
            "",
        )
        return first_line[:40] or f"市场信号 {self.pk}"

    @property
    def latest_run(self) -> SignalAssessmentRun | None:
        runs = list(self.runs.all())
        return runs[0] if runs else None

    @property
    def state_code(self) -> str:
        run = self.latest_run
        if run is None:
            return "new"
        if run.status == SignalAssessmentRun.Status.NEEDS_REVISION:
            return "needs_revision"
        if run.status == SignalAssessmentRun.Status.FAILED:
            return "failed"
        if run.review_status == SignalAssessmentRun.ReviewStatus.ADOPTED:
            return "adopted"
        if run.review_status == SignalAssessmentRun.ReviewStatus.REJECTED:
            return "rejected"
        return "pending_review"

    @property
    def state_label(self) -> str:
        return STATE_LABELS.get(self.state_code, self.state_code)

    @property
    def badge_class(self) -> str:
        mapping = {
            "new": "badge--missing",
            "pending_review": "badge--ready",
            "needs_revision": "badge--ready",
            "failed": "badge--stale",
            "adopted": "badge--generated",
            "rejected": "badge--stale",
        }
        return mapping.get(self.state_code, "badge--missing")


class SignalAssessmentRun(models.Model):
    """一次版本化的信号判断运行（AI 建议，绝不自动改其他实体）。"""

    class Status(models.TextChoices):
        GENERATED = "generated_pending_review", "待审核"
        NEEDS_REVISION = "needs_revision", "需修订"
        FAILED = "failed", "判断失败"

    class ReviewStatus(models.TextChoices):
        PENDING = "pending", "待审核"
        ADOPTED = "adopted", "已采纳"
        REJECTED = "rejected", "已驳回"

    signal = models.ForeignKey(
        MarketSignal,
        on_delete=models.CASCADE,
        related_name="runs",
        verbose_name="市场信号",
    )
    version = models.PositiveSmallIntegerField("版本", default=1)
    input_snapshot = models.JSONField("输入快照", default=dict, blank=True)
    output_payload = models.JSONField("判断输出", default=dict, blank=True)
    checks = models.JSONField("校验结果", default=list, blank=True)
    error = models.CharField("失败原因", max_length=300, blank=True)
    prompt_version = models.CharField(
        "提示词版本", max_length=50, default="lead_judgment/v1"
    )
    schema_version = models.CharField(
        "协议版本", max_length=50, default="lead_output/v1"
    )
    llm_provider = models.CharField("模型提供方", max_length=50, blank=True)
    model_name = models.CharField("模型名称", max_length=100, blank=True)
    status = models.CharField(
        "运行状态", max_length=30, choices=Status.choices, default=Status.GENERATED
    )
    review_status = models.CharField(
        "审核状态",
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="审核人",
    )
    reviewed_at = models.DateTimeField("审核时间", null=True, blank=True)
    review_note = models.TextField("审核备注", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="运行人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-version", "-id"]
        verbose_name = "信号判断记录"
        verbose_name_plural = "信号判断记录"
        constraints = [
            models.UniqueConstraint(
                fields=["signal", "version"],
                name="uniq_signal_run_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.signal_id} v{self.version}"

    @property
    def status_label(self) -> str:
        return RUN_STATUS_LABELS.get(self.status, self.status)

    @property
    def review_status_label(self) -> str:
        return REVIEW_STATUS_LABELS.get(self.review_status, self.review_status)

    @property
    def is_reviewable(self) -> bool:
        return (
            self.status == self.Status.GENERATED
            and not self.checks
            and self.review_status == self.ReviewStatus.PENDING
        )

    @property
    def badge_class(self) -> str:
        if self.status == self.Status.NEEDS_REVISION:
            return "badge--ready"
        if self.status == self.Status.FAILED:
            return "badge--stale"
        mapping = {
            "pending": "badge--ready",
            "adopted": "badge--generated",
            "rejected": "badge--stale",
        }
        return mapping.get(self.review_status, "badge--missing")


class SignalAssessmentFeedback(models.Model):
    """人工反馈留痕：不自动改规则、不改运行状态、不触发模型。"""

    run = models.ForeignKey(
        SignalAssessmentRun,
        on_delete=models.CASCADE,
        related_name="feedbacks",
        verbose_name="判断记录",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="反馈人",
    )
    feedback_text = models.TextField("反馈内容")
    rules_changed = models.BooleanField("已改规则", default=False)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "信号判断反馈"
        verbose_name_plural = "信号判断反馈"

    def __str__(self) -> str:
        return f"feedback@{self.run_id}"
