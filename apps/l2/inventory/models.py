"""Inventory data model following ADR-010 (A0.5 physical stock model).

The inventory module owns current commercial stock state, reservations, and
append-only stock movements. It never owns catalog product definitions or
livestock biological identity. Product, animal, batch, order, line, and
shipment references are opaque UUIDs.
"""

from __future__ import annotations

import uuid

from django.db import models

TRACKING_POOL = "pool"
TRACKING_UNIT = "unit"
TRACKING_CHOICES = [(TRACKING_POOL, "Pool (grouped)"), (TRACKING_UNIT, "Unit (individual)")]

READINESS_IN_QUARANTINE = "in_quarantine"
READINESS_ACCLIMATING = "acclimating"
READINESS_TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
READINESS_DAMAGED = "damaged"
READINESS_READY_FOR_SALE = "ready_for_sale"
READINESS_READY_FOR_SHIPPING = "ready_for_shipping"
READINESS_CHOICES = [
    (READINESS_IN_QUARANTINE, "In quarantine"),
    (READINESS_ACCLIMATING, "Acclimating"),
    (READINESS_TEMPORARILY_UNAVAILABLE, "Temporarily unavailable"),
    (READINESS_DAMAGED, "Damaged"),
    (READINESS_READY_FOR_SALE, "Ready for sale"),
    (READINESS_READY_FOR_SHIPPING, "Ready for shipping"),
]
READINESS_VALUES = [value for value, _label in READINESS_CHOICES]

UNIT_QUARANTINED = "quarantined"
UNIT_ACCLIMATING = "acclimating"
UNIT_UNAVAILABLE = "unavailable"
UNIT_DAMAGED = "damaged"
UNIT_AVAILABLE = "available"
UNIT_RESERVED = "reserved"
UNIT_COMMITTED = "committed"
UNIT_PACKED = "packed"
UNIT_DISPATCHED = "dispatched"
UNIT_DELIVERED = "delivered"
UNIT_LOST = "lost"
UNIT_RETURNED = "returned"
UNIT_SUPPLIER_RETURNED = "supplier_returned"
UNIT_STATE_CHOICES = [
    (UNIT_QUARANTINED, "Quarantined"),
    (UNIT_ACCLIMATING, "Acclimating"),
    (UNIT_UNAVAILABLE, "Unavailable"),
    (UNIT_DAMAGED, "Damaged"),
    (UNIT_AVAILABLE, "Available"),
    (UNIT_RESERVED, "Reserved"),
    (UNIT_COMMITTED, "Committed"),
    (UNIT_PACKED, "Packed"),
    (UNIT_DISPATCHED, "Dispatched"),
    (UNIT_DELIVERED, "Delivered"),
    (UNIT_LOST, "Lost"),
    (UNIT_RETURNED, "Returned"),
    (UNIT_SUPPLIER_RETURNED, "Supplier returned"),
]
UNIT_STATE_VALUES = [value for value, _label in UNIT_STATE_CHOICES]
# States whose physical presence is not explicitly settled by the architecture.
# `returned` is recorded separately by queries until ODD-30 is decided.
UNIT_PRESENT_DEFINITE = [
    UNIT_QUARANTINED,
    UNIT_ACCLIMATING,
    UNIT_UNAVAILABLE,
    UNIT_DAMAGED,
    UNIT_AVAILABLE,
    UNIT_RESERVED,
    UNIT_COMMITTED,
    UNIT_PACKED,
]
UNIT_ABSENT_DEFINITE = [UNIT_DISPATCHED, UNIT_DELIVERED, UNIT_LOST, UNIT_SUPPLIER_RETURNED]
UNIT_AMBIGUOUS_PRESENCE = [UNIT_RETURNED]
UNIT_INITIAL_STATES = [
    UNIT_QUARANTINED,
    UNIT_ACCLIMATING,
    UNIT_UNAVAILABLE,
    UNIT_DAMAGED,
    UNIT_AVAILABLE,
]

