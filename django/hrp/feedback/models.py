from __future__ import annotations

from django.conf import settings
from django.db import models


class Feedback(models.Model):
    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="feedbacks",
        verbose_name="案件",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="作者",
    )
    content = models.TextField("内容")
    rating = models.PositiveSmallIntegerField("评分", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "反馈"
        verbose_name_plural = "反馈"

    def __str__(self) -> str:
        return f"反馈@{self.case_id}"
