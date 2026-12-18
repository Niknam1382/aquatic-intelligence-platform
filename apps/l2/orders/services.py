"""Order lifecycle services.

Rules:
- Order line snapshots are immutable and derived from authoritative catalog
  data supplied by checkout; client-submitted prices are never trusted.
- Financial, fulfilment, and stock statuses are separate fields.
- mark_paid_financial is called only by payments in step 3a after a verified
  capture; it emits order.paid. mark_stock_outcome changes only stock_status.
- Every state change records an append-only OrderStatusHistory row and audit
  record; order.created / order.paid / order.cancelled /
  order.needs_stock_resolution are published through the outbox in the same
  transaction as the change.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from apps.l0.core.money import parse_integer
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import require_capability
from apps.l2.orders.models import (
    FINANCIAL_PAID,
    FINANCIAL_UNPAID,
    STOCK_COMMITTED,
    STOCK_DISPATCHED,
    STOCK_NEEDS_STOCK_RESOLUTION,
    STOCK_PACKED,
    STOCK_PARTIALLY_DISPATCHED,
    STOCK_RELEASED,
    STOCK_RESERVED,
    STOCK_SHORTFALL_RESOLVED,
    Order,
    OrderLine,
    OrderStatusHistory,
)

_STOCK_OUTCOMES = {
    "committed": STOCK_COMMITTED,
    "packed": STOCK_PACKED,
    "partially_dispatched": STOCK_PARTIALLY_DISPATCHED,
    "dispatched": STOCK_DISPATCHED,
    "needs_stock_resolution": STOCK_NEEDS_STOCK_RESOLUTION,
    "shortfall_resolved": STOCK_SHORTFALL_RESOLVED,
    "released": STOCK_RELEASED,
    "reserved": STOCK_RESERVED,
}
_POST_COMMITMENT_STATES = {
    STOCK_COMMITTED,
    STOCK_PACKED,
    STOCK_PARTIALLY_DISPATCHED,
    STOCK_DISPATCHED,
    STOCK_NEEDS_STOCK_RESOLUTION,
    STOCK_SHORTFALL_RESOLVED,
}


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _money(value: Any, field: str) -> int:
    try:
        return parse_integer(value, field, minimum=0)
    except ValueError as exc:
        raise ValidationError(f"{field} must be a non-negative integer Rial amount.") from exc


def _staff_actor(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _audit(
    *,
    action: str,
    actor_id: uuid.UUID | None,
    target_type: str,
    target_public_id: Any,
    reason: str = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_id,
        actor_type="user" if actor_id else "system",
        target_type=target_type,
        target_public_id=str(target_public_id),
        module="orders",
        source="web" if actor_id else "system",
        reason=reason,
        metadata=metadata or {},
    )


def _history(
    order: Order,
    *,
    field_name: str,
    from_value: str,
    to_value: str,
    reason: str = "",
    actor_id: uuid.UUID | None = None,
) -> None:
    OrderStatusHistory.objects.create(
        order=order,
        field_name=field_name,
        from_value=from_value,
        to_value=to_value,
        reason=reason[:500],
        actor_id=actor_id,
    )


def lock_order(order_ref: Any) -> Order:
    """Lock an order row through the owning module (used by payments step 3b)."""
    order_uuid = _uuid(order_ref, "order_ref")
    order = Order.objects.select_for_update().filter(public_id=order_uuid).first()
    if order is None:
        raise NotFoundError("Order not found.")
    return order


def create_order(
    *,
    order_ref: Any,
    customer_ref: Any,
    customer_email: str,
    submission_key: Any,
    request_fingerprint: str,
    lines: list[dict[str, Any]],
    currency_code: str = "IRR",
) -> Order:
    """Create an unpaid order with immutable line snapshots inside checkout's transaction."""
    order_uuid = _uuid(order_ref, "order_ref")
    customer_uuid = _uuid(customer_ref, "customer_ref")
    submission_uuid = _uuid(submission_key, "submission_key")
    if currency_code != "IRR":
        raise ValidationError("Only IRR is supported as the order currency.")
    if not request_fingerprint:
        raise ValidationError("request_fingerprint is required.")
    if not lines:
        raise ValidationError("An order requires at least one line.")
    prepared: list[dict[str, Any]] = []
    subtotal = 0
    for raw in lines:
        line_ref = _uuid(raw.get("line_ref"), "line_ref")
        product_id = _uuid(raw.get("product_id"), "product_id")
        try:
            quantity = parse_integer(raw.get("quantity", 0), "quantity", minimum=1)
        except ValueError as exc:
            raise ValidationError("Order line quantity must be an integer of at least 1.") from exc
        unit_price = _money(raw.get("unit_price_rial"), "unit_price_rial")
        if unit_price < 1:
            raise ValidationError("Order line unit price must be positive.")
        sku = str(raw.get("sku") or "").strip()
        name = str(raw.get("name") or "").strip()
        if not sku or not name:
            raise ValidationError("Order line requires sku and product name snapshot.")
        line_total = unit_price * quantity
        subtotal += line_total
        prepared.append(
            {
                "public_id": line_ref,
                "product_id": product_id,
                "sku": sku[:64],
                "product_name": name[:200],
                "product_slug": str(raw.get("slug") or "")[:200],
                "description_snapshot": str(raw.get("description") or ""),
                "attributes_snapshot": raw.get("attributes") or {},
                "quantity": quantity,
                "unit_price_rial": unit_price,
                "currency_code": "IRR",
                "discount_rial": 0,
                "tax_rial": 0,
                "line_total_rial": line_total,
            }
        )
    with transaction.atomic():
        if Order.objects.filter(public_id=order_uuid).exists():
            raise ConflictError("An order with this reference already exists.")
        if Order.objects.filter(checkout_submission_key=submission_uuid).exists():
            raise ConflictError("An order for this checkout submission already exists.")
        order = Order.objects.create(
            public_id=order_uuid,
            customer_ref=customer_uuid,
            customer_email=(customer_email or "")[:254],
            checkout_submission_key=submission_uuid,
            request_fingerprint=request_fingerprint[:64],
            currency_code="IRR",
            subtotal_rial=subtotal,
            discount_rial=0,
            tax_rial=0,
            shipping_rial=0,
            total_rial=subtotal,
            financial_status=FINANCIAL_UNPAID,
            stock_status=STOCK_RESERVED,
        )
        for item in prepared:
            OrderLine.objects.create(order=order, **item)
        _history(
            order,
            field_name="financial_status",
            from_value="",
            to_value=FINANCIAL_UNPAID,
            reason="order created",
        )
        outbox.publish(
            "order.created",
            aggregate_type="Order",
            aggregate_id=order.public_id,
            payload={
                "order_id": str(order.public_id),
                "customer_ref": str(order.customer_ref),
                "total_rial": order.total_rial,
                "currency_code": order.currency_code,
                "line_count": len(prepared),
            },
        )
        _audit(
            action="orders.order.created",
            actor_id=None,
            target_type="Order",
            target_public_id=order.public_id,
            metadata={
                "total_rial": order.total_rial,
                "line_count": len(prepared),
                "submission_key": str(submission_uuid),
            },
        )
    return order


