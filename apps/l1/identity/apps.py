from django.apps import AppConfig
from django.db import connections
from django.db.models.signals import post_migrate


def _sync_roles_after_migrate(
    sender: object = None, using: str | None = None, **kwargs: object
) -> None:
    from apps.l1.identity.models import Role
    from apps.l1.identity.roles import sync_roles

    database = using or "default"
    if Role._meta.db_table not in connections[database].introspection.table_names():
        # The identity app has been unapplied (for example during a full
        # reverse migration). There is no role table to synchronize.
        return
    sync_roles()


class IdentityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l1.identity"
    label = "identity"
    verbose_name = "Identity and Accounts"

    def ready(self) -> None:
        from apps.l0.core import hooks
        from apps.l1.identity import capabilities

        hooks.register_capability_checker(capabilities.can)
        post_migrate.connect(
            _sync_roles_after_migrate,
            sender=self,
            dispatch_uid="identity_sync_roles_after_migrate",
        )
