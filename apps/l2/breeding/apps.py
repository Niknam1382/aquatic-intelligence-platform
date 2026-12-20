from django.apps import AppConfig


class BreedingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.breeding"
    label = "breeding"
    verbose_name = "Breeding Management"

    def ready(self) -> None:
        from apps.l2.breeding import handlers

        handlers.register()
