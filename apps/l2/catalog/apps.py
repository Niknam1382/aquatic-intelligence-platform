from django.apps import AppConfig


class CatalogConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.catalog"
    label = "catalog"
    verbose_name = "Catalog and Product Attributes"

    def ready(self) -> None:
        from apps.l0.core import hooks
        from apps.l2.catalog import handlers, queries

        hooks.register_media_access_checker(queries.asset_is_public)
        handlers.register()
