"""Breeding application services.

Sale-ready handoff calls inventory.services.intake_pools once with a stable
idempotency key. No stock quantity is stored here and no cost allocation is
computed before ODD-25.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import can
from apps.l2.breeding.models import (
    ALLOCATION_BASES,
    BATCH_GROWING,
    BATCH_SALE_READY,
    COST_CATEGORIES,
    CYCLE_ACTIVE,
    CYCLE_COMPLETED,
    CYCLE_PLANNED,
    BreedingBatch,
    BreedingCost,
    BreedingCycle,
    Colony,
    MortalityRecord,
    ParentLink,
    PopulationEstimate,
    SourceRecord,
    WaterParameterLog,
)
from apps.l2.inventory import services as inventory_services

CAP_VIEW = "breeding.view"
CAP_MANAGE = "breeding.manage"


def _actor(actor: Any, capability: str = CAP_MANAGE) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("Authentication is required.")
    if not can(actor, capability):
        raise PermissionDeniedError(f"Missing required capability: {capability}")
    return uuid.UUID(str(actor.public_id))


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _optional_uuid(value: Any, field: str) -> uuid.UUID | None:
    if value in (None, ""):
        return None
    return _uuid(value, field)


def _clean(value: Any, limit: int = 300) -> str:
    return str(value or "").strip()[:limit]


def _date(value: Any, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD).") from exc


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a positive integer.")
    try:
        number = int(value)
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be a positive integer.") from exc
    if number < 0:
        raise ValidationError(f"{field} cannot be negative.")
    return number


def _audit(
    *,
    actor_id: uuid.UUID,
    action: str,
    target_type: str,
    target_id: Any,
    metadata: dict[str, Any] | None = None,
) -> None:
    audit_services.record(
        actor_id=actor_id,
        actor_type="user",
        action=action,
        target_type=target_type,
        target_public_id=str(target_id),
        module="breeding",
        source="web",
        metadata=metadata or {},
    )


def _event(event_type: str, *, aggregate_type: str, aggregate_id: uuid.UUID, payload: dict[str, Any]) -> None:
    outbox.publish(event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id, payload=payload)


def create_colony(
    *,
    actor: Any,
    name: str,
    start_date: Any,
    species_ref: Any = None,
    source_text: str = "",
    notes: str = "",
) -> Colony:
    actor_id = _actor(actor)
    clean_name = _clean(name, 200)
    if not clean_name:
        raise ValidationError("Colony name is required.")
    with transaction.atomic():
        colony = Colony.objects.create(
            name=clean_name,
            species_ref=_optional_uuid(species_ref, "species_ref"),
            source_text=_clean(source_text, 300),
            start_date=_date(start_date, "start_date"),
            notes=_clean(notes, 2000),
            created_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="breeding.colony.created",
            target_type="Colony",
            target_id=colony.public_id,
        )
    return colony


def create_cycle(
    *,
    actor: Any,
    colony_id: Any,
    name: str,
    start_date: Any,
    status: str = CYCLE_ACTIVE,
    notes: str = "",
) -> BreedingCycle:
    actor_id = _actor(actor)
    colony_uuid = _uuid(colony_id, "colony_id")
    clean_name = _clean(name, 200)
    if not clean_name:
        raise ValidationError("Cycle name is required.")
    if status not in {CYCLE_PLANNED, CYCLE_ACTIVE, CYCLE_COMPLETED, "cancelled"}:
        raise ValidationError("Invalid cycle status.")
    with transaction.atomic():
        colony = Colony.objects.filter(public_id=colony_uuid).first()
        if colony is None:
            raise NotFoundError("Colony not found.")
        cycle = BreedingCycle.objects.create(
            colony=colony,
            name=clean_name,
            start_date=_date(start_date, "start_date"),
            status=status,
            notes=_clean(notes, 2000),
            created_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="breeding.cycle.created",
            target_type="BreedingCycle",
            target_id=cycle.public_id,
        )
    return cycle


def complete_cycle(*, actor: Any, cycle_id: Any, end_date: Any) -> BreedingCycle:
    actor_id = _actor(actor)
    cycle_uuid = _uuid(cycle_id, "cycle_id")
    with transaction.atomic():
        cycle = BreedingCycle.objects.select_for_update().filter(public_id=cycle_uuid).first()
        if cycle is None:
            raise NotFoundError("Breeding cycle not found.")
        if cycle.status in {CYCLE_COMPLETED, "cancelled"}:
            raise ConflictError("Cycle is already closed.")
        end = _date(end_date, "end_date")
        if end < cycle.start_date:
            raise ValidationError("Cycle end date cannot be before start date.")
        cycle.end_date = end
        cycle.status = CYCLE_COMPLETED
        cycle.save(update_fields=["end_date", "status", "updated_at"])
        _audit(
            actor_id=actor_id,
            action="breeding.cycle.completed",
            target_type="BreedingCycle",
            target_id=cycle.public_id,
        )
    return cycle


def create_batch(
    *,
    actor: Any,
    cycle_id: Any,
    entry_date: Any,
    public_code: str = "",
    species_ref: Any = None,
    product_ref: Any = None,
    color: str = "",
    grade: str = "",
    notes: str = "",
) -> BreedingBatch:
    actor_id = _actor(actor)
    cycle_uuid = _uuid(cycle_id, "cycle_id")
    code = _clean(public_code, 64) or f"BB-{uuid.uuid4().hex[:8].upper()}"
    with transaction.atomic():
        cycle = BreedingCycle.objects.filter(public_id=cycle_uuid).first()
        if cycle is None:
            raise NotFoundError("Breeding cycle not found.")
        if BreedingBatch.objects.filter(public_code=code).exists():
            raise ConflictError("A breeding batch with this public_code already exists.")
        batch = BreedingBatch.objects.create(
            cycle=cycle,
            public_code=code,
            species_ref=_optional_uuid(species_ref, "species_ref"),
            product_ref=_optional_uuid(product_ref, "product_ref"),
            entry_date=_date(entry_date, "entry_date"),
            color=_clean(color, 120),
            grade=_clean(grade, 64),
            notes=_clean(notes, 2000),
            created_by=actor_id,
        )
        SourceRecord.objects.create(
            batch=batch,
            source_type="colony",
            source_label=_clean(cycle.colony.name, 200),
            acquired_date=batch.entry_date,
            created_by=actor_id,
        )
        _event(
            "breeding.batch.created",
            aggregate_type="BreedingBatch",
            aggregate_id=batch.public_id,
            payload={
                "batch_id": str(batch.public_id),
                "public_code": batch.public_code,
                "cycle_id": str(cycle.public_id),
                "entry_date": batch.entry_date.isoformat(),
            },
        )
        _audit(
            actor_id=actor_id,
            action="breeding.batch.created",
            target_type="BreedingBatch",
            target_id=batch.public_id,
            metadata={"public_code": batch.public_code},
        )
    return batch


def link_parent(
    *,
    actor: Any,
    batch_id: Any,
    role: str = "parent",
    parent_label: str = "",
    parent_animal_ref: Any = None,
    parent_colony_id: Any = None,
    notes: str = "",
) -> ParentLink:
    actor_id = _actor(actor)
    batch_uuid = _uuid(batch_id, "batch_id")
    if role not in {"sire", "dam", "parent", "unknown"}:
        raise ValidationError("Invalid parent role.")
    animal_ref = _optional_uuid(parent_animal_ref, "parent_animal_ref")
    colony_obj = None
    if parent_colony_id:
        colony_obj = Colony.objects.filter(public_id=_uuid(parent_colony_id, "parent_colony_id")).first()
        if colony_obj is None:
            raise NotFoundError("Parent colony not found.")
    label = _clean(parent_label, 200)
    if animal_ref is None and colony_obj is None and not label:
        raise ValidationError("A parent identity (label, animal ref, or colony) is required.")
    with transaction.atomic():
        batch = BreedingBatch.objects.filter(public_id=batch_uuid).first()
        if batch is None:
            raise NotFoundError("Breeding batch not found.")
        link = ParentLink.objects.create(
            batch=batch,
            role=role,
            parent_label=label,
            parent_animal_ref=animal_ref,
            parent_colony=colony_obj,
            notes=_clean(notes, 300),
            created_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="breeding.parent_link.created",
            target_type="BreedingBatch",
            target_id=batch.public_id,
            metadata={"role": role},
        )
    return link


def record_estimate(
    *,
    actor: Any,
    batch_id: Any,
    estimated_count: Any,
    note: str = "",
    estimated_at: Any = None,
) -> PopulationEstimate:
    actor_id = _actor(actor)
    batch_uuid = _uuid(batch_id, "batch_id")
    count = _positive_int(estimated_count, "estimated_count")
    when = timezone.now() if estimated_at in (None, "") else estimated_at
    if not isinstance(when, datetime):
        try:
            when = datetime.fromisoformat(str(when))
        except ValueError as exc:
            raise ValidationError("estimated_at must be an ISO datetime.") from exc
        if timezone.is_naive(when):
            when = timezone.make_aware(when)
    with transaction.atomic():
        batch = BreedingBatch.objects.select_for_update().filter(public_id=batch_uuid).first()
        if batch is None:
            raise NotFoundError("Breeding batch not found.")
        estimate = PopulationEstimate.objects.create(
            batch=batch,
            estimated_count=count,
            estimated_at=when,
            note=_clean(note, 300),
            actor_id=actor_id,
        )
        batch.population_estimate = count
        batch.save(update_fields=["population_estimate", "updated_at"])
        _audit(
            actor_id=actor_id,
            action="breeding.population_estimate.recorded",
            target_type="BreedingBatch",
            target_id=batch.public_id,
            metadata={"estimated_count": count},
        )
    return estimate


def record_cost(
    *,
    actor: Any,
    cycle_id: Any,
    cost_date: Any,
    category: str,
    amount_rial: Any,
    direct_or_shared: str,
    batch_id: Any = None,
    allocation_basis: str | None = None,
    evidence_asset_ref: Any = None,
    supplier_ref: str = "",
) -> BreedingCost:
    """Store a raw cost fact. Shared costs never carry an allocation basis and
    no allocation is applied before ODD-25."""
    actor_id = _actor(actor)
    cycle_uuid = _uuid(cycle_id, "cycle_id")
    if category not in {c for c, _ in COST_CATEGORIES}:
        raise ValidationError("Invalid cost category.")
    if direct_or_shared not in {"direct", "shared"}:
        raise ValidationError("direct_or_shared must be direct or shared.")
    if direct_or_shared == "shared" and allocation_basis not in (None, ""):
        raise ValidationError("Shared costs must not carry an allocation basis before ODD-25.")
    if allocation_basis not in (None, "") and allocation_basis not in {b for b, _ in ALLOCATION_BASES}:
        raise ValidationError("Invalid allocation basis.")
    amount = _positive_int(amount_rial, "amount_rial")
    if amount < 1:
        raise ValidationError("amount_rial must be positive.")
    batch_obj = None
    if batch_id:
        batch_obj = BreedingBatch.objects.filter(public_id=_uuid(batch_id, "batch_id")).first()
        if batch_obj is None:
            raise NotFoundError("Breeding batch not found.")
    with transaction.atomic():
        cycle = BreedingCycle.objects.filter(public_id=cycle_uuid).first()
        if cycle is None:
            raise NotFoundError("Breeding cycle not found.")
        cost = BreedingCost.objects.create(
            cycle=cycle,
            batch=batch_obj,
            cost_date=_date(cost_date, "cost_date"),
            category=category,
            amount_rial=amount,
            currency_code="IRR",
            direct_or_shared=direct_or_shared,
            allocation_basis=allocation_basis or None,
            evidence_asset_ref=_optional_uuid(evidence_asset_ref, "evidence_asset_ref"),
            supplier_ref=_clean(supplier_ref, 200),
            actor_id=actor_id,
        )
        _event(
            "breeding.cost_recorded",
            aggregate_type="BreedingCost",
            aggregate_id=cost.public_id,
            payload={
                "cost_id": str(cost.public_id),
                "cycle_id": str(cycle.public_id),
                "batch_id": str(batch_obj.public_id) if batch_obj else None,
                "amount_rial": amount,
                "currency_code": "IRR",
                "category": category,
                "direct_or_shared": direct_or_shared,
            },
        )
        _audit(
            actor_id=actor_id,
            action="breeding.cost.recorded",
            target_type="BreedingCost",
            target_id=cost.public_id,
            metadata={"amount_rial": amount, "category": category},
        )
    return cost


def record_water_parameter(
    *,
    actor: Any,
    parameter: str,
    value: Any,
    recorded_at: Any = None,
    cycle_id: Any = None,
    batch_id: Any = None,
    notes: str = "",
) -> WaterParameterLog:
    actor_id = _actor(actor)
    if not cycle_id and not batch_id:
        raise ValidationError("A cycle or batch reference is required.")
    if parameter not in {"temperature", "ph", "gh", "kh", "tds", "ammonia", "nitrite", "nitrate"}:
        raise ValidationError("Unsupported water parameter.")
    try:
        numeric = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError("Parameter value must be numeric.") from exc
    when = recorded_at
    if not isinstance(when, datetime):
        if when in (None, ""):
            when = timezone.now()
        else:
            try:
                when = datetime.fromisoformat(str(when))
            except ValueError as exc:
                raise ValidationError("recorded_at must be an ISO datetime.") from exc
            if timezone.is_naive(when):
                when = timezone.make_aware(when)
    cycle_obj = (
        BreedingCycle.objects.filter(public_id=_uuid(cycle_id, "cycle_id")).first() if cycle_id else None
    )
    batch_obj = (
        BreedingBatch.objects.filter(public_id=_uuid(batch_id, "batch_id")).first() if batch_id else None
    )
    if cycle_id and cycle_obj is None:
        raise NotFoundError("Breeding cycle not found.")
    if batch_id and batch_obj is None:
        raise NotFoundError("Breeding batch not found.")
    with transaction.atomic():
        log = WaterParameterLog.objects.create(
            cycle=cycle_obj,
            batch=batch_obj,
            parameter=parameter,
            value=numeric,
            recorded_at=when,
            notes=_clean(notes, 300),
            actor_id=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="breeding.water_parameter.recorded",
            target_type="WaterParameterLog",
            target_id=log.public_id,
            metadata={"parameter": parameter},
        )
    return log


def record_mortality(
    *,
    actor: Any,
    batch_id: Any,
    quantity: Any,
    recorded_at: Any = None,
    note: str = "",
) -> MortalityRecord:
    """Record a biological mortality fact. Does not mutate inventory counters;
    stock loss is recorded through inventory owning services."""
    actor_id = _actor(actor)
    batch_uuid = _uuid(batch_id, "batch_id")
    qty = _positive_int(quantity, "quantity")
    if qty < 1:
        raise ValidationError("Mortality quantity must be positive.")
    when = recorded_at if isinstance(recorded_at, datetime) else timezone.now()
    with transaction.atomic():
        batch = BreedingBatch.objects.filter(public_id=batch_uuid).first()
        if batch is None:
            raise NotFoundError("Breeding batch not found.")
        record = MortalityRecord.objects.create(
            batch=batch,
            cycle=batch.cycle,
            quantity=qty,
            recorded_at=when,
            note=_clean(note, 300),
            actor_id=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="breeding.mortality.recorded",
            target_type="MortalityRecord",
            target_id=record.public_id,
            metadata={"quantity": qty},
        )
    return record


def mark_sale_ready(
    *,
    actor: Any,
    batch_id: Any,
    quantities_by_readiness_class: dict[str, int],
    product_ref: Any = None,
    location: str = "",
    notes: str = "",
) -> BreedingBatch:
    """Create exactly one canonical inventory pool set for a sale-ready batch."""
    actor_id = _actor(actor)
    batch_uuid = _uuid(batch_id, "batch_id")
    if not isinstance(quantities_by_readiness_class, dict) or not quantities_by_readiness_class:
        raise ValidationError("quantities_by_readiness_class must be a non-empty mapping.")
    product_uuid = _optional_uuid(product_ref, "product_ref")
    with transaction.atomic():
        batch = BreedingBatch.objects.select_for_update().filter(public_id=batch_uuid).first()
        if batch is None:
            raise NotFoundError("Breeding batch not found.")
        target_product = product_uuid or batch.product_ref
        if target_product is None:
            raise ValidationError("A product reference is required to create inventory stock.")
        if batch.status == BATCH_SALE_READY:
            # Idempotent: retries return the persisted pool set without new stock.
            return batch
        if batch.status != BATCH_GROWING:
            raise ConflictError(f"Batch in status {batch.status} cannot become sale ready.")
        pools = inventory_services.intake_pools(
            target_product,
            batch.public_id,
            quantities_by_readiness_class,
            idempotency_key=f"breeding-intake:{batch.public_id}",
            actor=actor,
            reason="Breeding batch sale-ready intake",
            location=_clean(location, 255),
            notes=_clean(notes, 500),
            unit_cost_rial=None,
        )
        batch.product_ref = target_product
        batch.inventory_pool_ids = [
            {"pool_id": pool.pk, "readiness_class": pool.readiness_class} for pool in pools
        ]
        batch.status = BATCH_SALE_READY
        batch.sale_ready_at = timezone.now()
        batch.save(
            update_fields=[
                "product_ref",
                "inventory_pool_ids",
                "status",
                "sale_ready_at",
                "updated_at",
            ]
        )
        _event(
            "breeding.batch.sale_ready",
            aggregate_type="BreedingBatch",
            aggregate_id=batch.public_id,
            payload={
                "batch_id": str(batch.public_id),
                "pool_ids": [pool.pk for pool in pools],
                "readiness_classes": sorted({pool.readiness_class for pool in pools}),
            },
        )
        _audit(
            actor_id=actor_id,
            action="breeding.batch.sale_ready",
            target_type="BreedingBatch",
            target_id=batch.public_id,
            metadata={"pool_count": len(pools)},
        )
    return batch
