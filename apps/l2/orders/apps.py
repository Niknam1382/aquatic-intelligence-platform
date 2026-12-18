from django.apps import AppConfig


class OrdersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.orders"
    label = "orders"
    verbose_name = "Orders"

    def ready(self) -> None:
        from apps.l2.orders import handlers

        handlers.register()
