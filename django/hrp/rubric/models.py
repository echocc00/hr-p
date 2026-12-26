from __future__ import annotations

from django.conf import settings
from django.db import models


class RubricVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        PUBLISHED = "published", "已发布"
        ARCHIVED = "archived", "已归档"

    name = models.CharField("评分表名称", max_length=100)
    version = models.CharField("版本", max_length=50)
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    checksum = models.CharField("校验和", max_length=64, blank=True)
    published_at = models.DateTimeField("发布时间", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "评分表版本"
        verbose_name_plural = "评分表版本"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "version"],
                name="uniq_rubric_version_name_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} {self.version}"


class RubricCriterion(models.Model):
    version = models.ForeignKey(
        RubricVersion,
        on_delete=models.CASCADE,
        related_name="criteria",
        verbose_name="评分表版本",
    )
    key = models.CharField("维度键", max_length=64)
    title = models.CharField("维度名称", max_length=200)
    description = models.TextField("维度说明", blank=True)
    weight = models.PositiveSmallIntegerField("权重", default=1)
    order = models.PositiveSmallIntegerField("排序", default=0)
    is_required = models.BooleanField("必填", default=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "评分维度"
        verbose_name_plural = "评分维度"
        constraints = [
            models.UniqueConstraint(
                fields=["version", "key"],
                name="uniq_rubric_criterion_version_key",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.key}: {self.title}"
