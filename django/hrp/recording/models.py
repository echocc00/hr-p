from __future__ import annotations

from django.conf import settings
from django.db import models


class Recording(models.Model):
    class Status(models.TextChoices):
        UPLOADED = "uploaded", "已上传"
        TRANSCRIBING = "transcribing", "转写中"
        TRANSCRIBED = "transcribed", "已转写"
        FAILED = "failed", "失败"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="recordings",
        verbose_name="案件",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="上传人",
    )
    file_name = models.CharField("文件名", max_length=255)
    duration_seconds = models.PositiveIntegerField("时长(秒)", default=0)
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "录音"
        verbose_name_plural = "录音"

    def __str__(self) -> str:
        return self.file_name


class Transcript(models.Model):
    recording = models.OneToOneField(
        Recording,
        on_delete=models.CASCADE,
        related_name="transcript",
        verbose_name="录音",
    )
    text = models.TextField("转写文本", blank=True)
    segments = models.JSONField("分段", default=list, blank=True)
    language = models.CharField("语言", max_length=16, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "转写"
        verbose_name_plural = "转写"

    def __str__(self) -> str:
        return f"转写@{self.recording_id}"
