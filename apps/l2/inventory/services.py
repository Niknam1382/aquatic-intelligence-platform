"""Inventory domain services following ADR-010 and the A0.5 physical model.

All material stock changes are transactional, row-locked in deterministic
order, audited, and append-only. PostgreSQL constraints and triggers are the
final guard. Inventory never imports orders, payments, shipping, livestock, or
breeding. Future modules call this service surface; they never edit counters.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.core.money import parse_integer
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import require_capability
from apps.l2.catalog import queries as catalog_queries
from apps.l2.inventory.models import (
    HOLD_CAPTURED,
    HOLD_UNRESOLVED,
    MOVEMENT_KINDS,
    READINESS_ACCLIMATING,
    READINESS_CHOICES,
    READINESS_DAMAGED,
    READINESS_IN_QUARANTINE,
    READINESS_READY_FOR_SALE,
    READINESS_READY_FOR_SHIPPING,
    READINESS_TEMPORARILY_UNAVAILABLE,
    RESERVATION_ACTIVE,
    RESERVATION_COMMITTED,
    RESERVATION_DISPATCHED,
    RESERVATION_EXPIRED,
    RESERVATION_PARTIALLY_DISPATCHED,
    RESERVATION_RELEASED,
    TRACKING_POOL,
    TRACKING_UNIT,
    UNIT_ACCLIMATING,
    UNIT_AVAILABLE,
    UNIT_COMMITTED,
    UNIT_DAMAGED,
    UNIT_DELIVERED,
    UNIT_DISPATCHED,
    UNIT_INITIAL_STATES,
    UNIT_LOST,
    UNIT_PACKED,
    UNIT_QUARANTINED,
    UNIT_RESERVED,
    UNIT_RETURNED,
    UNIT_UNAVAILABLE,
    InventoryItem,
    InventoryShortfall,
    StockMovement,
    StockPool,
    StockReconciliation,
    StockReservation,
    StockReservationGroup,
    StockUnit,
)

READINESS_VALUE_SET = {value for value, _label in READINESS_CHOICES}
REASON_REQUIRED = "A reason is required."


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a valid UUID.") from exc


def _optional_uuid(value: Any, field: str) -> uuid.UUID | None:
    if value in (None, ""):
        return None
    return _uuid(value, field)


def _positive_int(value: Any, field: str) -> int:
    try:
        return parse_integer(value, field, minimum=1)
    except ValueError as exc:
        raise ValidationError(f"{field} must be a positive integer.") from exc


def _signed_int(value: Any, field: str) -> int:
    try:
        return parse_integer(value, field)
    except ValueError as exc:
        raise ValidationError(f"{field} must be an integer.") from exc


def _reason(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        raise ValidationError(REASON_REQUIRED)
    return text


def _actor_uuid(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _trusted_actor(actor: Any, capability: str) -> tuple[uuid.UUID | None, str]:
    if actor is None:
        return None, "system"
    return _actor_uuid(actor, capability), "user"


def _audit(
    *,
    action: str,
    actor_id: uuid.UUID | None,
    actor_type: str = "user",
    target_type: str,
    target_public_id: Any,
    reason: str = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_id,
        actor_type=actor_type if actor_id else "system",
        target_type=target_type,
        target_public_id=str(target_public_id),
        module="inventory",
        source="web" if actor_id else "system",
        reason=reason,
        metadata=metadata or {},
    )


def _require_product(product_public_id: uuid.UUID) -> None:
    if not catalog_queries.catalog_product_exists(product_public_id):
        raise NotFoundError("Catalog product not found.")


def _item_for_product(product_id: uuid.UUID, *, mode: str | None = None) -> InventoryItem | None:
    item = InventoryItem.objects.filter(product_id=product_id).first()
    if item is not None and mode is not None and item.tracking_mode != mode:
        raise ConflictError(f"Product {product_id} is already tracked as {item.tracking_mode}, not {mode}.")
    return item


def _get_or_create_item(product_id: uuid.UUID, mode: str) -> InventoryItem:
    _require_product(product_id)
    item = _item_for_product(product_id)
    if item is not None:
        if item.tracking_mode != mode:
            raise ConflictError(
                f"Product {product_id} is already tracked as {item.tracking_mode}, not {mode}."
            )
        return item
    try:
        with transaction.atomic():
            return InventoryItem.objects.create(product_id=product_id, tracking_mode=mode)
    except IntegrityError as exc:
        raise ConflictError("Inventory item creation conflicted; retry the operation.") from exc


def _new_pool(
    *,
    item: InventoryItem,
    readiness_class: str,
    batch_ref: uuid.UUID | None,
    unit_cost_rial: int | None,
    location: str,
    notes: str,
) -> StockPool:
    if readiness_class not in READINESS_VALUE_SET:
        raise ValidationError("Invalid pool readiness class.")
    return StockPool.objects.create(
        inventory_item=item,
        product_id=item.product_id,
        batch_ref=batch_ref,
        readiness_class=readiness_class,
        on_hand=0,
        reserved=0,
        committed=0,
        unit_cost_rial=unit_cost_rial,
        location=(location or "").strip()[:255],
        notes=(notes or "").strip(),
    )


def _movement(
    *,
    item: InventoryItem,
    pool: StockPool | None = None,
    unit: StockUnit | None = None,
    kind: str,
    quantity: int,
    on_hand_delta: int = 0,
    reserved_delta: int = 0,
    committed_delta: int = 0,
    from_pool: StockPool | None = None,
    to_pool: StockPool | None = None,
    from_state: str = "",
    to_state: str = "",
    reservation: StockReservation | None = None,
    order_ref: uuid.UUID | None = None,
    shipment_ref: uuid.UUID | None = None,
    transfer_uuid: uuid.UUID | None = None,
    reason: str = "",
    reference_type: str = "",
    reference_id: str = "",
    actor_id: uuid.UUID | None = None,
    idempotency_key: str,
    unit_cost_rial: int | None = None,
    cost_source: str = "",
    supplier_ref: str = "",
    invoice_ref: str = "",
) -> StockMovement:
    if kind not in MOVEMENT_KINDS:
        raise ValidationError("Invalid stock movement kind.")
    if not idempotency_key or len(idempotency_key) > 160:
        raise ValidationError("A valid idempotency key is required.")
    cost_total = unit_cost_rial * quantity if unit_cost_rial is not None else None
    return StockMovement.objects.create(
        inventory_item=item,
        pool=pool,
        unit=unit,
        kind=kind,
        quantity=quantity,
        on_hand_delta=on_hand_delta,
        reserved_delta=reserved_delta,
        committed_delta=committed_delta,
        from_pool=from_pool,
        to_pool=to_pool,
        from_state=from_state,
        to_state=to_state,
        reservation=reservation,
        order_ref=order_ref,
        shipment_ref=shipment_ref,
        transfer_uuid=transfer_uuid,
        reason=reason,
        reference_type=reference_type[:64],
        reference_id=str(reference_id)[:128],
        actor_id=actor_id,
        idempotency_key=idempotency_key[:160],
        unit_cost_rial=unit_cost_rial,
        cost_total_rial=cost_total,
        cost_source=cost_source[:32],
        supplier_ref=supplier_ref[:128],
        invoice_ref=invoice_ref[:128],
    )


def _event(
    event_type: str,
    *,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    payload: dict[str, Any],
    event_id: uuid.UUID | None = None,
) -> None:
    outbox.publish(
        event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=payload,
        event_id=event_id,
    )


def _movement_event(
    movements: list[StockMovement],
    *,
    group: StockReservationGroup | None = None,
    order_ref: uuid.UUID | None = None,
) -> None:
    if not movements:
        return
    first = movements[0]
    kind = first.kind
    if kind == "mortality":
        _event(
            "inventory.mortality_recorded",
            aggregate_type="InventoryMovement",
            aggregate_id=first.public_id,
            payload={
                "movement_id": str(first.public_id),
                "inventory_item_id": str(first.inventory_item.product_id),
                "quantity": first.quantity,
                "unit_cost_rial": first.unit_cost_rial,
                "cost_total_rial": first.cost_total_rial,
                "cost_source": first.cost_source,
                "batch_ref": str(
                    first.pool.batch_ref
                    if first.pool is not None and first.pool.batch_ref is not None
                    else (first.unit.batch_ref if first.unit is not None and first.unit.batch_ref else None)
                )
                if (
                    (first.pool is not None and first.pool.batch_ref is not None)
                    or (first.unit is not None and first.unit.batch_ref is not None)
                )
                else None,
            },
            event_id=uuid.uuid5(uuid.NAMESPACE_URL, f"inventory.mortality_recorded:{first.public_id}"),
        )
        return
    payload: dict[str, Any] = {
        "movement_ids": [str(m.public_id) for m in movements],
        "kinds": sorted({m.kind for m in movements}),
        "inventory_item_id": str(first.inventory_item.product_id),
    }
    if group is not None:
        payload["reservation_group_id"] = str(group.public_id)
    if order_ref is not None:
        payload["order_ref"] = str(order_ref)
    _event(
        "inventory.movement_posted",
        aggregate_type="InventoryMovement",
        aggregate_id=first.public_id,
        payload=payload,
    )


def _idempotency_suffix(key: Any) -> str:
    raw = "" if key is None else str(key).strip()
    if not raw:
        return uuid.uuid4().hex
    return raw[:120]


def _lock_rows_for_items(item_ids: set[int]) -> None:
    """Lock pools/units in ascending inventory_item_id then id order (ADR-010 §9)."""
    for item_id in sorted(item_ids):
        item = InventoryItem.objects.filter(pk=item_id).only("tracking_mode").first()
        if item is None:
            continue
        if item.tracking_mode == TRACKING_POOL:
            list(StockPool.objects.select_for_update().filter(inventory_item_id=item_id).order_by("id"))
        else:
            list(StockUnit.objects.select_for_update().filter(inventory_item_id=item_id).order_by("id"))


def _lock_group_stock(group: StockReservationGroup) -> list[StockReservation]:
    reservations = list(
        StockReservation.objects.select_for_update(of=("self",))
        .filter(group=group)
        .order_by("id")
        .select_related("inventory_item", "pool", "unit")
    )
    _lock_rows_for_items({r.inventory_item_id for r in reservations})
    # Re-read locked stock rows after acquisition.
    for reservation in reservations:
        if reservation.pool_id:
            reservation.pool = StockPool.objects.select_for_update().get(pk=reservation.pool_id)
        if reservation.unit_id:
            reservation.unit = StockUnit.objects.select_for_update().get(pk=reservation.unit_id)
    return reservations


def _lock_submission(submission_key: uuid.UUID) -> None:
    """Serialize the same submission key in PostgreSQL without touching Redis."""
    digest = hashlib.sha256(str(submission_key).encode("utf-8")).digest()
    lock_id = int.from_bytes(digest[:8], "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_id])


def _group_fingerprint(order_ref: uuid.UUID | None, lines: list[dict[str, Any]]) -> str:
    canonical = {
        "order_ref": str(order_ref) if order_ref else None,
        "lines": sorted(
            [
                {
                    "order_line_ref": str(line["order_line_ref"]),
                    "product_id": str(line["product_id"]),
                    "quantity": line["quantity"],
                    "pool_id": line.get("pool_id"),
                    "unit_id": line.get("unit_id"),
                }
                for line in lines
            ],
            key=lambda row: (
                row["order_line_ref"],
                row["product_id"],
                row["pool_id"] if row["pool_id"] is not None else -1,
                row["unit_id"] if row["unit_id"] is not None else -1,
                row["quantity"],
            ),
        ),
    }
    return hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _normalize_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(lines, list) or not lines:
        raise ValidationError("At least one reservation line is required.")
    normalized: list[dict[str, Any]] = []
    seen_lines: set[uuid.UUID] = set()
    for raw in lines:
        if not isinstance(raw, dict):
            raise ValidationError("Each reservation line must be an object.")
        line_ref = _uuid(raw.get("order_line_ref"), "order_line_ref")
        if line_ref in seen_lines:
            raise ValidationError("Duplicate order_line_ref in reservation request.")
        seen_lines.add(line_ref)
        product_id = _uuid(raw.get("product_public_id", raw.get("product_id")), "product_id")
        quantity = _positive_int(raw.get("quantity"), "quantity")
        pool_id = raw.get("pool_id")
        unit_id = raw.get("unit_id")
        if pool_id is not None and unit_id is not None:
            raise ValidationError("A line cannot target both a pool and a unit.")
        normalized.append(
            {
                "order_line_ref": line_ref,
                "product_id": product_id,
                "quantity": quantity,
                "pool_id": int(pool_id) if pool_id is not None else None,
                "unit_id": int(unit_id) if unit_id is not None else None,
            }
        )
    return normalized


def _ttl() -> timedelta:
    return timedelta(seconds=int(getattr(settings, "AIP_INVENTORY_RESERVATION_TTL_SECONDS", 1200)))


def _grace() -> timedelta:
    return timedelta(seconds=int(getattr(settings, "AIP_INVENTORY_RESERVATION_GRACE_SECONDS", 1800)))


def _max_hold() -> timedelta:
    return timedelta(seconds=int(getattr(settings, "AIP_INVENTORY_RESERVATION_MAX_HOLD_SECONDS", 3600)))


# ---------------------------------------------------------------------------
# Receipt and stock creation
# ---------------------------------------------------------------------------


def _receive_pool_in_tx(
    *,
    product_id: uuid.UUID,
    readiness_class: str,
    quantity: int,
    batch_ref: uuid.UUID | None,
    unit_cost_rial: int | None,
    location: str,
    notes: str,
    reason: str,
    reference_type: str,
    reference_id: str,
    supplier_ref: str,
    invoice_ref: str,
    actor_id: uuid.UUID | None,
    idempotency_key: str,
) -> tuple[StockPool, StockMovement, bool]:
    existing = StockMovement.objects.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        if existing.kind != "intake" or existing.pool_id is None:
            raise ConflictError("Idempotency key was used for a different operation.")
        assert existing.pool is not None
        return existing.pool, existing, False
    item = _get_or_create_item(product_id, TRACKING_POOL)
    target: StockPool | None = None
    if batch_ref is not None:
        target = (
            StockPool.objects.select_for_update()
            .filter(inventory_item=item, readiness_class=readiness_class, batch_ref=batch_ref)
            .first()
        )
    if target is None:
        target = _new_pool(
            item=item,
            readiness_class=readiness_class,
            batch_ref=batch_ref,
            unit_cost_rial=unit_cost_rial,
            location=location,
            notes=notes,
        )
    target.on_hand = target.on_hand + quantity
    target.save(update_fields=["on_hand", "updated_at"])
    movement = _movement(
        item=item,
        pool=target,
        kind="intake",
        quantity=quantity,
        on_hand_delta=quantity,
        reason=reason,
        reference_type=reference_type,
        reference_id=reference_id,
        actor_id=actor_id,
        idempotency_key=idempotency_key,
        unit_cost_rial=unit_cost_rial,
        supplier_ref=supplier_ref,
        invoice_ref=invoice_ref,
    )
    return target, movement, True


def receive_pool_stock(
    *,
    actor: Any,
    product_public_id: Any,
    readiness_class: str,
    quantity: int,
    reason: str,
    batch_ref: Any = None,
    location: str = "",
    notes: str = "",
    idempotency_key: str | None = None,
    reference_type: str = "",
    reference_id: str = "",
    supplier_ref: str = "",
    invoice_ref: str = "",
    unit_cost_rial: int | None = None,
) -> StockPool:
    """Receive grouped stock into a homogeneous readiness pool."""
    actor_id = _actor_uuid(actor, "inventory.receive")
    product_id = _uuid(product_public_id, "product_public_id")
    clean_reason = _reason(reason)
    qty = _positive_int(quantity, "quantity")
    if readiness_class not in READINESS_VALUE_SET:
        raise ValidationError("Invalid pool readiness class.")
    batch = _optional_uuid(batch_ref, "batch_ref")
    key = f"intake:{_idempotency_suffix(idempotency_key)}"
    cost = int(unit_cost_rial) if unit_cost_rial is not None else None
    if cost is not None and cost < 0:
        raise ValidationError("unit_cost_rial cannot be negative.")
    with transaction.atomic():
        pool, movement, created = _receive_pool_in_tx(
            product_id=product_id,
            readiness_class=readiness_class,
            quantity=qty,
            batch_ref=batch,
            unit_cost_rial=cost,
            location=location,
            notes=notes,
            reason=clean_reason,
            reference_type=reference_type,
            reference_id=reference_id,
            supplier_ref=supplier_ref,
            invoice_ref=invoice_ref,
            actor_id=actor_id,
            idempotency_key=key,
        )
        if created:
            _audit(
                action="inventory.stock_pool.received",
                actor_id=actor_id,
                target_type="StockPool",
                target_public_id=pool.pk,
                reason=clean_reason,
                metadata={
                    "product_id": str(product_id),
                    "quantity": qty,
                    "readiness_class": readiness_class,
                    "movement_id": str(movement.public_id),
                },
            )
            _movement_event([movement])
    return pool


def intake_pools(
    product_public_id: Any,
    batch_ref: Any,
    initial_pools: dict[str, int] | list[dict[str, Any]],
    *,
    idempotency_key: str,
    actor: Any = None,
    reason: str = "",
    location: str = "",
    notes: str = "",
    unit_cost_rial: int | None = None,
) -> list[StockPool]:
    """Breeding/livestock integration intake: one pool per readiness class.

    Retrying the same idempotency key returns the previously created pool set.
    """
    product_id = _uuid(product_public_id, "product_public_id")
    batch = _optional_uuid(batch_ref, "batch_ref")
    if batch is None:
        raise ValidationError("batch_ref is required for integrated pool intake.")
    if not idempotency_key or not str(idempotency_key).strip():
        raise ValidationError("idempotency_key is required.")
    if isinstance(initial_pools, dict):
        entries = [{"readiness_class": cls, "quantity": qty} for cls, qty in initial_pools.items()]
    elif isinstance(initial_pools, list):
        entries = initial_pools
    else:
        raise ValidationError("initial_pools must map readiness classes to quantities.")
    if not entries:
        raise ValidationError("initial_pools cannot be empty.")
    clean_reason = _reason(reason or "Integrated stock intake")
    actor_id, _actor_type = _trusted_actor(actor, "inventory.receive")
    key_base = str(idempotency_key).strip()
    seen_classes: set[str] = set()
    parsed: list[tuple[str, int]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValidationError("Each initial pool must be an object.")
        cls = str(entry.get("readiness_class", ""))
        if cls not in READINESS_VALUE_SET:
            raise ValidationError("Invalid pool readiness class.")
        if cls in seen_classes:
            raise ValidationError("Duplicate readiness class in initial_pools.")
        seen_classes.add(cls)
        parsed.append((cls, _positive_int(entry.get("quantity"), "quantity")))
    cost = int(unit_cost_rial) if unit_cost_rial is not None else None
    pools: list[StockPool] = []
    with transaction.atomic():
        for cls, qty in parsed:
            pool, movement, created = _receive_pool_in_tx(
                product_id=product_id,
                readiness_class=cls,
                quantity=qty,
                batch_ref=batch,
                unit_cost_rial=cost,
                location=location,
                notes=notes,
                reason=clean_reason,
                reference_type="breeding_batch",
                reference_id=str(batch),
                supplier_ref="",
                invoice_ref="",
                actor_id=actor_id,
                idempotency_key=f"intake:{key_base}:{cls}"[:160],
            )
            pools.append(pool)
            if created:
                _audit(
                    action="inventory.stock_pool.received",
                    actor_id=actor_id,
                    target_type="StockPool",
                    target_public_id=pool.pk,
                    reason=clean_reason,
                    metadata={
                        "product_id": str(product_id),
                        "quantity": qty,
                        "readiness_class": cls,
                        "batch_ref": str(batch),
                        "movement_id": str(movement.public_id),
                    },
                )
                _movement_event([movement])
    return pools


def intake_unit(
    *,
    actor: Any = None,
    product_public_id: Any,
    state: str = UNIT_QUARANTINED,
    animal_ref: Any = None,
    serial_ref: str = "",
    batch_ref: Any = None,
    reason: str = "",
    idempotency_key: str | None = None,
    reference_type: str = "",
    reference_id: str = "",
    supplier_ref: str = "",
    invoice_ref: str = "",
    unit_cost_rial: int | None = None,
    notes: str = "",
) -> StockUnit:
    """Create one individually tracked stock unit.

    Retrying with the same animal_ref (or idempotency key) returns the existing
    unit and never creates a duplicate. Inventory does not create biological
    identity records; `animal_ref` is an opaque IndividualAnimal public UUID.
    """
    actor_id, _actor_type = _trusted_actor(actor, "inventory.receive")
    product_id = _uuid(product_public_id, "product_public_id")
    animal = _optional_uuid(animal_ref, "animal_ref")
    serial = (serial_ref or "").strip()[:128]
    if animal is None and not serial:
        raise ValidationError("animal_ref or serial_ref is required for a stock unit.")
    if state not in UNIT_INITIAL_STATES:
        raise ValidationError("Invalid initial stock unit state.")
    clean_reason = _reason(reason or "Unit stock intake")
    if idempotency_key and str(idempotency_key).strip():
        key = f"unit_intake:{_idempotency_suffix(idempotency_key)}"
    elif animal is not None:
        key = f"unit_intake:animal:{animal}"
    else:
        key = f"unit_intake:serial:{product_id}:{serial}"[:160]
    batch = _optional_uuid(batch_ref, "batch_ref")
    cost = int(unit_cost_rial) if unit_cost_rial is not None else None
    if cost is not None and cost < 0:
        raise ValidationError("unit_cost_rial cannot be negative.")
    with transaction.atomic():
        existing_unit = (
            StockUnit.objects.select_for_update().filter(animal_ref=animal).first() if animal else None
        )
        if existing_unit is not None:
            if existing_unit.product_id != product_id:
                raise ConflictError("animal_ref is already assigned to another product.")
            return existing_unit
        existing_move = StockMovement.objects.filter(idempotency_key=key).first()
        if existing_move is not None:
            if existing_move.kind != "intake" or existing_move.unit_id is None:
                raise ConflictError("Idempotency key was used for a different operation.")
            assert existing_move.unit is not None
            return existing_move.unit
        item = _get_or_create_item(product_id, TRACKING_UNIT)
        if serial:
            duplicate = StockUnit.objects.filter(inventory_item=item, serial_ref=serial).exists()
            if duplicate:
                raise ConflictError("serial_ref already exists for this product inventory.")
        unit = StockUnit.objects.create(
            inventory_item=item,
            product_id=item.product_id,
            animal_ref=animal,
            serial_ref=serial,
            batch_ref=batch,
            state=state,
            notes=(notes or "").strip(),
        )
        movement = _movement(
            item=item,
            unit=unit,
            kind="intake",
            quantity=1,
            on_hand_delta=1,
            to_state=state,
            reason=clean_reason,
            reference_type=reference_type,
            reference_id=reference_id,
            actor_id=actor_id,
            idempotency_key=key,
            unit_cost_rial=cost,
            supplier_ref=supplier_ref,
            invoice_ref=invoice_ref,
        )
        _audit(
            action="inventory.stock_unit.received",
            actor_id=actor_id,
            target_type="StockUnit",
            target_public_id=unit.pk,
            reason=clean_reason,
            metadata={
                "product_id": str(product_id),
                "state": state,
                "animal_ref": str(animal) if animal else None,
                "serial_ref": serial,
                "movement_id": str(movement.public_id),
            },
        )
        _movement_event([movement])
    return unit


# ---------------------------------------------------------------------------
# Adjustment, reclassification, loss, reconciliation
# ---------------------------------------------------------------------------


def adjust_pool_stock(
    *,
    actor: Any,
    pool_id: int,
    quantity_delta: int,
    reason: str,
    idempotency_key: str | None = None,
    reference_type: str = "",
    reference_id: str = "",
) -> StockMovement:
    """Manual adjustment of uncommitted, unreserved pool stock with a reason."""
    actor_id = _actor_uuid(actor, "inventory.adjust")
    clean_reason = _reason(reason)
    delta = _signed_int(quantity_delta, "quantity_delta")
    if delta == 0:
        raise ValidationError("quantity_delta cannot be zero.")
    key = f"manual_adjustment:{_idempotency_suffix(idempotency_key)}"
    with transaction.atomic():
        existing = StockMovement.objects.filter(idempotency_key=key).first()
        if existing is not None:
            if existing.kind != "manual_adjustment":
                raise ConflictError("Idempotency key was used for a different operation.")
            return existing
        pool = StockPool.objects.select_for_update().filter(pk=pool_id).first()
        if pool is None:
            raise NotFoundError("Stock pool not found.")
        if pool.readiness_class == READINESS_READY_FOR_SHIPPING:
            raise ConflictError(
                "Committed ready_for_shipping stock cannot be manually adjusted; "
                "reclassify it to ready_for_sale while still committed first."
            )
        if delta < 0:
            available_to_remove = pool.on_hand - pool.reserved - pool.committed
            if -delta > available_to_remove:
                raise ConflictError(
                    "Adjustment cannot remove reserved or committed stock or make on_hand negative."
                )
        elif pool.readiness_class not in (READINESS_READY_FOR_SALE,) and (pool.reserved or pool.committed):
            raise ConflictError("Non-sale pools cannot hold reserved or committed stock.")
        pool.on_hand = pool.on_hand + delta
        pool.save(update_fields=["on_hand", "updated_at"])
        movement = _movement(
            item=pool.inventory_item,
            pool=pool,
            kind="manual_adjustment",
            quantity=abs(delta),
            on_hand_delta=delta,
            reason=clean_reason,
            reference_type=reference_type,
            reference_id=reference_id,
            actor_id=actor_id,
            idempotency_key=key,
        )
        _audit(
            action="inventory.stock.adjusted",
            actor_id=actor_id,
            target_type="StockPool",
            target_public_id=pool.pk,
            reason=clean_reason,
            metadata={
                "delta": delta,
                "on_hand": pool.on_hand,
                "movement_id": str(movement.public_id),
            },
        )
        _movement_event([movement])
    return movement


def record_loss(
    *,
    actor: Any,
    pool_id: int | None = None,
    unit_id: int | None = None,
    quantity: int = 1,
    kind: str = "loss",
    reason: str,
    idempotency_key: str | None = None,
    reference_type: str = "",
    reference_id: str = "",
) -> StockMovement:
    """Record mortality/loss for unreserved, uncommitted stock only.

    Reserved/committed/packed stock is rejected. Resolving those requires the
    future order/payment/livestock loss orchestrator (ODD-31); this service
    never edits order/payment state or creates refunds.
    """
    actor_id = _actor_uuid(actor, "inventory.adjust")
    clean_reason = _reason(reason)
    if kind not in {"mortality", "loss", "damage_to_loss"}:
        raise ValidationError("kind must be mortality, loss, or damage_to_loss.")
    if (pool_id is None) == (unit_id is None):
        raise ValidationError("Provide exactly one of pool_id or unit_id.")
    key = f"{kind}:{_idempotency_suffix(idempotency_key)}"
    with transaction.atomic():
        existing = StockMovement.objects.filter(idempotency_key=key).first()
        if existing is not None:
            if existing.kind != kind:
                raise ConflictError("Idempotency key was used for a different operation.")
            return existing
        if pool_id is not None:
            qty = _positive_int(quantity, "quantity")
            pool = StockPool.objects.select_for_update().filter(pk=pool_id).first()
            if pool is None:
                raise NotFoundError("Stock pool not found.")
            if kind == "damage_to_loss" and pool.readiness_class != READINESS_DAMAGED:
                raise ValidationError("damage_to_loss is only valid from a damaged pool.")
            free = pool.on_hand - pool.reserved - pool.committed
            if qty > free:
                raise ConflictError(
                    "Loss cannot remove reserved or committed stock; resolve the "
                    "order/payment commitment through the future loss orchestrator first."
                )
            pool.on_hand = pool.on_hand - qty
            pool.save(update_fields=["on_hand", "updated_at"])
            movement = _movement(
                item=pool.inventory_item,
                pool=pool,
                kind=kind,
                quantity=qty,
                on_hand_delta=-qty,
                reason=clean_reason,
                reference_type=reference_type,
                reference_id=reference_id,
                actor_id=actor_id,
                idempotency_key=key,
            )
            assert pool.pk is not None
            target_public_id = pool.pk
        else:
            assert unit_id is not None
            unit = StockUnit.objects.select_for_update().filter(pk=unit_id).first()
            if unit is None:
                raise NotFoundError("Stock unit not found.")
            if unit.state in {
                UNIT_RESERVED,
                UNIT_COMMITTED,
                UNIT_PACKED,
                UNIT_DISPATCHED,
                UNIT_DELIVERED,
                UNIT_RETURNED,
            }:
                raise ConflictError(
                    f"Unit in state {unit.state} cannot be removed directly; "
                    "resolve the reservation/commitment/shipment through the future "
                    "loss-resolution orchestrator (ODD-31) first."
                )
            if unit.state not in {
                UNIT_QUARANTINED,
                UNIT_ACCLIMATING,
                UNIT_UNAVAILABLE,
                UNIT_DAMAGED,
                UNIT_AVAILABLE,
            }:
                raise ConflictError(f"Unit in state {unit.state} cannot be recorded as lost.")
            if kind == "damage_to_loss" and unit.state != UNIT_DAMAGED:
                raise ValidationError("damage_to_loss is only valid from a damaged unit.")
            from_state = unit.state
            unit.state = UNIT_LOST
            unit.save(update_fields=["state", "updated_at"])
            movement = _movement(
                item=unit.inventory_item,
                unit=unit,
                kind=kind,
                quantity=1,
                on_hand_delta=-1,
                from_state=from_state,
                to_state=UNIT_LOST,
                reason=clean_reason,
                reference_type=reference_type,
                reference_id=reference_id,
                actor_id=actor_id,
                idempotency_key=key,
            )
            target_public_id = unit.pk
        _audit(
            action="inventory.stock.lost",
            actor_id=actor_id,
            target_type="StockPool" if pool_id is not None else "StockUnit",
            target_public_id=target_public_id,
            reason=clean_reason,
            metadata={"kind": kind, "quantity": movement.quantity, "movement_id": str(movement.public_id)},
        )
        _movement_event([movement])
    return movement


def reclassify_pools(
    *,
    actor: Any,
    source_pool_id: int,
    target_readiness_class: str,
    quantity: int,
    reason: str,
    target_pool_id: int | None = None,
    idempotency_key: str | None = None,
) -> StockPool:
    """Pair-transfer pool stock between homogeneous readiness classes.

    Non-staging transfers move only unreserved/uncommitted stock. Committed
    stock moves only between ready_for_sale and ready_for_shipping; reserved
    stock is never reclassified.
    """
    actor_id = _actor_uuid(actor, "inventory.adjust")
    clean_reason = _reason(reason)
    qty = _positive_int(quantity, "quantity")
    if target_readiness_class not in READINESS_VALUE_SET:
        raise ValidationError("Invalid target readiness class.")
    key_base = f"reclassify:{_idempotency_suffix(idempotency_key)}"
    with transaction.atomic():
        existing = StockMovement.objects.filter(idempotency_key=f"{key_base}:out").first()
        if existing is not None:
            if existing.kind not in {"reclassify", "damage"} or existing.to_pool_id is None:
                raise ConflictError("Idempotency key was used for a different operation.")
            return StockPool.objects.get(pk=existing.to_pool_id)
        source = StockPool.objects.select_for_update().filter(pk=source_pool_id).first()
        if source is None:
            raise NotFoundError("Source stock pool not found.")
        if source.readiness_class == target_readiness_class:
            raise ValidationError("Source and target readiness classes must differ.")
        staging_transfer = (
            source.readiness_class == READINESS_READY_FOR_SHIPPING
            or target_readiness_class == READINESS_READY_FOR_SHIPPING
        )
        if staging_transfer:
            pair = {source.readiness_class, target_readiness_class}
            if pair != {READINESS_READY_FOR_SALE, READINESS_READY_FOR_SHIPPING}:
                raise ValidationError(
                    "Committed staging transfers are only allowed between ready_for_sale "
                    "and ready_for_shipping."
                )
            if qty > source.committed:
                raise ConflictError("Only committed stock may be moved into or out of staging.")
        else:
            if source.readiness_class == READINESS_READY_FOR_SHIPPING:
                raise ConflictError("Committed shipping staging stock must move to ready_for_sale.")
            free = source.on_hand - source.reserved - source.committed
            if qty > free:
                raise ConflictError(
                    "Reserved or committed stock cannot be reclassified; only unreserved, "
                    "uncommitted stock is movable."
                )
            if target_readiness_class in {
                READINESS_READY_FOR_SALE,
                READINESS_IN_QUARANTINE,
                READINESS_ACCLIMATING,
                READINESS_TEMPORARILY_UNAVAILABLE,
                READINESS_DAMAGED,
            }:
                pass
        target: StockPool | None = None
        if target_pool_id is not None:
            target = StockPool.objects.select_for_update().filter(pk=target_pool_id).first()
            if target is None:
                raise NotFoundError("Target stock pool not found.")
            if target.inventory_item_id != source.inventory_item_id:
                raise ValidationError("Target pool must belong to the same inventory item.")
            if target.readiness_class != target_readiness_class:
                raise ValidationError("Target pool readiness class does not match.")
        else:
            target = (
                StockPool.objects.select_for_update()
                .filter(
                    inventory_item=source.inventory_item,
                    readiness_class=target_readiness_class,
                    batch_ref=source.batch_ref,
                )
                .first()
            )
            if target is None:
                target = _new_pool(
                    item=source.inventory_item,
                    readiness_class=target_readiness_class,
                    batch_ref=source.batch_ref,
                    unit_cost_rial=source.unit_cost_rial,
                    location=source.location,
                    notes="",
                )
        if target.pk == source.pk:
            raise ValidationError("Source and target pools must differ.")
        if (
            not staging_transfer
            and target.readiness_class
            in {
                READINESS_READY_FOR_SALE,
                READINESS_IN_QUARANTINE,
                READINESS_ACCLIMATING,
                READINESS_TEMPORARILY_UNAVAILABLE,
                READINESS_DAMAGED,
            }
            and (target.reserved or target.committed)
            and target.readiness_class not in (READINESS_READY_FOR_SALE,)
        ):
            raise ConflictError("Target non-sale pool cannot hold reserved/committed stock.")
        transfer_uuid = uuid.uuid4()
        movement_kind = "damage" if target_readiness_class == READINESS_DAMAGED else "reclassify"
        reservations_to_move: list[StockReservation] = []
        if staging_transfer:
            move_left = qty
            source_commitments = list(
                StockReservation.objects.select_for_update(of=("self",))
                .filter(
                    pool=source,
                    status__in=[RESERVATION_COMMITTED, RESERVATION_PARTIALLY_DISPATCHED],
                )
                .order_by("id")
            )
            for reservation in source_commitments:
                remaining_commit = reservation.committed_quantity - reservation.dispatched_quantity
                if remaining_commit <= 0:
                    continue
                if remaining_commit > move_left:
                    raise ConflictError("Staging transfer must move complete committed allocations.")
                reservations_to_move.append(reservation)
                move_left -= remaining_commit
                if move_left == 0:
                    break
            if move_left != 0:
                raise ConflictError(
                    "Staging transfer quantity does not match committed allocations on the source pool."
                )
            source.on_hand -= qty
            source.committed -= qty
            target.on_hand += qty
            target.committed += qty
            committed_delta = qty
        else:
            source.on_hand -= qty
            target.on_hand += qty
            committed_delta = 0
        source.save(update_fields=["on_hand", "committed", "updated_at"])
        target.save(update_fields=["on_hand", "committed", "updated_at"])
        for reservation in reservations_to_move:
            reservation.pool = target
            reservation.save(update_fields=["pool", "updated_at"])
        out_movement = _movement(
            item=source.inventory_item,
            pool=source,
            kind=movement_kind,
            quantity=qty,
            on_hand_delta=-qty,
            committed_delta=-committed_delta,
            from_pool=source,
            to_pool=target,
            transfer_uuid=transfer_uuid,
            reason=clean_reason,
            actor_id=actor_id,
            idempotency_key=f"{key_base}:out",
        )
        in_movement = _movement(
            item=target.inventory_item,
            pool=target,
            kind=movement_kind,
            quantity=qty,
            on_hand_delta=qty,
            committed_delta=committed_delta,
            from_pool=source,
            to_pool=target,
            transfer_uuid=transfer_uuid,
            reason=clean_reason,
            actor_id=actor_id,
            idempotency_key=f"{key_base}:in",
        )
        _audit(
            action="inventory.stock.reclassified",
            actor_id=actor_id,
            target_type="StockPool",
            target_public_id=target.pk,
            reason=clean_reason,
            metadata={
                "source_pool_id": source.pk,
                "target_pool_id": target.pk,
                "quantity": qty,
                "from_readiness": source.readiness_class,
                "to_readiness": target.readiness_class,
                "transfer_uuid": str(transfer_uuid),
            },
        )
        _movement_event([out_movement, in_movement])
    return target


def reclassify_unit(
    *,
    actor: Any,
    unit_id: int,
    target_state: str,
    reason: str,
    idempotency_key: str | None = None,
) -> StockUnit:
    """Explicit safe unit state transition for unreserved available/readiness states."""
    actor_id = _actor_uuid(actor, "inventory.adjust")
    clean_reason = _reason(reason)
    allowed: dict[str, set[str]] = {
        UNIT_QUARANTINED: {UNIT_ACCLIMATING, READINESS_DAMAGED},
        UNIT_ACCLIMATING: {UNIT_AVAILABLE, UNIT_QUARANTINED, UNIT_DAMAGED},
        UNIT_UNAVAILABLE: {UNIT_AVAILABLE, UNIT_DAMAGED},
        UNIT_AVAILABLE: {UNIT_DAMAGED},
        UNIT_DAMAGED: set(),
    }
    if target_state == UNIT_RETURNED:
        raise ConflictError(
            "Returned-unit physical presence semantics are unresolved (ODD-30); "
            "customer return transitions are blocked until that decision is recorded."
        )
    key = f"unit_reclassify:{_idempotency_suffix(idempotency_key)}"
    with transaction.atomic():
        existing = StockMovement.objects.filter(idempotency_key=key).first()
        if existing is not None:
            if existing.kind not in {"reclassify", "damage"} or existing.unit_id is None:
                raise ConflictError("Idempotency key was used for a different operation.")
            assert existing.unit is not None
            return existing.unit
        unit = StockUnit.objects.select_for_update().filter(pk=unit_id).first()
        if unit is None:
            raise NotFoundError("Stock unit not found.")
        if target_state not in allowed.get(unit.state, set()):
            raise ConflictError(
                f"Unit transition {unit.state} -> {target_state} is not an approved "
                "unreserved reclassification."
            )
        from_state = unit.state
        unit.state = target_state
        unit.save(update_fields=["state", "updated_at"])
        kind = "damage" if target_state == UNIT_DAMAGED else "reclassify"
        movement = _movement(
            item=unit.inventory_item,
            unit=unit,
            kind=kind,
            quantity=1,
            from_state=from_state,
            to_state=target_state,
            reason=clean_reason,
            actor_id=actor_id,
            idempotency_key=key,
        )
        _audit(
            action="inventory.stock_unit.reclassified",
            actor_id=actor_id,
            target_type="StockUnit",
            target_public_id=unit.pk,
            reason=clean_reason,
            metadata={
                "from_state": from_state,
                "to_state": target_state,
                "movement_id": str(movement.public_id),
            },
        )
        _movement_event([movement])
    return unit


def record_pool_reconciliation(
    *,
    actor: Any,
    pool_id: int,
    counted_quantity: int,
    reason: str,
    idempotency_key: str | None = None,
) -> StockReconciliation:
    """Record a physical count and apply the difference as a new movement."""
    actor_id = _actor_uuid(actor, "inventory.adjust")
    clean_reason = _reason(reason)
    counted = int(counted_quantity)
    if isinstance(counted_quantity, bool) or counted < 0:
        raise ValidationError("counted_quantity must be a non-negative integer.")
    key = f"reconciliation:{_idempotency_suffix(idempotency_key)}"
    with transaction.atomic():
        existing = StockReconciliation.objects.filter(idempotency_key=key).first()
        if existing is not None:
            return existing
        pool = StockPool.objects.select_for_update().filter(pk=pool_id).first()
        if pool is None:
            raise NotFoundError("Stock pool not found.")
        recorded = pool.on_hand
        difference = counted - recorded
        if difference < 0:
            free = pool.on_hand - pool.reserved - pool.committed
            if -difference > free:
                raise ConflictError("Reconciliation loss cannot remove reserved or committed stock.")
            if pool.readiness_class == READINESS_READY_FOR_SHIPPING and difference != 0:
                raise ConflictError("ready_for_shipping stock cannot be adjusted by reconciliation.")
        elif difference > 0 and pool.readiness_class == READINESS_READY_FOR_SHIPPING:
            raise ConflictError("ready_for_shipping stock cannot be adjusted by reconciliation.")
        reconciliation = StockReconciliation.objects.create(
            inventory_item=pool.inventory_item,
            pool=pool,
            counted_quantity=counted,
            recorded_quantity=recorded,
            difference=difference,
            reason=clean_reason,
            actor_id=actor_id,
            idempotency_key=key,
        )
        if difference != 0:
            pool.on_hand += difference
            pool.save(update_fields=["on_hand", "updated_at"])
            kind = "reconciliation_gain" if difference > 0 else "reconciliation_loss"
            movement = _movement(
                item=pool.inventory_item,
                pool=pool,
                kind=kind,
                quantity=abs(difference),
                on_hand_delta=difference,
                reason=clean_reason,
                reference_type="StockReconciliation",
                reference_id=str(reconciliation.pk),
                actor_id=actor_id,
                idempotency_key=f"{key}:movement",
            )
            _movement_event([movement])
        _audit(
            action="inventory.reconciliation.recorded",
            actor_id=actor_id,
            target_type="StockReconciliation",
            target_public_id=reconciliation.pk,
            reason=clean_reason,
            metadata={
                "pool_id": pool.pk,
                "recorded": recorded,
                "counted": counted,
                "difference": difference,
            },
        )
    return reconciliation


# ---------------------------------------------------------------------------
# Reservations
# ---------------------------------------------------------------------------


def reserve_stock(
    *,
    actor: Any = None,
    submission_key: Any,
    lines: list[dict[str, Any]],
    order_ref: Any = None,
    expires_at: datetime | None = None,
    reason: str = "",
) -> StockReservationGroup:
    """Atomically reserve stock for one checkout submission.

    Same submission_key + identical semantic request returns the original group.
    Same submission_key + different request raises ConflictError. Only
    ready_for_sale pools and units in state=available are eligible.
    """
    actor_id, _actor_type = _trusted_actor(actor, "inventory.reserve")
    submission = _uuid(submission_key, "submission_key")
    order_uuid = _optional_uuid(order_ref, "order_ref")
    normalized = _normalize_lines(lines)
    fingerprint = _group_fingerprint(order_uuid, normalized)
    now = timezone.now()
    expiry = expires_at or (now + _ttl())
    if expiry <= now:
        raise ValidationError("expires_at must be in the future.")
    with transaction.atomic():
        _lock_submission(submission)
        existing = StockReservationGroup.objects.select_for_update().filter(submission_key=submission).first()
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError("submission_key already exists with a different reservation request.")
            return existing
        items: dict[uuid.UUID, InventoryItem] = {}
        for line in normalized:
            product_id = line["product_id"]
            item = _item_for_product(product_id)
            if item is None:
                raise ConflictError(f"No stock is available for product {product_id}.")
            if line["unit_id"] is not None and item.tracking_mode != TRACKING_UNIT:
                raise ValidationError("unit_id is only valid for unit-tracked products.")
            if line["pool_id"] is not None and item.tracking_mode != TRACKING_POOL:
                raise ValidationError("pool_id is only valid for pool-tracked products.")
            if line["unit_id"] is None and line["pool_id"] is None and item.tracking_mode != TRACKING_POOL:
                raise ValidationError(
                    "Unit-tracked products require explicit unit selection (allocation order "
                    "for automatic unit selection is not approved)."
                )
            items[product_id] = item
        _lock_rows_for_items({item.pk for item in items.values()})

        planned: list[tuple[dict[str, Any], str, StockPool | StockUnit, int]] = []
        planned_units: set[int] = set()
        planned_pool_reserved: dict[int, int] = {}
        planned_unit_source: set[int] = set()
        for line in normalized:
            product_id = line["product_id"]
            item = items[product_id]
            remaining = line["quantity"]
            if item.tracking_mode == TRACKING_UNIT:
                unit = (
                    StockUnit.objects.select_for_update()
                    .filter(pk=line["unit_id"], inventory_item=item)
                    .first()
                )
                if unit is None:
                    raise ConflictError("Requested stock unit does not exist for this product.")
                if line["quantity"] != 1:
                    raise ValidationError("Unit-tracked line quantity must be 1.")
                if unit.pk in planned_units or unit.state != UNIT_AVAILABLE:
                    raise ConflictError("Stock unit is not available for reservation.")
                planned_units.add(unit.pk)
                planned_unit_source.add(unit.pk)
                planned.append((line, TRACKING_UNIT, unit, 1))
                continue
            candidates: list[StockPool]
            if line["pool_id"] is not None:
                pool = (
                    StockPool.objects.select_for_update()
                    .filter(pk=line["pool_id"], inventory_item=item)
                    .first()
                )
                if pool is None:
                    raise ConflictError("Requested stock pool does not exist for this product.")
                candidates = [pool]
            else:
                candidates = list(
                    StockPool.objects.select_for_update()
                    .filter(inventory_item=item, readiness_class=READINESS_READY_FOR_SALE)
                    .order_by("id")
                )
            for pool in candidates:
                if remaining <= 0:
                    break
                if pool.readiness_class != READINESS_READY_FOR_SALE:
                    raise ConflictError("Only ready_for_sale pools can be reserved.")
                already = planned_pool_reserved.get(pool.pk, 0)
                available = max(pool.on_hand - pool.reserved - pool.committed - already, 0)
                if available <= 0:
                    continue
                take = min(available, remaining)
                planned.append((line, TRACKING_POOL, pool, take))
                planned_pool_reserved[pool.pk] = already + take
                remaining -= take
            if remaining > 0:
                raise ConflictError(
                    f"Insufficient ready_for_sale stock for product {product_id} (short by {remaining})."
                )

        group = StockReservationGroup.objects.create(
            submission_key=submission,
            request_fingerprint=fingerprint,
            order_ref=order_uuid,
            status=RESERVATION_ACTIVE,
            expires_at=expiry,
        )
        movements: list[StockMovement] = []
        for line, _shape, source, take in planned:
            item = items[line["product_id"]]
            reservation = StockReservation.objects.create(
                group=group,
                inventory_item=item,
                pool=source if isinstance(source, StockPool) else None,
                unit=source if isinstance(source, StockUnit) else None,
                order_line_ref=line["order_line_ref"],
                quantity=take,
                committed_quantity=0,
                dispatched_quantity=0,
                status=RESERVATION_ACTIVE,
                expires_at=expiry,
            )
            if isinstance(source, StockPool):
                pool = source
                pool.reserved += take
                pool.save(update_fields=["reserved", "updated_at"])
                movement = _movement(
                    item=item,
                    pool=pool,
                    kind="reservation",
                    quantity=take,
                    reserved_delta=take,
                    reservation=reservation,
                    order_ref=order_uuid,
                    reason=reason.strip() or f"Reservation for submission {submission}",
                    actor_id=actor_id,
                    idempotency_key=f"reservation:{group.public_id}:{reservation.pk}",
                )
            else:
                assert isinstance(source, StockUnit)
                unit = source
                from_state = unit.state
                unit.state = UNIT_RESERVED
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=item,
                    unit=unit,
                    kind="reservation",
                    quantity=1,
                    reserved_delta=1,
                    from_state=from_state,
                    to_state=UNIT_RESERVED,
                    reservation=reservation,
                    order_ref=order_uuid,
                    reason=reason.strip() or f"Reservation for submission {submission}",
                    actor_id=actor_id,
                    idempotency_key=f"reservation:{group.public_id}:{reservation.pk}",
                )
            movements.append(movement)
        _audit(
            action="inventory.reservation.created",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=group.public_id,
            reason=reason.strip(),
            metadata={
                "submission_key": str(submission),
                "order_ref": str(order_uuid) if order_uuid else None,
                "allocations": len(movements),
            },
        )
        _event(
            "inventory.reservation_group_created",
            aggregate_type="StockReservationGroup",
            aggregate_id=group.public_id,
            payload={
                "reservation_group_id": str(group.public_id),
                "order_ref": str(order_uuid) if order_uuid else None,
                "allocation_count": len(movements),
                "movement_ids": [str(m.public_id) for m in movements],
            },
        )
    return group


def _find_group_for_update(
    *,
    order_ref: uuid.UUID | None,
    group_public_id: uuid.UUID | None,
) -> StockReservationGroup:
    if group_public_id is not None:
        group = StockReservationGroup.objects.select_for_update().filter(public_id=group_public_id).first()
        if group is None:
            raise NotFoundError("Reservation group not found.")
        return group
    if order_ref is None:
        raise ValidationError("order_ref or group_public_id is required.")
    active = (
        StockReservationGroup.objects.select_for_update()
        .filter(order_ref=order_ref, status=RESERVATION_ACTIVE)
        .order_by("-created_at", "-id")
        .first()
    )
    if active is not None:
        return active
    latest = (
        StockReservationGroup.objects.select_for_update()
        .filter(order_ref=order_ref)
        .order_by("-created_at", "-id")
        .first()
    )
    if latest is None:
        raise NotFoundError("No reservation group exists for this order_ref.")
    return latest


def protect_reservation(
    order_ref: Any,
    *,
    now: datetime | None = None,
) -> str:
    """Payment contract: locally defer expiry for an unresolved attempt."""
    order_uuid = _uuid(order_ref, "order_ref")
    with transaction.atomic():
        group = (
            StockReservationGroup.objects.select_for_update()
            .filter(order_ref=order_uuid, status=RESERVATION_ACTIVE)
            .order_by("-created_at", "-id")
            .first()
        )
        if group is None:
            latest = (
                StockReservationGroup.objects.select_for_update()
                .filter(order_ref=order_uuid)
                .order_by("-created_at", "-id")
                .first()
            )
            if latest is not None and latest.status in {RESERVATION_RELEASED, RESERVATION_EXPIRED}:
                return "expired"
            return "missing"
        if group.payment_hold_reason == HOLD_CAPTURED:
            return "captured"
        hold_until = min(
            group.expires_at + _grace(),
            group.created_at + _max_hold(),
        )
        if group.payment_hold_until is not None:
            hold_until = max(hold_until, group.payment_hold_until)
        group.payment_hold_reason = HOLD_UNRESOLVED
        group.payment_hold_until = hold_until
        group.save(update_fields=["payment_hold_reason", "payment_hold_until", "updated_at"])
    return "protected"


def mark_captured(order_ref: Any) -> str:
    """Payment contract: captured payment awaiting commitment never expires."""
    order_uuid = _uuid(order_ref, "order_ref")
    with transaction.atomic():
        group = (
            StockReservationGroup.objects.select_for_update()
            .filter(order_ref=order_uuid, status=RESERVATION_ACTIVE)
            .order_by("-created_at", "-id")
            .first()
        )
        if group is None:
            return "missing"
        group.payment_hold_reason = HOLD_CAPTURED
        group.payment_hold_until = None
        group.save(update_fields=["payment_hold_reason", "payment_hold_until", "updated_at"])
    return "captured"


def commit_reservation(
    *,
    actor: Any = None,
    order_ref: Any = None,
    group_public_id: Any = None,
    reason: str = "",
) -> StockReservationGroup:
    """Convert reserved stock into committed stock without changing physical on_hand."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.commit")
    order_uuid = _optional_uuid(order_ref, "order_ref")
    group_uuid = _optional_uuid(group_public_id, "group_public_id")
    with transaction.atomic():
        group = _find_group_for_update(order_ref=order_uuid, group_public_id=group_uuid)
        if group.status in {
            RESERVATION_COMMITTED,
            RESERVATION_PARTIALLY_DISPATCHED,
            RESERVATION_DISPATCHED,
        }:
            return group
        if group.status in {RESERVATION_RELEASED, RESERVATION_EXPIRED}:
            raise ConflictError(
                f"Reservation group is {group.status}; it can never be reactivated or committed."
            )
        reservations = _lock_group_stock(group)
        if not reservations:
            raise ConflictError("Reservation group has no allocations.")
        for reservation in reservations:
            if reservation.status != RESERVATION_ACTIVE:
                raise ConflictError("Reservation is not active and cannot be committed.")
            if reservation.pool_id:
                pool = reservation.pool
                assert pool is not None
                if (
                    pool.readiness_class
                    not in (
                        READINESS_READY_FOR_SALE,
                        READINESS_READY_FOR_SHIPPING,
                    )
                    or pool.reserved < reservation.quantity
                ):
                    raise ConflictError("Reserved stock is no longer available to commit.")
            else:
                assert reservation.unit is not None
                if reservation.unit.state != UNIT_RESERVED:
                    raise ConflictError("Reserved stock unit is no longer in reserved state.")
        movements: list[StockMovement] = []
        for reservation in reservations:
            qty = reservation.quantity
            if reservation.pool_id:
                pool = reservation.pool
                assert pool is not None
                pool.reserved -= qty
                pool.committed += qty
                pool.save(update_fields=["reserved", "committed", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    pool=pool,
                    kind="commitment",
                    quantity=qty,
                    reserved_delta=-qty,
                    committed_delta=qty,
                    reservation=reservation,
                    order_ref=group.order_ref,
                    reason=reason.strip() or "Order stock commitment",
                    actor_id=actor_id,
                    idempotency_key=f"commitment:{reservation.pk}",
                )
            else:
                unit = reservation.unit
                assert unit is not None
                from_state = unit.state
                unit.state = UNIT_COMMITTED
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    unit=unit,
                    kind="commitment",
                    quantity=1,
                    reserved_delta=-1,
                    committed_delta=1,
                    from_state=from_state,
                    to_state=UNIT_COMMITTED,
                    reservation=reservation,
                    order_ref=group.order_ref,
                    reason=reason.strip() or "Order stock commitment",
                    actor_id=actor_id,
                    idempotency_key=f"commitment:{reservation.pk}",
                )
            reservation.committed_quantity = qty
            reservation.status = RESERVATION_COMMITTED
            reservation.save(update_fields=["committed_quantity", "status", "updated_at"])
            movements.append(movement)
        group.status = RESERVATION_COMMITTED
        group.save(update_fields=["status", "updated_at"])
        _audit(
            action="inventory.reservation.committed",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=group.public_id,
            reason=reason.strip(),
            metadata={
                "order_ref": str(group.order_ref) if group.order_ref else None,
                "movement_ids": [str(m.public_id) for m in movements],
            },
        )
        _event(
            "inventory.stock_committed",
            aggregate_type="StockReservationGroup",
            aggregate_id=group.public_id,
            payload={
                "reservation_group_id": str(group.public_id),
                "order_ref": str(group.order_ref) if group.order_ref else None,
                "movement_ids": [str(m.public_id) for m in movements],
            },
        )
    return group