RESERVATION_ACTIVE = "active"
RESERVATION_COMMITTED = "committed"
RESERVATION_PARTIALLY_DISPATCHED = "partially_dispatched"
RESERVATION_DISPATCHED = "dispatched"
RESERVATION_RELEASED = "released"
RESERVATION_EXPIRED = "expired"
RESERVATION_STATUS_CHOICES = [
    (RESERVATION_ACTIVE, "Active"),
    (RESERVATION_COMMITTED, "Committed"),
    (RESERVATION_PARTIALLY_DISPATCHED, "Partially dispatched"),
    (RESERVATION_DISPATCHED, "Dispatched"),
    (RESERVATION_RELEASED, "Released"),
    (RESERVATION_EXPIRED, "Expired"),
]
RESERVATION_STATUS_VALUES = [value for value, _label in RESERVATION_STATUS_CHOICES]

HOLD_UNRESOLVED = "unresolved_attempt"
HOLD_CAPTURED = "captured_awaiting_commit"
HOLD_REASON_CHOICES = [
    (HOLD_UNRESOLVED, "Unresolved payment attempt"),
    (HOLD_CAPTURED, "Captured awaiting stock commitment"),
]

MOVEMENT_KINDS = (
    "intake",
    "reservation",
    "reservation_release",
    "reservation_expire",
    "commitment",
    "commit_release",
    "packing",
    "dispatch",
    "delivery",
    "reclassify",
    "damage",
    "damage_to_loss",
    "mortality",
    "loss",
    "customer_return",
    "supplier_return",
    "reconciliation_gain",
    "reconciliation_loss",
    "manual_adjustment",
)
MOVEMENT_KIND_CHOICES = [(kind, kind.replace("_", " ").title()) for kind in MOVEMENT_KINDS]


class InventoryItem(models.Model):
    """Common inventory parent for one catalog product and one immutable shape."""

    id = models.BigAutoField(primary_key=True)
    product_id = models.UUIDField(help_text="Opaque catalog Product.public_id (no model import).")
    tracking_mode = models.CharField(max_length=8, choices=TRACKING_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_inventoryitem"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["product_id"], name="inventory_item_one_product_unique"),
            models.UniqueConstraint(fields=["id", "product_id"], name="inventory_item_id_product_unique"),
            models.CheckConstraint(
                condition=models.Q(tracking_mode__in=["pool", "unit"]),
                name="inventory_item_tracking_mode_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_id} ({self.tracking_mode})"


class StockPool(models.Model):
    """Homogeneous pool of grouped stock in one readiness class (ADR-010)."""

    id = models.BigAutoField(primary_key=True)
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="pools")
    product_id = models.UUIDField(db_index=True)
    batch_ref = models.UUIDField(null=True, blank=True, db_index=True)
    readiness_class = models.CharField(max_length=32, choices=READINESS_CHOICES)
    on_hand = models.PositiveBigIntegerField(default=0)
    reserved = models.PositiveBigIntegerField(default=0)
    committed = models.PositiveBigIntegerField(default=0)
    unit_cost_rial = models.PositiveBigIntegerField(null=True, blank=True)
    location = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_stockpool"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["inventory_item", "readiness_class"], name="inventory_pool_item_ready_idx"),
            models.Index(fields=["product_id", "readiness_class"], name="inventory_pool_prod_ready_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(readiness_class__in=READINESS_VALUES),
                name="inventory_pool_readiness_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(reserved__gte=0) & models.Q(committed__gte=0) & models.Q(on_hand__gte=0),
                name="inventory_pool_nonnegative_buckets",
            ),
            models.CheckConstraint(
                condition=models.Q(on_hand__gte=models.F("reserved") + models.F("committed")),
                name="inventory_pool_reserved_committed_within_on_hand",
            ),
            models.CheckConstraint(
                condition=models.Q(reserved=0) | models.Q(readiness_class="ready_for_sale"),
                name="inventory_pool_reserved_only_ready_for_sale",
            ),
            models.CheckConstraint(
                condition=models.Q(committed=0)
                | models.Q(readiness_class__in=["ready_for_sale", "ready_for_shipping"]),
                name="inventory_pool_committed_only_sale_or_shipping",
            ),
            models.CheckConstraint(
                condition=~models.Q(readiness_class="ready_for_shipping")
                | (models.Q(reserved=0) & models.Q(committed=models.F("on_hand"))),
                name="inventory_pool_shipping_is_committed_all",
            ),
            models.CheckConstraint(
                condition=models.Q(readiness_class__in=["ready_for_sale", "ready_for_shipping"])
                | (models.Q(reserved=0) & models.Q(committed=0)),
                name="inventory_pool_non_sale_no_holds",
            ),
            models.UniqueConstraint(
                fields=["inventory_item", "readiness_class", "batch_ref"],
                condition=models.Q(batch_ref__isnull=False),
                name="inventory_pool_batch_readiness_unique",
            ),
        ]

    @property
    def available(self) -> int:
        if self.readiness_class != READINESS_READY_FOR_SALE:
            return 0
        return max(self.on_hand - self.reserved - self.committed, 0)

    def __str__(self) -> str:
        return f"Pool {self.pk} [{self.readiness_class}] {self.product_id}"


