from __future__ import annotations

from django.db import models


class IntegrationConfig(models.Model):
    class Provider(models.TextChoices):
        LLM = "llm", "大模型"
        ASR = "asr", "语音识别"
        OSS = "oss", "对象存储"
        OTHER = "other", "其他"

    provider = models.CharField("提供方", max_length=20, choices=Provider.choices)
    name = models.CharField("名称", max_length=100)
    endpoint = models.URLField("接口地址", max_length=500, blank=True)
    api_key_env = models.CharField("密钥环境变量名", max_length=100, blank=True)
    is_enabled = models.BooleanField("启用", default=False)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["provider", "name"]
        verbose_name = "集成配置"
        verbose_name_plural = "集成配置"

    def __str__(self) -> str:
        return f"{self.provider}:{self.name}"
