from django.apps import AppConfig


class AuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l0.audit"
    label = "audit"
    verbose_name = "Audit Log"

    def ready(self) -> None:
        from apps.l0.audit import services
        from apps.l0.core import hooks

        hooks.register_audit_sink(services.record)