class StockUnit(models.Model):
    """Individually tracked stock unit (one per individual animal or serial item)."""

    id = models.BigAutoField(primary_key=True)
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="units")
    product_id = models.UUIDField(db_index=True)
    animal_ref = models.UUIDField(
        null=True, blank=True, help_text="Opaque IndividualAnimal.public_id (unique)."
    )
    serial_ref = models.CharField(max_length=128, blank=True)
    batch_ref = models.UUIDField(null=True, blank=True)
    state = models.CharField(max_length=24, choices=UNIT_STATE_CHOICES)
    pool_ref = models.UUIDField(null=True, blank=True, help_text="Optional temporary grouping reference.")
    photo_asset_refs = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_stockunit"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["product_id", "state"], name="inventory_unit_prod_state_idx"),
            models.Index(fields=["inventory_item", "state"], name="inventory_unit_item_state_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state__in=UNIT_STATE_VALUES),
                name="inventory_unit_state_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(animal_ref__isnull=False) | ~models.Q(serial_ref=""),
                name="inventory_unit_identifier_required",
            ),
            models.UniqueConstraint(
                fields=["animal_ref"],
                condition=models.Q(animal_ref__isnull=False),
                name="inventory_unit_animal_ref_unique",
            ),
            models.UniqueConstraint(
                fields=["inventory_item", "serial_ref"],
                condition=~models.Q(serial_ref=""),
                name="inventory_unit_item_serial_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"Unit {self.pk} [{self.state}] {self.product_id}"


class StockReservationGroup(models.Model):
    """One reservation group per checkout submission (submission_key UNIQUE)."""

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    submission_key = models.UUIDField(unique=True)
    request_fingerprint = models.CharField(max_length=64)
    order_ref = models.UUIDField(null=True, blank=True, db_index=True)
    status = models.CharField(
        max_length=24, choices=RESERVATION_STATUS_CHOICES, default=RESERVATION_ACTIVE, db_index=True
    )
    expires_at = models.DateTimeField()
    expiry_deferred_until = models.DateTimeField(null=True, blank=True)
    payment_hold_until = models.DateTimeField(null=True, blank=True)
    payment_hold_reason = models.CharField(  # noqa: DJ001 - ADR-010 uses SQL NULL
        max_length=32, choices=HOLD_REASON_CHOICES, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_stockreservationgroup"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "expires_at"], name="inventory_resgroup_expiry_idx"),
            models.Index(fields=["order_ref", "status"], name="inventory_resgroup_order_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=RESERVATION_STATUS_VALUES),
                name="inventory_resgroup_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(payment_hold_reason__isnull=True)
                | models.Q(payment_hold_reason__in=[HOLD_UNRESOLVED, HOLD_CAPTURED]),
                name="inventory_resgroup_hold_reason_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(request_fingerprint=""),
                name="inventory_resgroup_fingerprint_nonempty",
            ),
        ]

    def __str__(self) -> str:
        return f"Reservation group {self.public_id} ({self.status})"


class StockReservation(models.Model):
    """One allocation row: an order line quantity in one pool or one unit."""

    id = models.BigAutoField(primary_key=True)
    group = models.ForeignKey(StockReservationGroup, on_delete=models.PROTECT, related_name="reservations")
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="reservations")
    pool = models.ForeignKey(
        StockPool, on_delete=models.PROTECT, null=True, blank=True, related_name="reservations"
    )
    unit = models.ForeignKey(
        StockUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="reservations"
    )
    order_line_ref = models.UUIDField(db_index=True)
    quantity = models.PositiveBigIntegerField()
    committed_quantity = models.PositiveBigIntegerField(default=0)
    dispatched_quantity = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=24, choices=RESERVATION_STATUS_CHOICES, default=RESERVATION_ACTIVE)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_stockreservation"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["group", "order_line_ref"], name="inventory_res_group_line_idx"),
            models.Index(fields=["pool", "status"], name="inventory_res_pool_status_idx"),
            models.Index(fields=["unit", "status"], name="inventory_res_unit_status_idx"),
            models.Index(fields=["group", "status"], name="inventory_res_group_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(pool__isnull=False, unit__isnull=True)
                    | models.Q(pool__isnull=True, unit__isnull=False)
                ),
                name="inventory_res_exactly_one_source",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1), name="inventory_res_quantity_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(unit__isnull=True) | models.Q(quantity=1),
                name="inventory_res_unit_quantity_one",
            ),
            models.CheckConstraint(
                condition=models.Q(committed_quantity__lte=models.F("quantity"))
                & models.Q(dispatched_quantity__lte=models.F("committed_quantity")),
                name="inventory_res_quantity_bounds",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=RESERVATION_STATUS_VALUES),
                name="inventory_res_status_valid",
            ),
            models.UniqueConstraint(
                fields=["group", "order_line_ref", "pool"],
                condition=models.Q(pool__isnull=False),
                name="inventory_res_group_line_pool_unique",
            ),
            models.UniqueConstraint(
                fields=["group", "order_line_ref", "unit"],
                condition=models.Q(unit__isnull=False),
                name="inventory_res_group_line_unit_unique",
            ),
            models.UniqueConstraint(
                fields=["order_line_ref", "pool"],
                condition=models.Q(status="active", pool__isnull=False),
                name="inventory_res_one_active_line_pool",
            ),
            models.UniqueConstraint(
                fields=["order_line_ref", "unit"],
                condition=models.Q(status="active", unit__isnull=False),
                name="inventory_res_one_active_line_unit",
            ),
        ]

    def __str__(self) -> str:
        return f"Reservation {self.pk} q={self.quantity} ({self.status})"


