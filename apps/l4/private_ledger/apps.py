from django.apps import AppConfig


class PrivateLedgerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l4.private_ledger"
    label = "private_ledger"
    verbose_name = "Owner private ledger isolation foundation"

    def ready(self) -> None:
        # No business models, signals, admin, or outbox handlers are
        # registered here while ODD-14 remains open (ADR-013 foundation only).
        pass