def mark_paid_financial(
    order_ref: Any,
    *,
    payment_ref: Any,
    captured_amount_rial: Any,
    actor_id: Any = None,
) -> Order:
    """Record a verified payment capture on the order (step 3a, called by payments).

    Idempotent for the same verified payment reference and captured amount.
    Emits order.paid exactly once. Never changes stock_status.
    """
    order_uuid = _uuid(order_ref, "order_ref")
    payment_uuid = _uuid(payment_ref, "payment_ref")
    amount = _money(captured_amount_rial, "captured_amount_rial")
    actor_uuid = _uuid(actor_id, "actor_id") if actor_id else None
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(public_id=order_uuid).first()
        if order is None:
            raise NotFoundError("Order not found.")
        if order.financial_status == FINANCIAL_PAID:
            if order.payment_ref == payment_uuid and order.captured_amount_rial == amount:
                return order
            raise ConflictError("Order is already financially paid by a different capture.")
        if order.financial_status != FINANCIAL_UNPAID:
            raise ConflictError(
                f"Order financial status is {order.financial_status} and cannot become paid."
            )
        if amount != order.total_rial:
            raise ValidationError("Captured amount does not match the order payable total.")
        order.financial_status = FINANCIAL_PAID
        order.payment_ref = payment_uuid
        order.captured_amount_rial = amount
        order.paid_at = timezone.now()
        order.save(
            update_fields=[
                "financial_status",
                "payment_ref",
                "captured_amount_rial",
                "paid_at",
                "updated_at",
            ]
        )
        _history(
            order,
            field_name="financial_status",
            from_value=FINANCIAL_UNPAID,
            to_value=FINANCIAL_PAID,
            reason="verified payment capture",
            actor_id=actor_uuid,
        )
        outbox.publish(
            "order.paid",
            aggregate_type="Order",
            aggregate_id=order.public_id,
            payload={
                "order_id": str(order.public_id),
                "payment_ref": str(payment_uuid),
                "captured_amount_rial": amount,
                "currency_code": order.currency_code,
            },
        )
        _audit(
            action="orders.order.paid_financial",
            actor_id=actor_uuid,
            target_type="Order",
            target_public_id=order.public_id,
            metadata={"payment_ref": str(payment_uuid), "captured_amount_rial": amount},
        )
    return order


