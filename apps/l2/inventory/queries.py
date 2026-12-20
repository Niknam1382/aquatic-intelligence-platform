"""Read-side inventory queries and derived bucket equations (ADR-010 §4)."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import Count, Q, Sum

from apps.l2.inventory.models import (
    READINESS_READY_FOR_SALE,
    RESERVATION_ACTIVE,
    UNIT_ABSENT_DEFINITE,
    UNIT_AMBIGUOUS_PRESENCE,
    UNIT_AVAILABLE,
    UNIT_PRESENT_DEFINITE,
    InventoryItem,
    StockMovement,
    StockPool,
    StockReservation,
    StockReservationGroup,
    StockUnit,
)


def _as_uuid(value: Any) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def availability(product_ids: list[Any]) -> dict[uuid.UUID, int]:
    """Saleable availability map for cart/checkout (never public storefront display).

    Only ready_for_sale pool available quantity and units in state=available
    count. A product has one tracking mode, so it contributes through one shape.
    """
    ids = [_as_uuid(item) for item in product_ids]
    if not ids:
        return {}
    result = dict.fromkeys(ids, 0)
    pools = (
        StockPool.objects.filter(product_id__in=ids, readiness_class=READINESS_READY_FOR_SALE)
        .values("product_id")
        .annotate(
            saleable_on_hand=Sum("on_hand"),
            saleable_reserved=Sum("reserved"),
            saleable_committed=Sum("committed"),
        )
    )
    for pool_row in pools:
        saleable = (
            int(pool_row["saleable_on_hand"] or 0)
            - int(pool_row["saleable_reserved"] or 0)
            - int(pool_row["saleable_committed"] or 0)
        )
        result[pool_row["product_id"]] = result.get(pool_row["product_id"], 0) + max(saleable, 0)
    units = (
        StockUnit.objects.filter(product_id__in=ids, state=UNIT_AVAILABLE)
        .values("product_id")
        .annotate(count=Count("id"))
    )
    for unit_row in units:
        result[unit_row["product_id"]] = result.get(unit_row["product_id"], 0) + int(unit_row["count"])
    return result


def product_stock_summary(product_public_id: Any) -> dict[str, Any]:
    """Summary of physical, saleable, reserved, committed, and historical totals.

    `returned_units` is reported separately and excluded from `physical` until
    ODD-30 resolves whether returned units count as physically present.
    """
    product_id = _as_uuid(product_public_id)
    item = InventoryItem.objects.filter(product_id=product_id).first()
    if item is None:
        return {
            "product_id": product_id,
            "tracking_mode": None,
            "physical": 0,
            "physical_definite": 0,
            "returned_units_pending_policy": 0,
            "returned_policy_unresolved": False,
            "saleable": 0,
            "reserved": 0,
            "committed": 0,
            "lost_total": 0,
            "dispatched_total": 0,
        }
    pool_row = StockPool.objects.filter(inventory_item=item).aggregate(
        sum_on_hand=Sum("on_hand"),
        sum_reserved=Sum("reserved"),
        sum_committed=Sum("committed"),
    )
    pools_on_hand = int(pool_row["sum_on_hand"] or 0)
    pools_reserved = int(pool_row["sum_reserved"] or 0)
    pools_committed = int(pool_row["sum_committed"] or 0)
    saleable_row = StockPool.objects.filter(
        inventory_item=item, readiness_class=READINESS_READY_FOR_SALE
    ).aggregate(sum_on_hand=Sum("on_hand"), sum_reserved=Sum("reserved"), sum_committed=Sum("committed"))
    saleable_pools = max(
        int(saleable_row["sum_on_hand"] or 0)
        - int(saleable_row["sum_reserved"] or 0)
        - int(saleable_row["sum_committed"] or 0),
        0,
    )
    unit_counts = {
        row["state"]: row["count"]
        for row in StockUnit.objects.filter(inventory_item=item).values("state").annotate(count=Count("id"))
    }
    definite_units = sum(unit_counts.get(state, 0) for state in UNIT_PRESENT_DEFINITE)
    ambiguous_units = sum(unit_counts.get(state, 0) for state in UNIT_AMBIGUOUS_PRESENCE)
    absent_units = sum(unit_counts.get(state, 0) for state in UNIT_ABSENT_DEFINITE)
    lost_kinds = ["mortality", "loss", "damage_to_loss", "reconciliation_loss"]
    lost_total = (
        StockMovement.objects.filter(inventory_item=item, kind__in=lost_kinds).aggregate(
            total=Sum("quantity")
        )["total"]
        or 0
    )
    dispatched_total = (
        StockMovement.objects.filter(inventory_item=item, kind="dispatch").aggregate(total=Sum("quantity"))[
            "total"
        ]
        or 0
    )
    return {
        "product_id": product_id,
        "tracking_mode": item.tracking_mode,
        "physical": pools_on_hand + definite_units,
        "physical_definite": pools_on_hand + definite_units,
        "returned_units_pending_policy": ambiguous_units,
        "returned_policy_unresolved": ambiguous_units > 0,
        "saleable": int(saleable_pools) + unit_counts.get(UNIT_AVAILABLE, 0),
        "reserved": pools_reserved + unit_counts.get("reserved", 0),
        "committed": pools_committed + unit_counts.get("committed", 0) + unit_counts.get("packed", 0),
        "lost_total": int(lost_total),
        "dispatched_total": int(dispatched_total),
        "units_by_state": unit_counts,
        "absent_units": absent_units,
    }


def stock_unit_for_animal(animal_ref: Any) -> StockUnit | None:
    """Livestock integration query: current inventory state for one animal UUID."""
    return StockUnit.objects.filter(animal_ref=_as_uuid(animal_ref)).first()


def movement_detail(movement_public_id: Any) -> dict[str, Any] | None:
    """Read-only movement evidence for livestock/breeding handlers."""
    movement = (
        StockMovement.objects.select_related("pool", "unit", "inventory_item")
        .filter(public_id=_as_uuid(movement_public_id))
        .first()
    )
    if movement is None:
        return None
    return {
        "movement_id": movement.public_id,
        "kind": movement.kind,
        "quantity": movement.quantity,
        "product_ref": movement.inventory_item.product_id,
        "batch_ref": (
            movement.pool.batch_ref
            if movement.pool is not None
            else (movement.unit.batch_ref if movement.unit is not None else None)
        ),
        "animal_ref": movement.unit.animal_ref if movement.unit is not None else None,
        "unit_state": movement.unit.state if movement.unit is not None else None,
        "unit_cost_rial": movement.unit_cost_rial,
        "cost_total_rial": movement.cost_total_rial,
        "cost_source": movement.cost_source,
    }


def reservation_allocations(*, group_public_id: Any = None, order_ref: Any = None) -> list[dict[str, Any]]:
    """Inspect reservation allocations and committed/dispatched progress."""
    if group_public_id:
        groups = [StockReservationGroup.objects.filter(public_id=_as_uuid(group_public_id)).first()]
    elif order_ref:
        groups = list(
            StockReservationGroup.objects.filter(order_ref=_as_uuid(order_ref)).order_by("created_at")
        )
    else:
        raise ValueError("group_public_id or order_ref is required")
    rows: list[dict[str, Any]] = []
    for group in groups:
        if group is None:
            continue
        for reservation in (
            StockReservation.objects.filter(group=group)
            .select_related("pool", "unit", "inventory_item")
            .order_by("id")
        ):
            rows.append(
                {
                    "reservation_id": reservation.pk,
                    "group_public_id": group.public_id,
                    "group_status": group.status,
                    "order_ref": group.order_ref,
                    "order_line_ref": reservation.order_line_ref,
                    "inventory_item_id": reservation.inventory_item_id,
                    "product_id": reservation.inventory_item.product_id,
                    "pool_id": reservation.pool_id,
                    "unit_id": reservation.unit_id,
                    "unit_animal_ref": reservation.unit.animal_ref if reservation.unit else None,
                    "quantity": reservation.quantity,
                    "committed_quantity": reservation.committed_quantity,
                    "dispatched_quantity": reservation.dispatched_quantity,
                    "status": reservation.status,
                    "expires_at": reservation.expires_at,
                }
            )
    return rows


def movement_history(*, pool_id: int | None = None, unit_id: int | None = None, limit: int = 50):
    queryset = StockMovement.objects.select_related("pool", "unit", "reservation")
    if pool_id is not None:
        queryset = queryset.filter(pool_id=pool_id)
    if unit_id is not None:
        queryset = queryset.filter(unit_id=unit_id)
    limit = max(1, min(int(limit), 200))
    return list(queryset.order_by("-created_at", "-id")[:limit])


def pool_rows_for_item(item_id: int):
    return StockPool.objects.filter(inventory_item_id=item_id).order_by("id")


def unit_rows_for_item(item_id: int):
    return StockUnit.objects.filter(inventory_item_id=item_id).order_by("id")


def active_groups_for_order(order_ref: Any) -> list[StockReservationGroup]:
    return list(
        StockReservationGroup.objects.filter(
            order_ref=_as_uuid(order_ref), status=RESERVATION_ACTIVE
        ).order_by("id")
    )


def latest_reservation_group(order_ref: Any) -> StockReservationGroup | None:
    return (
        StockReservationGroup.objects.filter(order_ref=_as_uuid(order_ref))
        .order_by("-created_at", "-id")
        .first()
    )


def order_reserved_quantity(order_ref: Any) -> int:
    group = latest_reservation_group(order_ref)
    if group is None:
        return 0
    total = 0
    for reservation in StockReservation.objects.filter(group=group).only("quantity"):
        total += reservation.quantity
    return total


def stock_overview(*, product_id: Any | None = None) -> list[dict[str, Any]]:
    """Bounded overview rows for staff list; avoids per-row N+1 queries."""
    item_qs = InventoryItem.objects.all().order_by("id")
    if product_id is not None:
        item_qs = item_qs.filter(product_id=_as_uuid(product_id))
    items = list(item_qs)
    if not items:
        return []
    item_ids = [item.pk for item in items]
    pools = (
        StockPool.objects.filter(inventory_item_id__in=item_ids)
        .values("inventory_item_id")
        .annotate(
            sum_on_hand=Sum("on_hand"),
            sum_reserved=Sum("reserved"),
            sum_committed=Sum("committed"),
            saleable_on_hand=Sum("on_hand", filter=Q(readiness_class=READINESS_READY_FOR_SALE)),
            saleable_reserved=Sum("reserved", filter=Q(readiness_class=READINESS_READY_FOR_SALE)),
            saleable_committed=Sum("committed", filter=Q(readiness_class=READINESS_READY_FOR_SALE)),
        )
    )
    pool_map: dict[int, dict[str, Any]] = {
        int(pool_row["inventory_item_id"]): dict(pool_row) for pool_row in pools
    }
    unit_rows = (
        StockUnit.objects.filter(inventory_item_id__in=item_ids)
        .values("inventory_item_id", "state")
        .annotate(count=Count("id"))
    )
    unit_map: dict[int, dict[str, int]] = {}
    for unit_row in unit_rows:
        unit_map.setdefault(int(unit_row["inventory_item_id"]), {})[str(unit_row["state"])] = int(
            unit_row["count"]
        )
    result: list[dict[str, Any]] = []
    for item in items:
        pool_data: dict[str, Any] = pool_map.get(item.pk, {})
        states = unit_map.get(item.pk, {})
        definite_units = sum(states.get(state, 0) for state in UNIT_PRESENT_DEFINITE)
        returned = sum(states.get(state, 0) for state in UNIT_AMBIGUOUS_PRESENCE)
        result.append(
            {
                "item": item,
                "on_hand": int(pool_data.get("sum_on_hand") or 0) + sum(states.values()),
                "reserved": int(pool_data.get("sum_reserved") or 0) + states.get("reserved", 0),
                "committed": int(pool_data.get("sum_committed") or 0)
                + states.get("committed", 0)
                + states.get("packed", 0),
                "available": max(
                    int(pool_data.get("saleable_on_hand") or 0)
                    - int(pool_data.get("saleable_reserved") or 0)
                    - int(pool_data.get("saleable_committed") or 0),
                    0,
                )
                + states.get("available", 0),
                "physical": int(pool_data.get("sum_on_hand") or 0) + definite_units,
                "returned_pending": returned,
                "unit_states": states,
            }
        )
    return result


def batch_public_status(batch_ref: Any) -> dict[str, Any]:
    """Public-safe readiness status for a batch pool set (no quantities or IDs)."""
    batch = _as_uuid(batch_ref)
    pools = list(StockPool.objects.filter(batch_ref=batch).order_by("id"))
    classes = sorted({p.readiness_class for p in pools if p.on_hand > 0})
    available = sum(
        max(p.on_hand - p.reserved - p.committed, 0)
        for p in pools
        if p.readiness_class == "ready_for_sale"
    )
    return {
        "readiness_classes": classes,
        "available": available > 0,
        "in_stock": any(p.on_hand > 0 for p in pools),
    }