class StockMovement(models.Model):
    """Append-only stock and unit-state movement evidence (ADR-010)."""

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="movements")
    pool = models.ForeignKey(
        StockPool, on_delete=models.PROTECT, null=True, blank=True, related_name="movements"
    )
    unit = models.ForeignKey(
        StockUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="movements"
    )
    kind = models.CharField(max_length=32, choices=MOVEMENT_KIND_CHOICES)
    quantity = models.PositiveBigIntegerField()
    on_hand_delta = models.BigIntegerField()
    reserved_delta = models.BigIntegerField()
    committed_delta = models.BigIntegerField()
    from_pool = models.ForeignKey(
        StockPool, on_delete=models.PROTECT, null=True, blank=True, related_name="transfers_out"
    )
    to_pool = models.ForeignKey(
        StockPool, on_delete=models.PROTECT, null=True, blank=True, related_name="transfers_in"
    )
    from_state = models.CharField(max_length=24, blank=True)
    to_state = models.CharField(max_length=24, blank=True)
    reservation = models.ForeignKey(
        StockReservation, on_delete=models.PROTECT, null=True, blank=True, related_name="movements"
    )
    order_ref = models.UUIDField(null=True, blank=True, db_index=True)
    shipment_ref = models.UUIDField(null=True, blank=True, db_index=True)
    transfer_uuid = models.UUIDField(null=True, blank=True, db_index=True)
    reason = models.TextField(blank=True)
    reference_type = models.CharField(max_length=64, blank=True)
    reference_id = models.CharField(max_length=128, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=160, unique=True)
    unit_cost_rial = models.PositiveBigIntegerField(null=True, blank=True)
    cost_total_rial = models.PositiveBigIntegerField(null=True, blank=True)
    cost_source = models.CharField(max_length=32, blank=True)
    supplier_ref = models.CharField(max_length=128, blank=True)
    invoice_ref = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "inventory_stockmovement"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["inventory_item", "created_at"], name="inventory_mov_item_time_idx"),
            models.Index(fields=["pool", "created_at"], name="inventory_mov_pool_time_idx"),
            models.Index(fields=["unit", "created_at"], name="inventory_mov_unit_time_idx"),
            models.Index(fields=["kind", "created_at"], name="inventory_mov_kind_time_idx"),
            models.Index(
                fields=["shipment_ref", "kind"],
                condition=models.Q(shipment_ref__isnull=False),
                name="inventory_mov_shipment_idx",
            ),
            models.Index(
                fields=["reservation", "shipment_ref", "kind"],
                condition=models.Q(reservation__isnull=False),
                name="inventory_mov_res_shipment_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=MOVEMENT_KINDS),
                name="inventory_mov_kind_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1), name="inventory_mov_quantity_positive"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(pool__isnull=False, unit__isnull=True)
                    | models.Q(pool__isnull=True, unit__isnull=False)
                ),
                name="inventory_mov_exactly_one_source",
            ),
            models.CheckConstraint(
                condition=~models.Q(idempotency_key=""),
                name="inventory_mov_idempotency_nonempty",
            ),
        ]

    def __str__(self) -> str:
        return f"Movement {self.kind} q={self.quantity} [{self.idempotency_key}]"


