from django.apps import AppConfig


class AssistantConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l3.assistant"
    label = "assistant"
    verbose_name = "Central AI Gateway and Assistant"

    def ready(self) -> None:
        from apps.l3.assistant import handlers

        handlers.register()
