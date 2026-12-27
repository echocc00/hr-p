from __future__ import annotations

from django.conf import settings
from django.db import models


class FirstCallMaterial(models.Model):
    class SourceType(models.TextChoices):
        WEB_PERSON = "web_person", "网搜·个人"
        WEB_COMPANY = "web_company", "网搜·公司"
        MARKET = "market", "市场反馈"
        INTERNAL = "internal", "内线/转介绍"
        SOCIAL_PLATFORM = "social_platform", "社交平台"
        OTHER = "other", "其他"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="first_call_materials",
        verbose_name="案件",
    )
    source_type = models.CharField(
        "来源类型", max_length=20, choices=SourceType.choices
    )
    title = models.CharField("标题", max_length=200)
    content = models.TextField("内容", blank=True)
    url = models.URLField("链接", max_length=500, blank=True)
    credibility = models.CharField(
        "可信度",
        max_length=4,
        choices=[("高", "高"), ("中", "中"), ("低", "低")],
        default="中",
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

    class Meta:
        ordering = ["-id"]
        verbose_name = "首轮沟通材料"
        verbose_name_plural = "首轮沟通材料"

    def __str__(self) -> str:
        return self.title


class FirstCallBrief(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        CONFIRMED = "confirmed", "已确认"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="first_call_briefs",
        verbose_name="案件",
    )
    version = models.PositiveSmallIntegerField("版本", default=1)
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    payload = models.JSONField("载荷", default=dict, blank=True)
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
        ordering = ["-id"]
        verbose_name = "首轮沟通提纲"
        verbose_name_plural = "首轮沟通提纲"
        constraints = [
            models.UniqueConstraint(
                fields=["case", "version"],
                name="uniq_first_call_brief_case_version",
            ),
        ]

    def __str__(self) -> str:
        return f"首轮提纲 v{self.version}"


class FirstCallPoint(models.Model):
    class Kind(models.TextChoices):
        MOTIVATION = "motivation", "动机"
        RESISTANCE = "resistance", "顾虑"

    class Decision(models.TextChoices):
        PENDING = "pending", "待验证"
        HIT = "hit", "命中"
        RULED_OUT = "ruled_out", "排除"
        UNCERTAIN = "uncertain", "不确定"

    brief = models.ForeignKey(
        FirstCallBrief,
        on_delete=models.CASCADE,
        related_name="points",
        verbose_name="首轮沟通提纲",
    )
    kind = models.CharField("类型", max_length=20, choices=Kind.choices)
    key = models.CharField("要点键", max_length=64)
    name = models.CharField("要点名称", max_length=200)
    basis = models.TextField("依据", blank=True)
    light_question = models.TextField("浅问", blank=True)
    deep_question = models.TextField("深问", blank=True)
    hit_signal = models.TextField("命中信号", blank=True)
    leverage = models.TextField("杠杆", blank=True)
    decision = models.CharField(
        "判定",
        max_length=20,
        choices=Decision.choices,
        default=Decision.PENDING,
    )
    strength = models.PositiveSmallIntegerField("强度", default=0)
    evidence_quote = models.TextField("证据原文", blank=True)
    order = models.PositiveSmallIntegerField("排序", default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "首轮沟通要点"
        verbose_name_plural = "首轮沟通要点"
        constraints = [
            models.UniqueConstraint(
                fields=["brief", "kind", "key"],
                name="uniq_first_call_point_brief_kind_key",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind}:{self.key}"


class FirstCallNode(models.Model):
    """首轮深度沟通 5 节点链路的单节点版本化输入/输出。"""

    class NodeKey(models.TextChoices):
        RESUME_ANALYSIS = "resume_analysis", "简历分析"
        WEB_RESEARCH = "web_research", "网搜事实"
        ANALYSIS = "analysis", "动力/阻力分析"
        TALKING_POINTS = "talking_points", "沟通要点"
        SCRIPT = "script", "结构化话术"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="first_call_nodes",
        verbose_name="案件",
    )
    node = models.CharField("节点", max_length=32, choices=NodeKey.choices)
    version = models.PositiveSmallIntegerField("版本", default=1)
    input_payload = models.JSONField("输入快照", default=dict, blank=True)
    output_payload = models.JSONField("结构化输出", default=dict, blank=True)
    upstream_refs = models.JSONField("上游引用", default=list, blank=True)
    is_stale = models.BooleanField("已过期", default=False)
    stale_reason = models.CharField("过期原因", max_length=200, blank=True)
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
        ordering = ["-id"]
        verbose_name = "首轮链路节点"
        verbose_name_plural = "首轮链路节点"
        constraints = [
            models.UniqueConstraint(
                fields=["case", "node", "version"],
                name="uniq_first_call_node_case_node_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.node} v{self.version}"
