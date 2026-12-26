from __future__ import annotations

from django.conf import settings
from django.db import models


class CallPrep(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        CONFIRMED = "confirmed", "已确认"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="callpreps",
        verbose_name="案件",
    )
    version = models.PositiveSmallIntegerField("版本", default=1)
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
        verbose_name = "通话提纲"
        verbose_name_plural = "通话提纲"

    def __str__(self) -> str:
        return f"提纲 v{self.version}"


class CallPrepItem(models.Model):
    callprep = models.ForeignKey(
        CallPrep,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="通话提纲",
    )
    section = models.CharField("板块", max_length=100)
    content = models.TextField("内容", blank=True)
    order = models.PositiveSmallIntegerField("排序", default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "提纲条目"
        verbose_name_plural = "提纲条目"

    def __str__(self) -> str:
        return self.section
