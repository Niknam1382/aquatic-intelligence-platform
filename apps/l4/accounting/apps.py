from django.apps import AppConfig


class AccountingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l4.accounting"
    label = "accounting"
    verbose_name = "Business Accounting"

    def ready(self) -> None:
        from apps.l4.accounting import handlers

        handlers.register()
