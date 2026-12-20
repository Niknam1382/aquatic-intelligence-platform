from django.apps import AppConfig


class LivestockConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.livestock"
    label = "livestock"
    verbose_name = "Livestock and Product Passport"

    def ready(self) -> None:
        from apps.l2.livestock import handlers

        handlers.register()
