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

    class Status(models.TextChoices):
        ACTIVE = "active", "进行中"
        ARCHIVED = "archived", "已归档"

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
    jd_text = models.TextField("JD 正文", blank=True)
    stage = models.CharField(
        "阶段",
        max_length=20,
        choices=Stage.choices,
        default=Stage.PROFILE,
    )
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    objects = ScopedQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        verbose_name = "案件"
        verbose_name_plural = "案件"
        constraints = [
            models.UniqueConstraint(
                fields=["team", "code"],
                name="uniq_case_team_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.title}"


class Candidate(models.Model):
    case = models.OneToOneField(
        Case,
        on_delete=models.CASCADE,
        related_name="candidate",
        verbose_name="案件",
    )
    name = models.CharField("候选人姓名", max_length=100)
    company = models.CharField("当前公司", max_length=100, blank=True)
    position = models.CharField("当前职位", max_length=100, blank=True)
    phone = models.CharField("电话", max_length=32, blank=True)
    email = models.EmailField("邮箱", blank=True)
    source = models.CharField("来源", max_length=50, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "候选人"
        verbose_name_plural = "候选人"

    def __str__(self) -> str:
        return self.name


class Resume(models.Model):
    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.CASCADE,
        related_name="resumes",
        verbose_name="候选人",
    )
    file_name = models.CharField("文件名", max_length=255)
    raw_text = models.TextField("简历文本", blank=True)
    parsed = models.JSONField("解析结果", null=True, blank=True)
    is_primary = models.BooleanField("主简历", default=False)
    uploaded_at = models.DateTimeField("上传时间", auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "-id"]
        verbose_name = "简历"
        verbose_name_plural = "简历"

    def __str__(self) -> str:
        return self.file_name