def release_reservation(
    *,
    actor: Any = None,
    order_ref: Any = None,
    group_public_id: Any = None,
    reason: str,
) -> StockReservationGroup:
    """Release an active reservation group back to available stock."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.commit")
    clean_reason = _reason(reason)
    order_uuid = _optional_uuid(order_ref, "order_ref")
    group_uuid = _optional_uuid(group_public_id, "group_public_id")
    with transaction.atomic():
        group = _find_group_for_update(order_ref=order_uuid, group_public_id=group_uuid)
        if group.status == RESERVATION_RELEASED:
            return group
        if group.status != RESERVATION_ACTIVE:
            raise ConflictError(
                f"Reservation group is {group.status}; only active groups can be released this way."
            )
        reservations = _lock_group_stock(group)
        movements: list[StockMovement] = []
        for reservation in reservations:
            if reservation.status != RESERVATION_ACTIVE:
                raise ConflictError("Reservation is not active and cannot be released.")
            qty = reservation.quantity
            if reservation.pool_id:
                pool = reservation.pool
                assert pool is not None
                if pool.reserved < qty:
                    raise ConflictError("Reserved pool quantity is inconsistent.")
                pool.reserved -= qty
                pool.save(update_fields=["reserved", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    pool=pool,
                    kind="reservation_release",
                    quantity=qty,
                    reserved_delta=-qty,
                    reservation=reservation,
                    order_ref=group.order_ref,
                    reason=clean_reason,
                    actor_id=actor_id,
                    idempotency_key=f"reservation_release:{reservation.pk}",
                )
            else:
                unit = reservation.unit
                assert unit is not None
                if unit.state != UNIT_RESERVED:
                    raise ConflictError("Reserved stock unit is not in reserved state.")
                from_state = unit.state
                unit.state = UNIT_AVAILABLE
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    unit=unit,
                    kind="reservation_release",
                    quantity=1,
                    reserved_delta=-1,
                    from_state=from_state,
                    to_state=UNIT_AVAILABLE,
                    reservation=reservation,
                    order_ref=group.order_ref,
                    reason=clean_reason,
                    actor_id=actor_id,
                    idempotency_key=f"reservation_release:{reservation.pk}",
                )
            reservation.status = RESERVATION_RELEASED
            reservation.save(update_fields=["status", "updated_at"])
            movements.append(movement)
        group.status = RESERVATION_RELEASED
        group.save(update_fields=["status", "updated_at"])
        _audit(
            action="inventory.reservation.released",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=group.public_id,
            reason=clean_reason,
            metadata={"movement_ids": [str(m.public_id) for m in movements]},
        )
        _movement_event(movements, group=group, order_ref=group.order_ref)
    return group


def release_commitment(
    *,
    actor: Any = None,
    order_ref: Any = None,
    group_public_id: Any = None,
    reason: str,
) -> StockReservationGroup:
    """Release committed stock before packing/dispatch after a recorded decision."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.commit")
    clean_reason = _reason(reason)
    order_uuid = _optional_uuid(order_ref, "order_ref")
    group_uuid = _optional_uuid(group_public_id, "group_public_id")
    with transaction.atomic():
        group = _find_group_for_update(order_ref=order_uuid, group_public_id=group_uuid)
        if group.status == RESERVATION_RELEASED:
            return group
        if group.status in {RESERVATION_PARTIALLY_DISPATCHED, RESERVATION_DISPATCHED}:
            raise ConflictError("Committed stock cannot be released after dispatch.")
        if group.status != RESERVATION_COMMITTED:
            raise ConflictError(
                f"Reservation group is {group.status}; release_commitment requires committed stock."
            )
        reservations = _lock_group_stock(group)
        for reservation in reservations:
            if reservation.status != RESERVATION_COMMITTED:
                raise ConflictError("Reservation is not committed.")
            if reservation.pool_id:
                assert reservation.pool is not None
                if reservation.pool.readiness_class != READINESS_READY_FOR_SALE:
                    raise ConflictError(
                        "Staged ready_for_shipping committed stock must first be reclassified "
                        "to ready_for_sale while still committed."
                    )
                if reservation.pool.committed < reservation.quantity:
                    raise ConflictError("Committed pool quantity is inconsistent.")
            else:
                assert reservation.unit is not None
                if reservation.unit.state != UNIT_COMMITTED:
                    raise ConflictError("Only committed, unpacked units can release their commitment.")
            packed = StockMovement.objects.filter(reservation=reservation, kind="packing").exists()
            if packed:
                raise ConflictError("Packed stock cannot release its commitment.")
        movements: list[StockMovement] = []
        for reservation in reservations:
            qty = reservation.quantity
            if reservation.pool_id:
                pool = reservation.pool
                assert pool is not None
                pool.committed -= qty
                pool.save(update_fields=["committed", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    pool=pool,
                    kind="commit_release",
                    quantity=qty,
                    committed_delta=-qty,
                    reservation=reservation,
                    order_ref=group.order_ref,
                    reason=clean_reason,
                    actor_id=actor_id,
                    idempotency_key=f"commit_release:{reservation.pk}",
                )
            else:
                unit = reservation.unit
                assert unit is not None
                from_state = unit.state
                unit.state = UNIT_AVAILABLE
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    unit=unit,
                    kind="commit_release",
                    quantity=1,
                    committed_delta=-1,
                    from_state=from_state,
                    to_state=UNIT_AVAILABLE,
                    reservation=reservation,
                    order_ref=group.order_ref,
                    reason=clean_reason,
                    actor_id=actor_id,
                    idempotency_key=f"commit_release:{reservation.pk}",
                )
            reservation.committed_quantity = 0
            reservation.status = RESERVATION_RELEASED
            reservation.save(update_fields=["committed_quantity", "status", "updated_at"])
            movements.append(movement)
        group.status = RESERVATION_RELEASED
        group.save(update_fields=["status", "updated_at"])
        _audit(
            action="inventory.commitment.released",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=group.public_id,
            reason=clean_reason,
            metadata={"movement_ids": [str(m.public_id) for m in movements]},
        )
        _movement_event(movements, group=group, order_ref=group.order_ref)
    return group


