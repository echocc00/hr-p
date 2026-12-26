from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "hrp.audit"
    verbose_name = "审计"

    def ready(self) -> None:
        from . import signals  # noqa: F401, PLC0415