class StockReconciliation(models.Model):
    """Physical count record; differences become correction movements."""

    id = models.BigAutoField(primary_key=True)
    inventory_item = models.ForeignKey(
        InventoryItem, on_delete=models.PROTECT, related_name="reconciliations"
    )
    pool = models.ForeignKey(
        StockPool,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reconciliations",
    )
    unit = models.ForeignKey(
        StockUnit,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reconciliations",
    )
    counted_quantity = models.PositiveBigIntegerField()
    recorded_quantity = models.PositiveBigIntegerField()
    difference = models.BigIntegerField()
    reason = models.TextField()
    actor_id = models.UUIDField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=160, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Reconciliation {self.pk} diff={self.difference}"

    class Meta:
        db_table = "inventory_stockreconciliation"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(pool__isnull=False, unit__isnull=True)
                    | models.Q(pool__isnull=True, unit__isnull=False)
                ),
                name="inventory_recon_exactly_one_source",
            ),
            models.CheckConstraint(condition=~models.Q(reason=""), name="inventory_recon_reason_required"),
            models.CheckConstraint(
                condition=~models.Q(idempotency_key=""),
                name="inventory_recon_idempotency_nonempty",
            ),
        ]


class InventoryShortfall(models.Model):
    """Recorded inability to commit/reallocate stock without ever going negative."""

    id = models.BigAutoField(primary_key=True)
    group = models.ForeignKey(
        StockReservationGroup,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="shortfalls",
    )
    order_ref = models.UUIDField(null=True, blank=True, db_index=True)
    inventory_item = models.ForeignKey(
        InventoryItem, on_delete=models.PROTECT, null=True, blank=True, related_name="shortfalls"
    )
    pool = models.ForeignKey(
        StockPool, on_delete=models.PROTECT, null=True, blank=True, related_name="shortfalls"
    )
    unit = models.ForeignKey(
        StockUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="shortfalls"
    )
    order_line_ref = models.UUIDField(null=True, blank=True)
    requested_quantity = models.PositiveBigIntegerField()
    reason = models.TextField()
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)

    class Meta:
        db_table = "inventory_inventoryshortfall"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(requested_quantity__gte=1),
                name="inventory_shortfall_quantity_positive",
            ),
            models.CheckConstraint(
                condition=~models.Q(reason=""), name="inventory_shortfall_reason_required"
            ),
        ]

    def __str__(self) -> str:
        return f"Shortfall {self.pk} order={self.order_ref} q={self.requested_quantity}"
