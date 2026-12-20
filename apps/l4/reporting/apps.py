from django.apps import AppConfig


class ReportingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l4.reporting"
    label = "reporting"
    verbose_name = "Reporting and business intelligence"

    def ready(self) -> None:
        from apps.l4.reporting import handlers

        handlers.register()
