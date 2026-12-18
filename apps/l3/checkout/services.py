"""Checkout orchestration (L3). Coordinates owning module services only.

Transaction boundary for submit:
  one transaction with lock order: inventory advisory submission lock ->
  StockPool/StockUnit rows (through inventory.reserve_stock) -> inserts Order,
  OrderLine, PaymentIntent, cart conversion, audit, and outbox events.
  Any failure rolls the whole transaction back. No external call runs here.
Idempotency: Order.checkout_submission_key UNIQUE plus request fingerprint.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import transaction

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import (
    AppError,
    ConflictError,
    PermissionDeniedError,
    UnavailableError,
    ValidationError,
)
from apps.l0.jobs import outbox
from apps.l2.inventory import queries as inventory_queries
from apps.l2.inventory import services as inventory_services
from apps.l2.inventory.models import StockReservationGroup
from apps.l2.orders import services as order_services
from apps.l2.orders.models import Order
from apps.l2.payments import services as payment_services
from apps.l2.payments.models import PaymentIntent
from apps.l3.cart import queries as cart_queries
from apps.l3.cart import services as cart_services

logger = logging.getLogger(__name__)


@dataclass
class CheckoutResult:
    order: Order
    intent: PaymentIntent | None
    reservation_group: StockReservationGroup | None
    created: bool


def checkout_enabled() -> bool:
    return bool(getattr(settings, "AIP_COMMERCE_CHECKOUT_ENABLED", False))


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _fingerprint(customer_ref: uuid.UUID, lines: list[tuple[str, int]]) -> str:
    payload = {
        "customer": str(customer_ref),
        "lines": sorted([[product_id, quantity] for product_id, quantity in lines]),
    }
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode("utf-8")).hexdigest()


def _result_for_existing(order: Order) -> CheckoutResult:
    group = inventory_queries.latest_reservation_group(order.public_id)
    intent = payment_services.intent_for_order(order.public_id)
    return CheckoutResult(order=order, intent=intent, reservation_group=group, created=False)


def _record_failed(customer_ref: uuid.UUID, submission_key: str, code: str) -> None:
    try:
        with transaction.atomic():
            outbox.publish(
                "checkout.failed",
                aggregate_type="Checkout",
                aggregate_id=uuid.uuid5(uuid.NAMESPACE_URL, f"checkout:{submission_key}"),
                payload={"submission_key": submission_key, "reason_code": code},
            )
            audit_services.record(
                action="checkout.failed",
                actor_id=customer_ref,
                actor_type="user",
                target_type="Checkout",
                target_public_id=submission_key,
                module="checkout",
                source="web",
                metadata={"reason_code": code},
            )
    except Exception:
        # Failure evidence is best-effort and must never mask the domain error.
        logger.exception("checkout.failed evidence could not be recorded")


def submit(
    user: Any,
    submission_key: Any,
    *,
    language: str = "fa",
) -> CheckoutResult:
    if not checkout_enabled():
        raise UnavailableError(
            "Online checkout is not enabled. Pricing, tax, shipping, and live payment "
            "policies are not approved for production yet.",
            code="checkout_disabled",
        )
    if (
        user is None
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active account is required to check out.")
    key = _uuid(submission_key, "submission_key")
    customer = uuid.UUID(str(user.public_id))
    view = cart_queries.cart_view(customer, language=language)
    existing = Order.objects.filter(checkout_submission_key=key).first()
    if existing is not None:
        if existing.customer_ref != customer:
            raise ConflictError(
                "This checkout submission key was already used with a different request.",
                code="submission_conflict",
            )
        if view["lines"]:
            if view["blockers"]:
                raise ConflictError(
                    "This checkout submission key was already used with a different request.",
                    code="submission_conflict",
                )
            replay_fingerprint = _fingerprint(
                customer,
                [(str(row["product"]["product_id"]), int(row["quantity"])) for row in view["lines"]],
            )
            if replay_fingerprint != existing.request_fingerprint:
                raise ConflictError(
                    "This checkout submission key was already used with a different request.",
                    code="submission_conflict",
                )
        return _result_for_existing(existing)
    if not view["lines"]:
        raise ValidationError("Cart is empty.", code="cart_empty")
    if view["blockers"]:
        raise ValidationError(
            "Some cart items are no longer available for purchase.", code="cart_blocked"
        )
    lines_plan: list[dict[str, Any]] = []
    fingerprint_lines: list[tuple[str, int]] = []
    for row in view["lines"]:
        product = row["product"]
        if product is None or not row["available"]:
            raise ValidationError(
                "Some cart items are no longer available for purchase.", code="cart_blocked"
            )
        lines_plan.append(
            {
                "line_ref": uuid.uuid4(),
                "product_id": product["product_id"],
                "sku": product["sku"],
                "name": product["name"],
                "slug": product["slug"],
                "description": product["description"],
                "attributes": product["attributes"],
                "quantity": row["quantity"],
                "unit_price_rial": product["unit_price_rial"],
            }
        )
        fingerprint_lines.append((str(product["product_id"]), int(row["quantity"])))
    fingerprint = _fingerprint(customer, fingerprint_lines)
    order_ref = uuid.uuid4()
    reservation_lines = [
        {
            "order_line_ref": str(line["line_ref"]),
            "product_id": str(line["product_id"]),
            "quantity": line["quantity"],
        }
        for line in lines_plan
    ]
    try:
        with transaction.atomic():
            group = inventory_services.reserve_stock(
                actor=None,
                submission_key=key,
                lines=reservation_lines,
                order_ref=order_ref,
                reason="Checkout submission",
            )
            if group.order_ref != order_ref:
                raise ConflictError(
                    "Reservation group belongs to a different submission.", code="submission_conflict"
                )
            order = order_services.create_order(
                order_ref=order_ref,
                customer_ref=customer,
                customer_email=getattr(user, "email", "") or "",
                submission_key=key,
                request_fingerprint=fingerprint,
                lines=lines_plan,
            )
            intent = payment_services.create_intent(
                order_ref=order_ref,
                amount_rial=order.total_rial,
                idempotency_key=f"intent:{order_ref}",
            )
            cart_services.convert_cart(customer, order_ref)
            outbox.publish(
                "checkout.completed",
                aggregate_type="Order",
                aggregate_id=order_ref,
                payload={
                    "submission_key": str(key),
                    "order_id": str(order_ref),
                    "intent_id": str(intent.public_id),
                    "reservation_group_id": str(group.public_id),
                    "total_rial": order.total_rial,
                    "currency_code": order.currency_code,
                },
            )
            audit_services.record(
                action="checkout.completed",
                actor_id=customer,
                actor_type="user",
                target_type="Order",
                target_public_id=order_ref,
                module="checkout",
                source="web",
                metadata={
                    "submission_key": str(key),
                    "intent_id": str(intent.public_id),
                    "reservation_group_id": str(group.public_id),
                    "total_rial": order.total_rial,
                },
            )
            return CheckoutResult(
                order=order, intent=intent, reservation_group=group, created=True
            )
    except ConflictError as exc:
        existing = Order.objects.filter(checkout_submission_key=key).first()
        if existing is not None and existing.customer_ref == customer:
            if existing.request_fingerprint != fingerprint:
                _record_failed(customer, str(key), "submission_conflict")
                raise ConflictError(
                    "This checkout submission key was already used with a different request.",
                    code="submission_conflict",
                ) from exc
            return _result_for_existing(existing)
        _record_failed(customer, str(key), exc.code)
        raise
    except AppError as exc:
        _record_failed(customer, str(key), exc.code)
        raise


def cancel_unpaid_order(order_ref: Any, *, actor: Any, reason: str) -> Order:
    """Approved cancellation before payment: release reservation, cancel intent, mark order."""
    from apps.l3.checkout import cancel_services  # local module keeps orders free of inventory imports

    return cancel_services.cancel_order(order_ref, actor=actor, reason=reason)
