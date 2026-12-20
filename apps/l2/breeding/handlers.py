"""Breeding outbox handler: link inventory mortality to a breeding batch."""

from __future__ import annotations

import uuid

from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.jobs.errors import PayloadValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler
from apps.l2.breeding.models import BreedingBatch, MortalityRecord
from apps.l2.inventory import queries as inventory_queries


def handle_inventory_mortality(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    raw_id = payload.get("movement_id")
    try:
        movement_id = uuid.UUID(str(raw_id))
    except (ValueError, TypeError) as exc:
        raise PayloadValidationError("inventory.mortality_recorded requires movement_id UUID") from exc
    detail = inventory_queries.movement_detail(movement_id)
    if detail is None:
        raise PayloadValidationError("Mortality movement not found in inventory.")
    batch_ref = detail.get("batch_ref")
    if not batch_ref:
        return
    batch = BreedingBatch.objects.filter(public_id=batch_ref).first()
    if batch is None:
        return
    quantity = int(detail.get("quantity") or 0)
    if quantity < 1:
        return
    _, created = MortalityRecord.objects.get_or_create(
        source_movement_ref=movement_id,
        defaults={
            "batch": batch,
            "cycle": batch.cycle,
            "quantity": quantity,
            "recorded_at": timezone.now(),
            "note": "Linked from inventory mortality movement.",
        },
    )
    if created:
        audit_services.record(
            actor_type="job",
            action="breeding.mortality.linked",
            target_type="BreedingBatch",
            target_public_id=str(batch.public_id),
            module="breeding",
            source="worker",
            metadata={"movement_id": str(movement_id), "quantity": quantity},
        )


def register() -> None:
    register_handler(
        "inventory.mortality_recorded",
        handle_inventory_mortality,
        name="breeding.handlers.inventory.mortality_recorded",
        replace=True,
    )
