"""Breeding management records. Owns colonies, cycles, batches, cost facts.

Breeding never stores saleable stock quantities. A sale-ready batch maps to
one set of inventory StockPools through the inventory intake service only.
"""

from __future__ import annotations

import uuid

from django.db import models

CYCLE_PLANNED = "planned"
CYCLE_ACTIVE = "active"
CYCLE_COMPLETED = "completed"
CYCLE_CANCELLED = "cancelled"
CYCLE_STATUS_CHOICES = [
    (CYCLE_PLANNED, "Planned"),
    (CYCLE_ACTIVE, "Active"),
    (CYCLE_COMPLETED, "Completed"),
    (CYCLE_CANCELLED, "Cancelled"),
]

BATCH_GROWING = "growing"
BATCH_SALE_READY = "sale_ready"
BATCH_ARCHIVED = "archived"
BATCH_STATUS_CHOICES = [
    (BATCH_GROWING, "Growing"),
    (BATCH_SALE_READY, "Sale ready"),
    (BATCH_ARCHIVED, "Archived"),
]

COST_CATEGORIES = [
    ("food", "Food"),
    ("water", "Water"),
    ("electricity", "Electricity"),
    ("equipment", "Equipment"),
    ("labor", "Labor"),
    ("quarantine", "Quarantine"),
    ("substrate", "Substrate"),
    ("medication", "Medication"),
    ("other", "Other"),
]
DIRECT_OR_SHARED = [("direct", "Direct"), ("shared", "Shared")]
ALLOCATION_BASES = [
    ("per_animal", "Per animal"),
    ("per_tank_day", "Per tank day"),
    ("per_batch", "Per batch"),
    ("none", "None"),
]
PARAMETERS = [
    ("temperature", "Temperature (C)"),
    ("ph", "pH"),
    ("gh", "GH (dGH)"),
    ("kh", "KH (dKH)"),
    ("tds", "TDS (ppm)"),
    ("ammonia", "Ammonia"),
    ("nitrite", "Nitrite"),
    ("nitrate", "Nitrate"),
]


class Colony(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    name = models.CharField(max_length=200)
    species_ref = models.UUIDField(null=True, blank=True, db_index=True)
    source_text = models.CharField(max_length=300, blank=True)
    start_date = models.DateField()
    status = models.CharField(max_length=16, default="active")
    notes = models.TextField(blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "breeding_colony"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(name=""), name="breeding_colony_name_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "archived"]),
                name="breeding_colony_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class BreedingCycle(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    colony = models.ForeignKey(Colony, on_delete=models.PROTECT, related_name="cycles")
    name = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=CYCLE_STATUS_CHOICES, default=CYCLE_ACTIVE)
    notes = models.TextField(blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "breeding_cycle"
        ordering = ["-start_date", "-id"]
        indexes = [models.Index(fields=["colony", "status"], name="breeding_cycle_colony_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(name=""), name="breeding_cycle_name_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["planned", "active", "completed", "cancelled"]),
                name="breeding_cycle_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")),
                name="breeding_cycle_dates_ordered",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class BreedingBatch(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    cycle = models.ForeignKey(BreedingCycle, on_delete=models.PROTECT, related_name="batches")
    public_code = models.CharField(max_length=64, unique=True)
    species_ref = models.UUIDField(null=True, blank=True, db_index=True)
    product_ref = models.UUIDField(null=True, blank=True, db_index=True)
    entry_date = models.DateField()
    color = models.CharField(max_length=120, blank=True)
    grade = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=BATCH_STATUS_CHOICES, default=BATCH_GROWING)
    sale_ready_at = models.DateTimeField(null=True, blank=True)
    population_estimate = models.PositiveBigIntegerField(default=0)
    inventory_pool_ids = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "breeding_batch"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "entry_date"], name="breeding_batch_status_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(public_code=""), name="breeding_batch_code_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["growing", "sale_ready", "archived"]),
                name="breeding_batch_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.public_code


class ParentLink(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    batch = models.ForeignKey(BreedingBatch, on_delete=models.PROTECT, related_name="parent_links")
    role = models.CharField(max_length=24, default="parent")
    parent_label = models.CharField(max_length=200, blank=True)
    parent_animal_ref = models.UUIDField(null=True, blank=True)
    parent_colony = models.ForeignKey(
        Colony, on_delete=models.PROTECT, null=True, blank=True, related_name="parent_links"
    )
    notes = models.CharField(max_length=300, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "breeding_parentlink"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["sire", "dam", "parent", "unknown"]),
                name="breeding_parentlink_role_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(parent_animal_ref__isnull=False)
                    | models.Q(parent_colony__isnull=False)
                    | ~models.Q(parent_label="")
                ),
                name="breeding_parentlink_identity_required",
            ),
        ]


