"""Database router isolating the owner private ledger (ADR-013).

The private_ledger app routes only to the ``private_ledger`` alias. No other
app may read, write, relate, or migrate on that alias, and private_ledger
models never migrate to the business database.
"""

from __future__ import annotations

from typing import Any

PRIVATE_ALIAS = "private_ledger"
PRIVATE_APP_LABEL = "private_ledger"


class PrivateLedgerRouter:
    def db_for_read(self, model: Any, **hints: Any) -> str | None:
        if model._meta.app_label == PRIVATE_APP_LABEL:
            return PRIVATE_ALIAS
        return None

    def db_for_write(self, model: Any, **hints: Any) -> str | None:
        if model._meta.app_label == PRIVATE_APP_LABEL:
            return PRIVATE_ALIAS
        return None

    def allow_relation(self, obj1: Any, obj2: Any, **hints: Any) -> bool:
        first = obj1._meta.app_label == PRIVATE_APP_LABEL
        second = obj2._meta.app_label == PRIVATE_APP_LABEL
        return first == second

    def allow_migrate(
        self, db: str, app_label: str, model_name: str | None = None, **hints: Any
    ) -> bool | None:
        if app_label == PRIVATE_APP_LABEL:
            return db == PRIVATE_ALIAS
        if db == PRIVATE_ALIAS:
            return False
        return None
