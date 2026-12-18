"""Orders consumers for Inventory outbox contracts."""

from __future__ import annotations

from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler


def handle_reservation_expired(event: OutboxEvent) -> None:
    """Update an unpaid reserved Order when its underlying reservation expires.

    Idempotent and transactional: the inventory event was emitted in the same
    transaction as the reservation expiry. Orders never imports payments; a
    later verified capture still produces the approved shortfall path.
    """
    from apps.l2.orders import services

    payload = event.payload if isinstance(event.payload, dict) else {}
    order_ref = payload.get("order_ref")
    if order_ref:
        services.apply_reservation_expired(order_ref)


def register() -> None:
    register_handler(
        "inventory.reservation_expired",
        handle_reservation_expired,
        name="orders.handlers.inventory.reservation_expired",
        replace=True,
    )
