from __future__ import annotations

from django.conf import settings
from django.db import models


class Diagnosis(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        CONFIRMED = "confirmed", "已确认"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="diagnoses",
        verbose_name="案件",
    )
    version = models.PositiveSmallIntegerField("版本", default=1)
    summary = models.TextField("诊断摘要", blank=True)
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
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
        verbose_name = "诊断"
        verbose_name_plural = "诊断"

    def __str__(self) -> str:
        return f"诊断 v{self.version}"


class DiagnosisItem(models.Model):
    class Decision(models.TextChoices):
        PENDING = "pending", "待定"
        ADOPTED = "adopted", "采纳"
        EDITED = "edited", "修改后采纳"
        DISMISSED = "dismissed", "忽略"

    diagnosis = models.ForeignKey(
        Diagnosis,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="诊断",
    )
    dimension = models.CharField("维度", max_length=100)
    finding = models.TextField("发现", blank=True)
    evidence = models.TextField("依据", blank=True)
    suggestion = models.TextField("建议", blank=True)
    decision = models.CharField(
        "决策",
        max_length=20,
        choices=Decision.choices,
        default=Decision.PENDING,
    )
    order = models.PositiveSmallIntegerField("排序", default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "诊断项"
        verbose_name_plural = "诊断项"

    def __str__(self) -> str:
        return self.dimension
