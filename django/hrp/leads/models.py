from __future__ import annotations

from django.conf import settings
from django.db import models

from hrp.accounts.scoping import ScopedQuerySet


class LeadPost(models.Model):
    class SourceKind(models.TextChoices):
        PASTE = "paste", "粘贴文本"
        URL = "url", "链接导入"
        CSV = "csv", "CSV"
        JSON = "json", "JSON"
        HTML = "html", "HTML 快照"
        LIEPIN_CRAWLER = "liepin_crawler", "猎聘抓取"

    class Status(models.TextChoices):
        NEW = "new", "待比对"
        PENDING_CONFIRM = "pending_confirm", "待确认雇主"
        CONFIRMED = "confirmed", "已确认雇主"
        CONVERTED = "converted", "已转案件"
        EXCLUDED = "excluded", "已排除"

    class Priority(models.TextChoices):
        HIGH = "high", "高"
        MEDIUM = "medium", "中"
        LOW = "low", "低"

    team = models.ForeignKey(
        "accounts.Team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lead_posts",
        verbose_name="所属团队",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_lead_posts",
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
    source_kind = models.CharField(
        "来源格式",
        max_length=20,
        choices=SourceKind.choices,
        default=SourceKind.PASTE,
    )
    source_url = models.URLField("来源链接", max_length=500, blank=True)
    external_id = models.CharField("外部 ID", max_length=100, blank=True)
    title = models.CharField("职位标题", max_length=200)
    publisher = models.CharField("发布猎头/发布方", max_length=100, blank=True)
    city = models.CharField("城市", max_length=50, blank=True)
    salary = models.CharField("薪资", max_length=100, blank=True)
    experience = models.CharField("经验要求", max_length=50, blank=True)
    education = models.CharField("学历要求", max_length=50, blank=True)
    description = models.TextField("JD 正文")
    published_at = models.CharField("发布时间", max_length=50, blank=True)
    raw_text = models.TextField("原始文本", blank=True)
    raw_payload = models.JSONField("原始载荷", default=dict, blank=True)
    judgment_context = models.TextField("前置信号判断摘要", blank=True)
    dedup_key = models.CharField("去重键", max_length=64)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.NEW
    )
    priority = models.CharField(
        "优先级",
        max_length=10,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    confirmed_company = models.CharField("已确认雇主", max_length=200, blank=True)
    confirmed_candidate = models.ForeignKey(
        "EmployerCandidate",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="确认的候选雇主",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="确认人",
    )
    confirmed_at = models.DateTimeField("确认时间", null=True, blank=True)
    converted_case = models.ForeignKey(
        "cases.Case",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lead_posts",
        verbose_name="关联案件",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    objects = ScopedQuerySet.as_manager()

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "职位线索"
        verbose_name_plural = "职位线索"
        constraints = [
            models.UniqueConstraint(
                fields=["team", "dedup_key"],
                name="uniq_lead_team_dedup_key",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title}"

    @property
    def status_label(self) -> str:
        return self.get_status_display()

    @property
    def priority_label(self) -> str:
        return self.get_priority_display()

    @property
    def source_kind_label(self) -> str:
        return self.get_source_kind_display()

    @property
    def badge_class(self) -> str:
        mapping = {
            "new": "badge--missing",
            "pending_confirm": "badge--ready",
            "confirmed": "badge--generated",
            "converted": "badge--generated",
            "excluded": "badge--stale",
        }
        return mapping.get(self.status, "badge--missing")


class LeadMatchRun(models.Model):
    lead = models.ForeignKey(
        LeadPost,
        on_delete=models.CASCADE,
        related_name="match_runs",
        verbose_name="职位线索",
    )
    version = models.PositiveSmallIntegerField("版本", default=1)
    provider = models.CharField("搜索提供方", max_length=50, blank=True)
    llm_provider = models.CharField("模型提供方", max_length=50, blank=True)
    queries = models.JSONField("搜索查询", default=list, blank=True)
    input_snapshot = models.JSONField("输入快照", default=dict, blank=True)
    result_count = models.PositiveIntegerField("搜索结果数", default=0)
    candidate_count = models.PositiveIntegerField("候选雇主数", default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-version", "-id"]
        verbose_name = "线索比对记录"
        verbose_name_plural = "线索比对记录"
        constraints = [
            models.UniqueConstraint(
                fields=["lead", "version"],
                name="uniq_lead_match_run_lead_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.lead_id} v{self.version}"


class EmployerCandidate(models.Model):
    class Confidence(models.TextChoices):
        HIGH = "high", "高"
        MEDIUM = "medium", "中"
        LOW = "low", "低"

    class Status(models.TextChoices):
        PENDING = "pending", "待确认"
        CONFIRMED = "confirmed", "已确认"
        EXCLUDED = "excluded", "已排除"

    run = models.ForeignKey(
        LeadMatchRun,
        on_delete=models.CASCADE,
        related_name="candidates",
        verbose_name="比对记录",
    )
    lead = models.ForeignKey(
        LeadPost,
        on_delete=models.CASCADE,
        related_name="candidates",
        verbose_name="职位线索",
    )
    company = models.CharField("候选雇主", max_length=200)
    confidence = models.CharField(
        "置信度",
        max_length=10,
        choices=Confidence.choices,
        default=Confidence.LOW,
    )
    score = models.PositiveSmallIntegerField("匹配分", default=0)
    rank = models.PositiveSmallIntegerField("排序", default=1)
    matched_points = models.JSONField("命中点", default=list, blank=True)
    mismatched_points = models.JSONField("存疑点", default=list, blank=True)
    evidence = models.JSONField("证据", default=list, blank=True)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["rank", "id"]
        verbose_name = "候选雇主"
        verbose_name_plural = "候选雇主"
        constraints = [
            models.UniqueConstraint(
                fields=["run", "company"],
                name="uniq_lead_candidate_run_company",
            ),
        ]

    def __str__(self) -> str:
        return self.company

    @property
    def confidence_label(self) -> str:
        return self.get_confidence_display()

    @property
    def status_label(self) -> str:
        return self.get_status_display()

    @property
    def badge_class(self) -> str:
        mapping = {
            "pending": "badge--ready",
            "confirmed": "badge--generated",
            "excluded": "badge--stale",
        }
        return mapping.get(self.status, "badge--ready")


class LeadCrawlBatch(models.Model):
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="执行人",
    )
    fetched = models.PositiveIntegerField("抓取条数", default=0)
    imported = models.PositiveIntegerField("入库条数", default=0)
    duplicates = models.PositiveIntegerField("重复条数", default=0)
    skipped = models.PositiveIntegerField("跳过条数", default=0)
    limit_reached = models.BooleanField("触及当日上限", default=False)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "猎聘抓取批次"
        verbose_name_plural = "猎聘抓取批次"

    def __str__(self) -> str:
        return f"CrawlBatch #{self.pk} imported={self.imported}"
