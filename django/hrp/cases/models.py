from __future__ import annotations

from django.conf import settings
from django.db import models

from hrp.accounts.scoping import ScopedQuerySet


class Case(models.Model):
    class Stage(models.TextChoices):
        PROFILE = "profile", "建档"
        DIAGNOSIS = "diagnosis", "诊断"
        CALLPREP = "callprep", "提纲"
        COMMUNICATION = "communication", "沟通"
        VERDICT = "verdict", "判定"
        FEEDBACK = "feedback", "反馈"

    team = models.ForeignKey(
        "accounts.Team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cases",
        verbose_name="所属团队",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_cases",
        verbose_name="负责人",
    )
    code = models.CharField("案件编号", max_length=50)
    title = models.CharField("案件名称", max_length=200)
    stage = models.CharField(
        "阶段",
        max_length=20,
        choices=Stage.choices,
        default=Stage.PROFILE,
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    objects = ScopedQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        verbose_name = "案件"
        verbose_name_plural = "案件"

    def __str__(self) -> str:
        return f"{self.code} {self.title}"
