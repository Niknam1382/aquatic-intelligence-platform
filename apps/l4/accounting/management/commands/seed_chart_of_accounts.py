"""Seed the configurable initial chart of accounts and ledger config."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.l4.accounting import services


class Command(BaseCommand):
    help = "Seed the initial chart of accounts (idempotent, configurable data)."

    def handle(self, *args: object, **options: object) -> None:
        result = services.seed_chart_of_accounts(actor=None)
        self.stdout.write(
            self.style.SUCCESS(
                f"Chart seed complete: created={len(result['created'])}, existing={len(result['existing'])}"
            )
        )
