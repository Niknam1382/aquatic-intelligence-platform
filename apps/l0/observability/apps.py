from django.apps import AppConfig


class ObservabilityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l0.observability"
    label = "observability"
    verbose_name = "Observability"

    def ready(self) -> None:
        from apps.l0.observability import checks  # noqa: F401