def expire_due_reservations(
    *,
    now: datetime | None = None,
    limit: int | None = None,
) -> dict[str, int]:
    """Expire due active groups in bounded, skip-locked batches (ADR-010 §7)."""
    current = now or timezone.now()
    batch_size = limit or 100
    if batch_size < 1:
        raise ValueError("limit must be >= 1")
    expired_groups = 0
    expired_rows = 0
    with transaction.atomic():
        due_ids = list(
            StockReservationGroup.objects.select_for_update(skip_locked=True)
            .filter(status=RESERVATION_ACTIVE, expires_at__lte=current)
            .order_by("id")
            .values_list("id", flat=True)[:batch_size]
        )
        for group in StockReservationGroup.objects.select_for_update().filter(pk__in=due_ids).order_by("id"):
            if group.status != RESERVATION_ACTIVE:
                continue
            if group.payment_hold_reason == HOLD_CAPTURED:
                continue
            if group.payment_hold_reason == HOLD_UNRESOLVED and (
                group.payment_hold_until is None or group.payment_hold_until > current
            ):
                continue
            if group.expires_at > current:
                continue
            reservations = _lock_group_stock(group)
            movements: list[StockMovement] = []
            all_active = all(r.status == RESERVATION_ACTIVE for r in reservations)
            if not reservations or not all_active:
                continue
            for reservation in reservations:
                qty = reservation.quantity
                if reservation.pool_id:
                    pool = reservation.pool
                    assert pool is not None
                    if pool.reserved < qty:
                        raise ConflictError("Reserved pool quantity is inconsistent during expiry.")
                    pool.reserved -= qty
                    pool.save(update_fields=["reserved", "updated_at"])
                    movement = _movement(
                        item=reservation.inventory_item,
                        pool=pool,
                        kind="reservation_expire",
                        quantity=qty,
                        reserved_delta=-qty,
                        reservation=reservation,
                        order_ref=group.order_ref,
                        reason="Reservation expired",
                        idempotency_key=f"reservation_expire:{reservation.pk}",
                    )
                else:
                    unit = reservation.unit
                    assert unit is not None
                    if unit.state != UNIT_RESERVED:
                        raise ConflictError("Reserved stock unit is not reserved during expiry.")
                    from_state = unit.state
                    unit.state = UNIT_AVAILABLE
                    unit.save(update_fields=["state", "updated_at"])
                    movement = _movement(
                        item=reservation.inventory_item,
                        unit=unit,
                        kind="reservation_expire",
                        quantity=1,
                        reserved_delta=-1,
                        from_state=from_state,
                        to_state=UNIT_AVAILABLE,
                        reservation=reservation,
                        order_ref=group.order_ref,
                        reason="Reservation expired",
                        idempotency_key=f"reservation_expire:{reservation.pk}",
                    )
                reservation.status = RESERVATION_EXPIRED
                reservation.save(update_fields=["status", "updated_at"])
                movements.append(movement)
            group.status = RESERVATION_EXPIRED
            group.save(update_fields=["status", "updated_at"])
            _event(
                "inventory.reservation_expired",
                aggregate_type="StockReservationGroup",
                aggregate_id=group.public_id,
                payload={
                    "reservation_group_id": str(group.public_id),
                    "order_ref": str(group.order_ref) if group.order_ref else None,
                    "movement_ids": [str(m.public_id) for m in movements],
                },
            )
            expired_groups += 1
            expired_rows += len(movements)
    return {"expired_groups": expired_groups, "expired_allocations": expired_rows}


