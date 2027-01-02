from __future__ import annotations

from django.conf import settings
from django.db import models

from hrp.accounts.scoping import ScopedQuerySet

from .constants import LOOKUP_ADOPT_LABELS
from .constants import LOOKUP_SOURCE_LABELS


class OutreachTarget(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "待触达"
        ACTIVE = "active", "触达中"
        REPLIED = "replied", "已回复"
        PHONE_OBTAINED = "phone_obtained", "已拿电话"
        DECLINED = "declined", "已拒绝"

    team = models.ForeignKey(
        "accounts.Team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="outreach_targets",
        verbose_name="所属团队",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="outreach_targets",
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
    name = models.CharField("姓名", max_length=100)
    company = models.CharField("公司", max_length=200, blank=True)
    position = models.CharField("职位", max_length=200, blank=True)
    email = models.CharField("邮箱", max_length=254, blank=True)
    linkedin_url = models.CharField("领英链接", max_length=500, blank=True)
    github_url = models.CharField("GitHub 链接", max_length=500, blank=True)
    social_profiles = models.JSONField("其他社交主页", default=list, blank=True)
    notes = models.TextField("备注", blank=True)
    phone = models.CharField("电话", max_length=32, blank=True)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.NEW
    )
    phone_obtained_at = models.DateTimeField("拿到电话时间", null=True, blank=True)
    lead_post = models.ForeignKey(
        "leads.LeadPost",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="outreach_targets",
        verbose_name="来源线索",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    objects = ScopedQuerySet.as_manager()

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "触达目标"
        verbose_name_plural = "触达目标"

    def __str__(self) -> str:
        return f"{self.name}"

    @property
    def status_label(self) -> str:
        return self.get_status_display()

    @property
    def badge_class(self) -> str:
        mapping = {
            "new": "badge--missing",
            "active": "badge--ready",
            "replied": "badge--generated",
            "phone_obtained": "badge--generated",
            "declined": "badge--stale",
        }
        return mapping.get(self.status, "badge--missing")

    @property
    def is_stopped(self) -> bool:
        return self.status in (
            self.Status.REPLIED,
            self.Status.PHONE_OBTAINED,
            self.Status.DECLINED,
        )


class OutreachFact(models.Model):
    class Credibility(models.TextChoices):
        HIGH = "high", "高"
        MEDIUM = "medium", "中"
        LOW = "low", "低"

    target = models.ForeignKey(
        OutreachTarget,
        on_delete=models.CASCADE,
        related_name="facts",
        verbose_name="触达目标",
    )
    title = models.CharField("标题", max_length=200)
    content = models.TextField("内容")
    source_url = models.CharField("来源链接", max_length=500, blank=True)
    credibility = models.CharField(
        "可信度",
        max_length=10,
        choices=Credibility.choices,
        default=Credibility.MEDIUM,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="添加人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "触达事实素材"
        verbose_name_plural = "触达事实素材"

    def __str__(self) -> str:
        return f"{self.title}"

    @property
    def credibility_label(self) -> str:
        return self.get_credibility_display()


class OutreachSequence(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        CONFIRMED = "confirmed", "已确认"
        SUPERSEDED = "superseded", "已替代"

    target = models.ForeignKey(
        OutreachTarget,
        on_delete=models.CASCADE,
        related_name="sequences",
        verbose_name="触达目标",
    )
    version = models.PositiveSmallIntegerField("版本", default=1)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    provider = models.CharField("模型提供方", max_length=50, blank=True)
    input_snapshot = models.JSONField("输入快照", default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="创建人",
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
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-version", "-id"]
        verbose_name = "触达序列"
        verbose_name_plural = "触达序列"
        constraints = [
            models.UniqueConstraint(
                fields=["target", "version"],
                name="uniq_outreach_sequence_target_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.target_id} v{self.version}"

    @property
    def status_label(self) -> str:
        return self.get_status_display()

    @property
    def badge_class(self) -> str:
        mapping = {
            "draft": "badge--missing",
            "confirmed": "badge--generated",
            "superseded": "badge--stale",
        }
        return mapping.get(self.status, "badge--missing")


class OutreachTouch(models.Model):
    class Channel(models.TextChoices):
        EMAIL = "email", "邮件"
        LINKEDIN = "linkedin", "领英"
        GITHUB = "github", "GitHub"

    class Status(models.TextChoices):
        PENDING = "pending", "待执行"
        SENT = "sent", "已发送"
        SKIPPED = "skipped", "已停止"

    sequence = models.ForeignKey(
        OutreachSequence,
        on_delete=models.CASCADE,
        related_name="touches",
        verbose_name="触达序列",
    )
    target = models.ForeignKey(
        OutreachTarget,
        on_delete=models.CASCADE,
        related_name="touches",
        verbose_name="触达目标",
    )
    round_no = models.PositiveSmallIntegerField("轮次")
    day_offset = models.PositiveSmallIntegerField("第几天")
    channel = models.CharField("渠道", max_length=20, choices=Channel.choices)
    goal = models.CharField("本轮目标", max_length=100)
    angle = models.CharField("角度", max_length=120)
    subject = models.CharField("邮件标题", max_length=200, blank=True)
    subject_alt = models.CharField("备选标题", max_length=200, blank=True)
    body = models.TextField("正文")
    cta = models.CharField("CTA", max_length=200)
    basis = models.JSONField("个性化依据", default=list, blank=True)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    sent_at = models.DateTimeField("发送时间", null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="发送记录人",
    )
    sent_via = models.CharField("发送方式", max_length=20, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["sequence_id", "round_no", "id"]
        verbose_name = "触达轮次"
        verbose_name_plural = "触达轮次"
        constraints = [
            models.UniqueConstraint(
                fields=["sequence", "round_no"],
                name="uniq_outreach_touch_sequence_round",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.target_id} 第{self.round_no}轮"

    @property
    def channel_label(self) -> str:
        return self.get_channel_display()

    @property
    def status_label(self) -> str:
        return self.get_status_display()

    @property
    def is_generic(self) -> bool:
        return not self.basis

    @property
    def badge_class(self) -> str:
        mapping = {
            "pending": "badge--missing",
            "sent": "badge--generated",
            "skipped": "badge--stale",
        }
        return mapping.get(self.status, "badge--missing")


class OutreachEvent(models.Model):
    class Kind(models.TextChoices):
        SENT = "sent", "已发送"
        REPLY = "reply", "已回复"
        PHONE_OBTAINED = "phone_obtained", "已拿电话"
        DECLINED = "declined", "已拒绝"

    target = models.ForeignKey(
        OutreachTarget,
        on_delete=models.CASCADE,
        related_name="events",
        verbose_name="触达目标",
    )
    touch = models.ForeignKey(
        OutreachTouch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="events",
        verbose_name="触达轮次",
    )
    kind = models.CharField("类型", max_length=20, choices=Kind.choices)
    channel = models.CharField("渠道", max_length=20, blank=True)
    detail = models.TextField("备注", blank=True)
    phone = models.CharField("电话", max_length=32, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="记录人",
    )
    created_at = models.DateTimeField("时间", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "触达事件"
        verbose_name_plural = "触达事件"

    def __str__(self) -> str:
        return f"{self.target_id} {self.kind}"

    @property
    def kind_label(self) -> str:
        return self.get_kind_display()


class OutreachLookupRun(models.Model):
    target = models.ForeignKey(
        OutreachTarget,
        on_delete=models.CASCADE,
        related_name="lookup_runs",
        verbose_name="触达目标",
    )
    sources = models.JSONField("查找来源", default=list, blank=True)
    query_snapshot = models.JSONField("查询快照", default=dict, blank=True)
    errors = models.JSONField("错误记录", default=list, blank=True)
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
        ordering = ["-created_at", "-id"]
        verbose_name = "自动查找运行"
        verbose_name_plural = "自动查找运行"

    def __str__(self) -> str:
        return f"{self.target_id} lookup {self.pk}"

    @property
    def source_labels(self) -> list[str]:
        return [
            LOOKUP_SOURCE_LABELS.get(str(source), str(source))
            for source in self.sources or []
        ]


class OutreachLookupCandidate(models.Model):
    class Source(models.TextChoices):
        PUBLIC_WEB = "public_web", "公开网页"
        THIRD_PARTY = "third_party", "第三方数据"
        SOCIAL = "social", "社交检索"

    class Kind(models.TextChoices):
        EMAIL = "email", "邮箱"
        PHONE = "phone", "电话"
        LINKEDIN = "linkedin", "领英"
        GITHUB = "github", "GitHub"
        SOCIAL = "social", "社交主页"

    class Status(models.TextChoices):
        PENDING = "pending", "待确认"
        ADOPTED = "adopted", "已采纳"
        DISMISSED = "dismissed", "已忽略"

    target = models.ForeignKey(
        OutreachTarget,
        on_delete=models.CASCADE,
        related_name="lookup_candidates",
        verbose_name="触达目标",
    )
    run = models.ForeignKey(
        OutreachLookupRun,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="candidates",
        verbose_name="查找运行",
    )
    source = models.CharField("来源", max_length=20, choices=Source.choices)
    provider = models.CharField("提供方", max_length=100, blank=True)
    kind = models.CharField("类型", max_length=20, choices=Kind.choices)
    value = models.CharField("候选值", max_length=500)
    label = models.CharField("标签", max_length=200, blank=True)
    source_url = models.CharField("来源链接", max_length=500, blank=True)
    evidence = models.TextField("证据摘要", blank=True)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    adopted_at = models.DateTimeField("采纳时间", null=True, blank=True)
    adopted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="采纳人",
    )

    class Meta:
        ordering = ["status", "-created_at", "-id"]
        verbose_name = "自动查找候选"
        verbose_name_plural = "自动查找候选"
        constraints = [
            models.UniqueConstraint(
                fields=["target", "source", "kind", "value"],
                name="uniq_outreach_lookup_candidate",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind}:{self.value[:40]}"

    @property
    def source_label(self) -> str:
        return self.get_source_display()

    @property
    def kind_label(self) -> str:
        return self.get_kind_display()

    @property
    def status_label(self) -> str:
        return self.get_status_display()

    @property
    def badge_class(self) -> str:
        mapping = {
            "pending": "badge--missing",
            "adopted": "badge--generated",
            "dismissed": "badge--stale",
        }
        return mapping.get(self.status, "badge--missing")

    @property
    def is_pending(self) -> bool:
        return self.status == self.Status.PENDING

    @property
    def is_demo(self) -> bool:
        return self.provider.startswith("fake")

    @property
    def is_link(self) -> bool:
        return self.kind in (self.Kind.LINKEDIN, self.Kind.GITHUB, self.Kind.SOCIAL)

    @property
    def adopt_label(self) -> str:
        return LOOKUP_ADOPT_LABELS.get(self.kind, "采纳")
