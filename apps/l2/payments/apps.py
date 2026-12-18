from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.payments"
    label = "payments"
    verbose_name = "Payments"

    def ready(self) -> None:
        from apps.l0.core import hooks
        from apps.l2.payments.services import operations_summary

        hooks.register_operations_provider(operations_summary)