# ---------------------------------------------------------------------------
# Packing, dispatch, delivery
# ---------------------------------------------------------------------------


def pack_order_lines(
    *,
    actor: Any = None,
    order_ref: Any,
    shipment_ref: Any,
    lines: list[dict[str, Any]],
    reason: str = "",
) -> dict[str, Any]:
    """Record packing with zero bucket deltas; units become committed->packed."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.dispatch")
    order_uuid = _uuid(order_ref, "order_ref")
    shipment_uuid = _uuid(shipment_ref, "shipment_ref")
    normalized = _normalize_dispatch_lines(lines)
    with transaction.atomic():
        group = (
            StockReservationGroup.objects.select_for_update()
            .filter(
                order_ref=order_uuid, status__in=[RESERVATION_COMMITTED, RESERVATION_PARTIALLY_DISPATCHED]
            )
            .order_by("-created_at", "-id")
            .first()
        )
        if group is None:
            raise ConflictError("No committed reservation group exists for this order_ref.")
        reservations = _lock_group_stock(group)
        by_line: dict[uuid.UUID, list[StockReservation]] = {}
        for reservation in reservations:
            if reservation.status in {RESERVATION_COMMITTED, RESERVATION_PARTIALLY_DISPATCHED}:
                by_line.setdefault(reservation.order_line_ref, []).append(reservation)
        planned: list[tuple[StockReservation, int]] = []
        for line in normalized:
            remaining = line["quantity"]
            for reservation in by_line.get(line["order_line_ref"], []):
                if remaining <= 0:
                    break
                if reservation.pool_id:
                    assert reservation.pool is not None
                    if reservation.pool.readiness_class != READINESS_READY_FOR_SHIPPING:
                        raise ConflictError(
                            "Committed pool stock must be reclassified to ready_for_shipping before packing."
                        )
                else:
                    assert reservation.unit is not None
                    if reservation.unit.state != UNIT_COMMITTED:
                        raise ConflictError("Unit must be in committed state before packing.")
                already_packed_shipment = StockMovement.objects.filter(
                    reservation=reservation, shipment_ref=shipment_uuid, kind="packing"
                ).exists()
                if already_packed_shipment:
                    continue
                packed_qty = (
                    StockMovement.objects.filter(reservation=reservation, kind="packing").aggregate(
                        total=Sum("quantity")
                    )["total"]
                    or 0
                )
                packable = reservation.committed_quantity - reservation.dispatched_quantity - packed_qty
                if packable <= 0:
                    continue
                take = min(packable, remaining)
                if reservation.unit_id and take != 1:
                    raise ValidationError("Unit reservation packing quantity must be 1.")
                planned.append((reservation, take))
                remaining -= take
            if remaining > 0:
                raise ConflictError(f"Insufficient committed quantity to pack line {line['order_line_ref']}.")
        if not planned:
            # Duplicate pack of the same shipment is a safe no-op.
            existing = list(
                StockMovement.objects.filter(order_ref=order_uuid, shipment_ref=shipment_uuid, kind="packing")
            )
            if existing:
                return {"packed": 0, "movement_ids": [str(m.public_id) for m in existing]}
            raise ConflictError("Nothing is available to pack for this shipment.")
        movements: list[StockMovement] = []
        for reservation, take in planned:
            if reservation.unit_id:
                unit = reservation.unit
                assert unit is not None
                if unit.state != UNIT_COMMITTED:
                    raise ConflictError("Unit is not committed.")
                unit.state = UNIT_PACKED
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    unit=unit,
                    kind="packing",
                    quantity=1,
                    from_state=UNIT_COMMITTED,
                    to_state=UNIT_PACKED,
                    reservation=reservation,
                    order_ref=order_uuid,
                    shipment_ref=shipment_uuid,
                    reason=reason.strip() or "Shipment packing",
                    actor_id=actor_id,
                    idempotency_key=f"packing:{reservation.pk}:{shipment_uuid}",
                )
            else:
                movement = _movement(
                    item=reservation.inventory_item,
                    pool=reservation.pool,
                    kind="packing",
                    quantity=take,
                    reservation=reservation,
                    order_ref=order_uuid,
                    shipment_ref=shipment_uuid,
                    reason=reason.strip() or "Shipment packing",
                    actor_id=actor_id,
                    idempotency_key=f"packing:{reservation.pk}:{shipment_uuid}",
                )
            movements.append(movement)
        _audit(
            action="inventory.order_lines.packed",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=group.public_id,
            reason=reason.strip(),
            metadata={
                "shipment_ref": str(shipment_uuid),
                "movement_ids": [str(m.public_id) for m in movements],
            },
        )
        _movement_event(movements, group=group, order_ref=order_uuid)
    return {"packed": len(movements), "movement_ids": [str(m.public_id) for m in movements]}


def _normalize_dispatch_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(lines, list) or not lines:
        raise ValidationError("At least one order line is required.")
    result: list[dict[str, Any]] = []
    seen: set[uuid.UUID] = set()
    for raw in lines:
        if not isinstance(raw, dict):
            raise ValidationError("Each line must be an object.")
        line_ref = _uuid(raw.get("order_line_ref"), "order_line_ref")
        if line_ref in seen:
            raise ValidationError("Duplicate order_line_ref in shipment lines.")
        seen.add(line_ref)
        result.append(
            {"order_line_ref": line_ref, "quantity": _positive_int(raw.get("quantity"), "quantity")}
        )
    return result


def dispatch_order_lines(
    *,
    actor: Any = None,
    order_ref: Any,
    shipment_ref: Any,
    lines: list[dict[str, Any]],
    reason: str = "",
) -> dict[str, Any]:
    """Physical stock exit: decrease on_hand and committed exactly once."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.dispatch")
    order_uuid = _uuid(order_ref, "order_ref")
    shipment_uuid = _uuid(shipment_ref, "shipment_ref")
    normalized = _normalize_dispatch_lines(lines)
    with transaction.atomic():
        group = (
            StockReservationGroup.objects.select_for_update()
            .filter(order_ref=order_uuid)
            .order_by("-created_at", "-id")
            .first()
        )
        existing_dispatch = list(
            StockMovement.objects.select_for_update(of=("self",))
            .filter(order_ref=order_uuid, shipment_ref=shipment_uuid, kind="dispatch")
            .select_related("reservation")
            .order_by("id")
        )
        if existing_dispatch:
            dispatched_by_line: dict[uuid.UUID, int] = {}
            for movement in existing_dispatch:
                if movement.reservation_id:
                    assert movement.reservation is not None
                    line_ref = movement.reservation.order_line_ref
                    dispatched_by_line[line_ref] = dispatched_by_line.get(line_ref, 0) + movement.quantity
            if any(
                dispatched_by_line.get(line["order_line_ref"], 0) != line["quantity"] for line in normalized
            ):
                raise ConflictError("Conflicting duplicate dispatch request for this shipment.")
            return {
                "dispatched": 0,
                "duplicate": True,
                "movement_ids": [str(m.public_id) for m in existing_dispatch],
                "reservation_group_id": str(group.public_id) if group else None,
            }
        if group is None or group.status not in (
            RESERVATION_COMMITTED,
            RESERVATION_PARTIALLY_DISPATCHED,
        ):
            raise ConflictError("No committed reservation group is ready for dispatch.")
        reservations = _lock_group_stock(group)
        by_line: dict[uuid.UUID, list[StockReservation]] = {}
        for reservation in reservations:
            if reservation.status in {RESERVATION_COMMITTED, RESERVATION_PARTIALLY_DISPATCHED}:
                by_line.setdefault(reservation.order_line_ref, []).append(reservation)
        planned: list[tuple[StockReservation, int]] = []
        for line in normalized:
            remaining = line["quantity"]
            for reservation in by_line.get(line["order_line_ref"], []):
                if remaining <= 0:
                    break
                remaining_for_reservation = reservation.committed_quantity - reservation.dispatched_quantity
                if remaining_for_reservation <= 0:
                    continue
                take = min(remaining_for_reservation, remaining)
                if reservation.unit_id:
                    if take != 1:
                        raise ValidationError("Unit dispatch quantity must be 1.")
                    unit = reservation.unit
                    assert unit is not None
                    if unit.state != UNIT_PACKED:
                        raise ConflictError("Unit must be packed before dispatch.")
                else:
                    pool = reservation.pool
                    assert pool is not None
                    if pool.readiness_class != READINESS_READY_FOR_SHIPPING:
                        raise ConflictError("Pool stock must be ready_for_shipping before dispatch.")
                    packed_qty = (
                        StockMovement.objects.filter(reservation=reservation, kind="packing").aggregate(
                            total=Sum("quantity")
                        )["total"]
                        or 0
                    )
                    if packed_qty - reservation.dispatched_quantity < take:
                        raise ConflictError("Committed pool stock must be packed before dispatch.")
                    if pool.on_hand < take or pool.committed < take:
                        raise ConflictError("Insufficient committed physical stock for dispatch.")
                planned.append((reservation, take))
                remaining -= take
            if remaining > 0:
                raise ConflictError(
                    f"Insufficient committed/packed stock to dispatch line {line['order_line_ref']}."
                )
        movements: list[StockMovement] = []
        for reservation, take in planned:
            if reservation.unit_id:
                unit = reservation.unit
                assert unit is not None
                if unit.state != UNIT_PACKED:
                    raise ConflictError("Unit must be packed before dispatch.")
                from_state = unit.state
                unit.state = UNIT_DISPATCHED
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    unit=unit,
                    kind="dispatch",
                    quantity=1,
                    on_hand_delta=-1,
                    committed_delta=-1,
                    from_state=from_state,
                    to_state=UNIT_DISPATCHED,
                    reservation=reservation,
                    order_ref=order_uuid,
                    shipment_ref=shipment_uuid,
                    reason=reason.strip() or "Shipment dispatch",
                    actor_id=actor_id,
                    idempotency_key=f"dispatch:{reservation.pk}:{shipment_uuid}",
                )
            else:
                pool = reservation.pool
                assert pool is not None
                pool.on_hand -= take
                pool.committed -= take
                pool.save(update_fields=["on_hand", "committed", "updated_at"])
                movement = _movement(
                    item=reservation.inventory_item,
                    pool=pool,
                    kind="dispatch",
                    quantity=take,
                    on_hand_delta=-take,
                    committed_delta=-take,
                    reservation=reservation,
                    order_ref=order_uuid,
                    shipment_ref=shipment_uuid,
                    reason=reason.strip() or "Shipment dispatch",
                    actor_id=actor_id,
                    idempotency_key=f"dispatch:{reservation.pk}:{shipment_uuid}",
                )
            reservation.dispatched_quantity += take
            if reservation.dispatched_quantity >= reservation.quantity:
                reservation.status = RESERVATION_DISPATCHED
            else:
                reservation.status = RESERVATION_PARTIALLY_DISPATCHED
            reservation.save(update_fields=["dispatched_quantity", "status", "updated_at"])
            movements.append(movement)
        group.refresh_from_db()
        all_dispatched = all(
            r.dispatched_quantity >= r.quantity for r in StockReservation.objects.filter(group=group)
        )
        group.status = RESERVATION_DISPATCHED if all_dispatched else RESERVATION_PARTIALLY_DISPATCHED
        group.save(update_fields=["status", "updated_at"])
        _audit(
            action="inventory.order_lines.dispatched",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=group.public_id,
            reason=reason.strip(),
            metadata={
                "shipment_ref": str(shipment_uuid),
                "movement_ids": [str(m.public_id) for m in movements],
            },
        )
        _event(
            "inventory.dispatched",
            aggregate_type="StockReservationGroup",
            aggregate_id=group.public_id,
            payload={
                "reservation_group_id": str(group.public_id),
                "order_ref": str(order_uuid),
                "shipment_ref": str(shipment_uuid),
                "movement_ids": [str(m.public_id) for m in movements],
                "physical_stock_exit": True,
            },
        )
    return {
        "dispatched": len(movements),
        "duplicate": False,
        "movement_ids": [str(m.public_id) for m in movements],
        "reservation_group_id": str(group.public_id),
    }


