from django.apps import AppConfig


class JobsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l0.jobs"
    label = "jobs"
    verbose_name = "Jobs and Transactional Outbox"

    def ready(self) -> None:
        from apps.l0.core import hooks
        from apps.l0.jobs.services import health_snapshot, operations_summary

        hooks.register_health_provider(health_snapshot)
        hooks.register_operations_provider(operations_summary)
