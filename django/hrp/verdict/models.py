from __future__ import annotations

from django.conf import settings
from django.db import models


class Verdict(models.Model):
    class Decision(models.TextChoices):
        ADVANCE = "advance", "推进"
        HOLD = "hold", "暂缓"
        REJECT = "reject", "淘汰"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="verdicts",
        verbose_name="案件",
    )
    round_no = models.PositiveSmallIntegerField("轮次", default=1)
    decision = models.CharField("判定", max_length=20, choices=Decision.choices)
    summary = models.TextField("摘要", blank=True)
    reason = models.TextField("理由", blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="确认人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "判定"
        verbose_name_plural = "判定"

    def __str__(self) -> str:
        return f"第 {self.round_no} 轮 {self.get_decision_display()}"
