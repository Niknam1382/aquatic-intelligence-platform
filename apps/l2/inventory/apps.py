from django.apps import AppConfig


class InventoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.inventory"
    label = "inventory"
    verbose_name = "Inventory and Live Stock"

    def ready(self) -> None:
        from apps.l0.core import hooks
        from apps.l2.inventory.services import operations_summary

        hooks.register_operations_provider(operations_summary)
