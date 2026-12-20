from django.apps import AppConfig


class SupportConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l3.support"
    label = "support"
    verbose_name = "Customer Support and DOA Claims"
