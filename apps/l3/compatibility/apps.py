from django.apps import AppConfig


class CompatibilityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l3.compatibility"
    label = "compatibility"
    verbose_name = "Deterministic Compatibility Engine"