def mark_stock_outcome(
    order_ref: Any,
    outcome: str,
    *,
    shortfall_ref: str = "",
    actor_id: Any = None,
) -> Order:
    """Change only stock_status after a stock-commitment/fulfilment outcome (step 3b).

    Never changes financial_status and never emits order.paid.
    """
    if outcome not in _STOCK_OUTCOMES:
        raise ValidationError(f"Unknown stock outcome: {outcome}")
    target = _STOCK_OUTCOMES[outcome]
    order_uuid = _uuid(order_ref, "order_ref")
    actor_uuid = _uuid(actor_id, "actor_id") if actor_id else None
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(public_id=order_uuid).first()
        if order is None:
            raise NotFoundError("Order not found.")
        previous = order.stock_status
        if previous == target:
            return order
        if previous in _POST_COMMITMENT_STATES and target == STOCK_RESERVED:
            raise ConflictError("A committed or resolved order stock state cannot return to reserved.")
        if previous == STOCK_NEEDS_STOCK_RESOLUTION and target == STOCK_COMMITTED:
            raise ConflictError(
                "A paid order in needs_stock_resolution requires explicit staff resolution."
            )
        if previous == STOCK_RELEASED and target in {STOCK_COMMITTED, STOCK_PACKED}:
            raise ConflictError("Released stock cannot be committed without a new reservation.")
        order.stock_status = target
        if shortfall_ref:
            order.stock_shortfall_ref = shortfall_ref[:64]
        order.save(update_fields=["stock_status", "stock_shortfall_ref", "updated_at"])
        _history(
            order,
            field_name="stock_status",
            from_value=previous,
            to_value=target,
            reason="stock outcome",
            actor_id=actor_uuid,
        )
        if target == STOCK_NEEDS_STOCK_RESOLUTION:
            outbox.publish(
                "order.needs_stock_resolution",
                aggregate_type="Order",
                aggregate_id=order.public_id,
                payload={
                    "order_id": str(order.public_id),
                    "shortfall_ref": shortfall_ref,
                    "requested_amount_rial": order.total_rial,
                    "currency_code": order.currency_code,
                },
            )
        _audit(
            action="orders.order.stock_outcome",
            actor_id=actor_uuid,
            target_type="Order",
            target_public_id=order.public_id,
            metadata={"from": previous, "to": target, "shortfall_ref": shortfall_ref},
        )
    return order



def apply_reservation_expired(order_ref: Any) -> Order | None:
    """Normalize an unpaid reserved order after its reservation expires.

    Called by the transactional Inventory outbox consumer. Only a still-unpaid,
    non-cancelled order in stock_status=reserved transitions to released.
    Paid/captured orders are left for the payment shortfall workflow; all other
    states are already terminal or require explicit staff action. Idempotent.
    """
    order_uuid = _uuid(order_ref, "order_ref")
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(public_id=order_uuid).first()
        if order is None:
            return None
        if order.stock_status != STOCK_RESERVED:
            return order
        if order.financial_status != FINANCIAL_UNPAID:
            return order
        return mark_stock_outcome(order.public_id, "released", actor_id=None)

def cancel(order_ref: Any, *, actor: Any = None, reason: str = "cancelled") -> Order:
    """Cancel an unpaid order. Paid orders require the unresolved refund policy."""
    order_uuid = _uuid(order_ref, "order_ref")
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValidationError("A cancellation reason is required.")
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(public_id=order_uuid).first()
        if order is None:
            raise NotFoundError("Order not found.")
        actor_id: uuid.UUID | None = None
        if actor is not None:
            if (
                not getattr(actor, "is_authenticated", False)
                or not getattr(actor, "is_active", False)
            ):
                raise PermissionDeniedError("An authenticated active account is required.")
            actor_uuid = uuid.UUID(str(actor.public_id))
            if actor_uuid == order.customer_ref:
                actor_id = actor_uuid
            else:
                actor_id = _staff_actor(actor, "orders.manage")
        if order.financial_status != FINANCIAL_UNPAID:
            raise ConflictError(
                "Paid orders cannot be cancelled here: refund policy is unresolved (ODD-03)."
            )
        if order.cancelled_at is not None:
            return order
        order.cancelled_at = timezone.now()
        order.cancellation_reason = clean_reason[:500]
        order.save(update_fields=["cancelled_at", "cancellation_reason", "updated_at"])
        _history(
            order,
            field_name="cancelled",
            from_value="",
            to_value="cancelled",
            reason=clean_reason,
            actor_id=actor_id,
        )
        outbox.publish(
            "order.cancelled",
            aggregate_type="Order",
            aggregate_id=order.public_id,
            payload={"order_id": str(order.public_id), "reason": clean_reason[:200]},
        )
        _audit(
            action="orders.order.cancelled",
            actor_id=actor_id,
            target_type="Order",
            target_public_id=order.public_id,
            reason=clean_reason,
        )
    return order