class SourceRecord(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    batch = models.ForeignKey(BreedingBatch, on_delete=models.PROTECT, related_name="source_records")
    source_type = models.CharField(max_length=24, default="colony")
    source_label = models.CharField(max_length=200, blank=True)
    supplier_ref = models.CharField(max_length=200, blank=True)
    acquired_date = models.DateField(null=True, blank=True)
    evidence_asset_ref = models.UUIDField(null=True, blank=True)
    notes = models.CharField(max_length=300, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "breeding_sourcerecord"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(source_type__in=["colony", "purchase", "donation", "other"]),
                name="breeding_source_type_valid",
            ),
        ]


class PopulationEstimate(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    batch = models.ForeignKey(BreedingBatch, on_delete=models.PROTECT, related_name="estimates")
    estimated_count = models.PositiveBigIntegerField()
    estimated_at = models.DateTimeField()
    note = models.CharField(max_length=300, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "breeding_populationestimate"
        ordering = ["-estimated_at", "-id"]
        indexes = [models.Index(fields=["batch", "estimated_at"], name="breeding_estimate_batch_idx")]


class BreedingCost(models.Model):
    """Raw raising-cost fact. No allocation is applied before ODD-25."""

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    cycle = models.ForeignKey(BreedingCycle, on_delete=models.PROTECT, related_name="costs")
    batch = models.ForeignKey(
        BreedingBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="costs"
    )
    cost_date = models.DateField()
    category = models.CharField(max_length=24, choices=COST_CATEGORIES)
    amount_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    direct_or_shared = models.CharField(max_length=12, choices=DIRECT_OR_SHARED)
    allocation_basis = models.CharField(  # noqa: DJ001
        max_length=24, choices=ALLOCATION_BASES, null=True, blank=True
    )
    evidence_asset_ref = models.UUIDField(null=True, blank=True)
    supplier_ref = models.CharField(max_length=200, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "breeding_cost"
        ordering = ["-cost_date", "-id"]
        indexes = [models.Index(fields=["cycle", "cost_date"], name="breeding_cost_cycle_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_rial__gte=1), name="breeding_cost_amount_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="breeding_cost_currency_irr"
            ),
            models.CheckConstraint(
                condition=models.Q(category__in=[c for c, _ in COST_CATEGORIES]),
                name="breeding_cost_category_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(direct_or_shared__in=["direct", "shared"]),
                name="breeding_cost_direct_or_shared_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(direct_or_shared="shared") | models.Q(allocation_basis__isnull=True),
                name="breeding_cost_shared_no_allocation",
            ),
        ]


class WaterParameterLog(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    cycle = models.ForeignKey(
        BreedingCycle, on_delete=models.PROTECT, null=True, blank=True, related_name="water_logs"
    )
    batch = models.ForeignKey(
        BreedingBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="water_logs"
    )
    parameter = models.CharField(max_length=16, choices=PARAMETERS)
    value = models.DecimalField(max_digits=10, decimal_places=3)
    recorded_at = models.DateTimeField()
    notes = models.CharField(max_length=300, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "breeding_waterparameterlog"
        ordering = ["-recorded_at", "-id"]
        indexes = [models.Index(fields=["batch", "parameter"], name="breeding_water_batch_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cycle__isnull=False) | models.Q(batch__isnull=False),
                name="breeding_water_target_required",
            ),
            models.CheckConstraint(
                condition=models.Q(parameter__in=[p for p, _ in PARAMETERS]),
                name="breeding_water_parameter_valid",
            ),
        ]


class MortalityRecord(models.Model):
    """Biological mortality fact; never changes inventory stock counters."""

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    batch = models.ForeignKey(BreedingBatch, on_delete=models.PROTECT, related_name="mortality_records")
    cycle = models.ForeignKey(
        BreedingCycle, on_delete=models.PROTECT, null=True, blank=True, related_name="mortality_records"
    )
    quantity = models.PositiveBigIntegerField()
    recorded_at = models.DateTimeField()
    note = models.CharField(max_length=300, blank=True)
    source_movement_ref = models.UUIDField(null=True, blank=True, unique=True, db_index=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "breeding_mortalityrecord"
        ordering = ["-recorded_at", "-id"]
        indexes = [models.Index(fields=["batch", "recorded_at"], name="breeding_mortality_batch_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gte=1), name="breeding_mortality_positive"),
        ]