def record_delivery(
    *,
    actor: Any = None,
    order_ref: Any,
    shipment_ref: Any,
    lines: list[dict[str, Any]],
    reason: str = "",
) -> dict[str, Any]:
    """Record delivery with zero physical stock delta (delivery is not a stock exit)."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.dispatch")
    order_uuid = _uuid(order_ref, "order_ref")
    shipment_uuid = _uuid(shipment_ref, "shipment_ref")
    normalized = _normalize_dispatch_lines(lines)
    with transaction.atomic():
        existing_delivery = list(
            StockMovement.objects.select_for_update().filter(
                order_ref=order_uuid, shipment_ref=shipment_uuid, kind="delivery"
            )
        )
        if existing_delivery:
            delivered_by_line: dict[uuid.UUID, int] = {}
            for movement in existing_delivery:
                if movement.reservation_id:
                    line_ref = movement.reservation.order_line_ref  # type: ignore[union-attr]
                    delivered_by_line[line_ref] = delivered_by_line.get(line_ref, 0) + movement.quantity
            if any(
                delivered_by_line.get(line["order_line_ref"], 0) != line["quantity"] for line in normalized
            ):
                raise ConflictError("Conflicting duplicate delivery request for this shipment.")
            return {
                "delivered": 0,
                "duplicate": True,
                "movement_ids": [str(m.public_id) for m in existing_delivery],
            }
        dispatch_movements = list(
            StockMovement.objects.select_for_update(of=("self",))
            .filter(order_ref=order_uuid, shipment_ref=shipment_uuid, kind="dispatch")
            .select_related("reservation", "inventory_item", "pool", "unit")
            .order_by("id")
        )
        if not dispatch_movements:
            raise ConflictError("Shipment has not been dispatched; delivery has no stock effect.")
        lines_map = {line["order_line_ref"]: line["quantity"] for line in normalized}
        item_ids = {m.inventory_item_id for m in dispatch_movements}
        _lock_rows_for_items(item_ids)
        reserved_units = {m.unit_id for m in dispatch_movements if m.unit_id}
        for unit_id in sorted(reserved_units):
            StockUnit.objects.select_for_update().get(pk=unit_id)
        planned: list[tuple[StockMovement, int]] = []
        remaining = dict(lines_map)
        for dispatch in dispatch_movements:
            reservation = dispatch.reservation
            if reservation is None:
                continue
            line_ref = reservation.order_line_ref
            if line_ref not in remaining:
                raise ValidationError("Delivery lines do not match dispatched shipment lines.")
            qty = min(remaining[line_ref], dispatch.quantity)
            if qty <= 0:
                continue
            planned.append((dispatch, qty))
            remaining[line_ref] -= qty
        if any(qty != 0 for qty in remaining.values()):
            raise ConflictError("Delivery quantity exceeds dispatched quantity for the shipment.")
        movements: list[StockMovement] = []
        for dispatch, qty in planned:
            reservation = dispatch.reservation
            assert reservation is not None
            if dispatch.unit_id:
                unit = StockUnit.objects.select_for_update().get(pk=dispatch.unit_id)
                if unit.state != UNIT_DISPATCHED:
                    raise ConflictError("Unit must be in dispatched state before delivery.")
                from_state = unit.state
                unit.state = UNIT_DELIVERED
                unit.save(update_fields=["state", "updated_at"])
                movement = _movement(
                    item=dispatch.inventory_item,
                    unit=unit,
                    kind="delivery",
                    quantity=1,
                    from_state=from_state,
                    to_state=UNIT_DELIVERED,
                    reservation=reservation,
                    order_ref=order_uuid,
                    shipment_ref=shipment_uuid,
                    reason=reason.strip() or "Shipment delivered",
                    actor_id=actor_id,
                    idempotency_key=f"delivery:{reservation.pk}:{shipment_uuid}",
                )
            else:
                movement = _movement(
                    item=dispatch.inventory_item,
                    pool=dispatch.pool,
                    kind="delivery",
                    quantity=qty,
                    reservation=reservation,
                    order_ref=order_uuid,
                    shipment_ref=shipment_uuid,
                    reason=reason.strip() or "Shipment delivered",
                    actor_id=actor_id,
                    idempotency_key=f"delivery:{reservation.pk}:{shipment_uuid}",
                )
            movements.append(movement)
        assert planned
        last_dispatch, _last_qty = planned[-1]
        assert last_dispatch.reservation is not None
        delivery_group = last_dispatch.reservation.group
        _audit(
            action="inventory.delivery.recorded",
            actor_id=actor_id,
            target_type="StockReservationGroup",
            target_public_id=delivery_group.public_id,
            reason=reason.strip(),
            metadata={
                "shipment_ref": str(shipment_uuid),
                "movement_ids": [str(m.public_id) for m in movements],
                "physical_stock_delta": 0,
            },
        )
        _movement_event(movements, group=delivery_group, order_ref=order_uuid)
    return {
        "delivered": len(movements),
        "duplicate": False,
        "movement_ids": [str(m.public_id) for m in movements],
    }


def record_shortfall(
    *,
    actor: Any = None,
    order_ref: Any,
    group_public_id: Any = None,
    order_line_ref: Any = None,
    inventory_item_id: int | None = None,
    requested_quantity: int = 1,
    reason: str,
) -> InventoryShortfall:
    """Record a stock shortfall without ever making stock negative."""
    actor_id, _actor_type = _trusted_actor(actor, "inventory.commit")
    clean_reason = _reason(reason)
    order_uuid = _optional_uuid(order_ref, "order_ref")
    group_uuid = _optional_uuid(group_public_id, "group_public_id")
    if group_uuid:
        group = StockReservationGroup.objects.filter(public_id=group_uuid).first()
        if group is None:
            raise NotFoundError("Reservation group not found.")
    elif order_uuid:
        group = StockReservationGroup.objects.filter(order_ref=order_uuid).order_by("-created_at").first()
    else:
        raise ValidationError("order_ref or group_public_id is required.")
    item = InventoryItem.objects.filter(pk=inventory_item_id).first() if inventory_item_id else None
    with transaction.atomic():
        shortfall = InventoryShortfall.objects.create(
            group=group,
            order_ref=order_uuid or (group.order_ref if group else None),
            inventory_item=item,
            order_line_ref=_optional_uuid(order_line_ref, "order_line_ref"),
            requested_quantity=_positive_int(requested_quantity, "requested_quantity"),
            reason=clean_reason,
            created_by=actor_id,
        )
        _audit(
            action="inventory.shortfall.recorded",
            actor_id=actor_id,
            target_type="InventoryShortfall",
            target_public_id=shortfall.pk,
            reason=clean_reason,
            metadata={
                "order_ref": str(shortfall.order_ref) if shortfall.order_ref else None,
                "requested_quantity": shortfall.requested_quantity,
            },
        )
    return shortfall


UNIT_STATE_FROM_READINESS = {
    READINESS_IN_QUARANTINE: UNIT_QUARANTINED,
    READINESS_ACCLIMATING: UNIT_ACCLIMATING,
    READINESS_TEMPORARILY_UNAVAILABLE: UNIT_UNAVAILABLE,
    READINESS_DAMAGED: UNIT_DAMAGED,
    READINESS_READY_FOR_SALE: UNIT_AVAILABLE,
}


def set_readiness(
    *,
    actor: Any,
    state: str,
    reason: str,
    animal_ref: Any = None,
    batch_ref: Any = None,
    quantity: int | None = None,
    idempotency_key: str | None = None,
) -> Any:
    """Livestock/breeding readiness request surface (inventory owns stock state).

    For an animal, maps the readiness class to the matching unit state and
    calls reclassify_unit. For a batch, moves free pool quantity into one pool
    per requested readiness class through reclassify_pools (paired transfer).
    Reserved/committed quantity is never reclassified.
    """
    actor_id = _actor_uuid(actor, "inventory.adjust")
    _, _actor_type = _trusted_actor(actor, "inventory.adjust")
    clean_reason = _reason(reason)
    if state not in UNIT_STATE_FROM_READINESS:
        raise ValidationError("Unsupported readiness state for a readiness request.")
    if bool(animal_ref) == bool(batch_ref):
        raise ValidationError("Exactly one of animal_ref or batch_ref is required.")
    if animal_ref is not None:
        animal = _uuid(animal_ref, "animal_ref")
        unit = StockUnit.objects.filter(animal_ref=animal).first()
        if unit is None:
            raise NotFoundError("Stock unit not found for animal_ref.")
        target_state = UNIT_STATE_FROM_READINESS[state]
        if unit.state == target_state:
            return unit
        key = idempotency_key or f"readiness:{animal}:{state}"
        return reclassify_unit(
            actor=actor,
            unit_id=unit.pk,
            target_state=target_state,
            reason=clean_reason,
            idempotency_key=key,
        )
    batch = _uuid(batch_ref, "batch_ref")
    pools = list(
        StockPool.objects.select_for_update().filter(batch_ref=batch).order_by("id")
    )
    if not pools:
        raise NotFoundError("No stock pools found for batch_ref.")
    remaining = _positive_int(quantity, "quantity") if quantity is not None else None
    moved: list[StockPool] = []
    for pool in pools:
        if remaining is not None and remaining <= 0:
            break
        if pool.readiness_class == state:
            continue
        free = pool.on_hand - pool.reserved - pool.committed
        if free <= 0:
            continue
        move_qty = free if remaining is None else min(free, remaining)
        key = f"{(idempotency_key or f'readiness:{batch}:{state}')}:{pool.pk}"
        target = reclassify_pools(
            actor=actor,
            source_pool_id=pool.pk,
            target_readiness_class=state,
            quantity=move_qty,
            reason=clean_reason,
            idempotency_key=key,
        )
        moved.append(target)
        if remaining is not None:
            remaining -= move_qty
        if target not in moved[:-1]:
            pass
    if remaining is not None and remaining > 0:
        raise ConflictError("Not enough free stock quantity for the readiness request.")
    if not moved:
        existing = [p for p in pools if p.readiness_class == state]
        if existing:
            return existing
        raise ConflictError(
            "No free stock quantity can be reclassified; reserved or committed stock is locked."
        )
    if actor_id is None:
        return moved
    return moved


def operations_summary() -> dict[str, Any]:
    """Safe inventory health indicators for operator views."""
    now = timezone.now()
    return {
        "inventory_active_reservations": StockReservationGroup.objects.filter(
            status=RESERVATION_ACTIVE
        ).count(),
        "inventory_expired_still_active": StockReservationGroup.objects.filter(
            status=RESERVATION_ACTIVE, expires_at__lte=now
        ).count(),
        "inventory_open_shortfalls": InventoryShortfall.objects.filter(
            resolved_at__isnull=True
        ).count(),
        "inventory_stale_allocations": StockReservation.objects.filter(
            status=RESERVATION_ACTIVE, group__status=RESERVATION_ACTIVE, group__expires_at__lte=now
        ).count(),
    }
