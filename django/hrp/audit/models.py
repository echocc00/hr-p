from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import QuerySet


class AuditLogQuerySet(QuerySet):
    """Append-only queryset: bulk update/delete are rejected."""

    def update(self, **kwargs):
        msg = "AuditLog is append-only: update() is not allowed"
        raise PermissionError(msg)

    def delete(self):
        msg = "AuditLog is append-only: delete() is not allowed"
        raise PermissionError(msg)


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
        verbose_name="操作者",
    )
    action = models.CharField("动作", max_length=64, db_index=True)
    object_type = models.CharField("对象类型", max_length=100, blank=True)
    object_id = models.CharField("对象编号", max_length=64, blank=True)
    before = models.JSONField("变更前", null=True, blank=True)
    after = models.JSONField("变更后", null=True, blank=True)
    request_id = models.CharField("请求编号", max_length=64, blank=True)
    ip_address = models.GenericIPAddressField("IP 地址", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_index=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        verbose_name = "审计日志"
        verbose_name_plural = "审计日志"

    def __str__(self) -> str:
        return (
            f"{self.action}@{self.created_at:%Y-%m-%d %H:%M:%S}"
            if self.created_at
            else str(self.action)
        )

    def save(self, *args, **kwargs) -> None:
        if self.pk is not None:
            msg = "AuditLog is append-only: existing rows cannot be saved"
            raise PermissionError(msg)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs) -> tuple[int, dict[str, int]]:
        msg = "AuditLog is append-only: delete() is not allowed"
        raise PermissionError(msg)
