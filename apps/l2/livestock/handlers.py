"""Livestock outbox handler: link inventory mortality to animal/batch."""

from __future__ import annotations

import uuid
from datetime import date

from apps.l0.audit import services as audit_services
from apps.l0.jobs.errors import PayloadValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler
from apps.l2.inventory import queries as inventory_queries
from apps.l2.livestock.models import (
    ANIMAL_ACTIVE,
    ANIMAL_DECEASED,
    HealthObservation,
    IndividualAnimal,
    LivestockBatch,
)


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
    quantity = int(detail.get("quantity") or 0)
    animal_ref = detail.get("animal_ref")
    batch_ref = detail.get("batch_ref")
    animal = IndividualAnimal.objects.filter(public_id=animal_ref).first() if animal_ref else None
    batch = (
        LivestockBatch.objects.filter(public_id=batch_ref).first() if batch_ref and animal is None else None
    )
    if animal is None and batch is None:
        return
    description = f"Mortality recorded in inventory (quantity {quantity})."
    if animal is not None:
        if animal.status == ANIMAL_ACTIVE:
            animal.status = ANIMAL_DECEASED
            animal.save(update_fields=["status", "updated_at"])
        HealthObservation.objects.get_or_create(
            source_movement_ref=movement_id,
            defaults={
                "animal": animal,
                "observation_date": date.today(),
                "observation_type": "other",
                "description": description,
                "visibility": "internal",
            },
        )
        audit_services.record(
            actor_type="job",
            action="livestock.mortality.linked",
            target_type="IndividualAnimal",
            target_public_id=str(animal.public_id),
            module="livestock",
            source="worker",
            metadata={"movement_id": str(movement_id), "quantity": quantity},
        )
        return
    assert batch is not None
    HealthObservation.objects.get_or_create(
        source_movement_ref=movement_id,
        defaults={
            "batch": batch,
            "observation_date": date.today(),
            "observation_type": "other",
            "description": description,
            "visibility": "internal",
        },
    )
    audit_services.record(
        actor_type="job",
        action="livestock.mortality.linked",
        target_type="LivestockBatch",
        target_public_id=str(batch.public_id),
        module="livestock",
        source="worker",
        metadata={"movement_id": str(movement_id), "quantity": quantity},
    )


def register() -> None:
    register_handler(
        "inventory.mortality_recorded",
        handle_inventory_mortality,
        name="livestock.handlers.inventory.mortality_recorded",
        replace=True,
    )
