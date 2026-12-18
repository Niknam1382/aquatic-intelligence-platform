"""Read-only order queries with strict customer ownership filtering."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import Prefetch, QuerySet

from apps.l0.core.errors import ValidationError
from apps.l2.orders.models import Order, OrderLine, OrderStatusHistory


def _uuid(value: Any, field: str = "identifier") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _base_queryset() -> QuerySet[Order]:
    return Order.objects.prefetch_related(
        Prefetch("lines", queryset=OrderLine.objects.order_by("id")),
        Prefetch(
            "status_history",
            queryset=OrderStatusHistory.objects.order_by("id"),
        ),
    )


def order_amount(order_ref: Any) -> dict[str, Any] | None:
    """Return authoritative payable amount data for payments validation."""
    order_uuid = _uuid(order_ref, "order_ref")
    row = (
        Order.objects.filter(public_id=order_uuid)
        .values("public_id", "total_rial", "currency_code", "financial_status", "stock_status")
        .first()
    )
    return dict(row) if row else None


def order_total_quantity(order_ref: Any) -> int:
    order_uuid = _uuid(order_ref, "order_ref")
    total = 0
    for line in OrderLine.objects.filter(order__public_id=order_uuid).only("quantity"):
        total += line.quantity
    return max(total, 1)


def order_for_customer(order_ref: Any, customer_ref: Any) -> Order | None:
    order_uuid = _uuid(order_ref, "order_ref")
    customer_uuid = _uuid(customer_ref, "customer_ref")
    return _base_queryset().filter(public_id=order_uuid, customer_ref=customer_uuid).first()


def list_orders_for_customer(customer_ref: Any, *, limit: int = 100) -> list[Order]:
    customer_uuid = _uuid(customer_ref, "customer_ref")
    return list(
        _base_queryset().filter(customer_ref=customer_uuid).order_by("-created_at", "-id")[:limit]
    )


def order_for_staff(order_ref: Any) -> Order | None:
    order_uuid = _uuid(order_ref, "order_ref")
    return _base_queryset().filter(public_id=order_uuid).first()
