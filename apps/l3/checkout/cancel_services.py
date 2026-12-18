"""Cancellation orchestration for unpaid orders (approved pre-payment transition).

Cancels the PaymentIntent (only when no unresolved attempt exists), releases the
inventory reservation, and marks the order cancelled. Paid orders are rejected
because refund policy is unresolved (ODD-03).
"""

from __future__ import annotations

from typing import Any

from django.db import transaction

from apps.l0.core.errors import ConflictError, NotFoundError
from apps.l2.inventory import queries as inventory_queries
from apps.l2.inventory import services as inventory_services
from apps.l2.orders import services as order_services
from apps.l2.orders.models import Order
from apps.l2.payments import services as payment_services


def cancel_order(order_ref: Any, *, actor: Any, reason: str) -> Order:
    with transaction.atomic():
        order = order_services.cancel(order_ref, actor=actor, reason=reason)
        payment_services.cancel_intent_for_order(order.public_id, reason=reason)
        try:
            inventory_services.release_reservation(
                order_ref=order.public_id, reason=reason, actor=None
            )
        except NotFoundError:
            pass
        except ConflictError:
            group = inventory_queries.latest_reservation_group(order.public_id)
            if group is None or group.status not in {"released", "expired"}:
                raise
        order_services.mark_stock_outcome(
            order.public_id, "released", actor_id=getattr(actor, "public_id", None)
        )
    return order
