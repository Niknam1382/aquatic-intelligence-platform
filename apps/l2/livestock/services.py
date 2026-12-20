"""Livestock application services.

Single source of truth for animal biological identity and passport publication.
Inventory readiness/intake always calls inventory owning services.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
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
from apps.l0.jobs import outbox
from apps.l0.media.models import MediaAsset
from apps.l1.identity.capabilities import can
from apps.l2.inventory import services as inventory_services
from apps.l2.livestock.models import (
    ANIMAL_ACTIVE,
    BATCH_ACTIVE,
    BATCH_ARCHIVED,
    BATCH_DRAFT,
    PUBLICATION_DRAFT,
    PUBLICATION_PUBLISHED,
    PUBLICATION_UNPUBLISHED,
    VISIBILITY_INTERNAL,
    VISIBILITY_PUBLIC,
    HealthObservation,
    HoldingParameterLog,
    IndividualAnimal,
    LivestockBatch,
    PassportPublication,
)

CAP_VIEW = "livestock.view"
CAP_MANAGE = "livestock.manage"
CAP_PUBLISH = "livestock.publish"


def _actor(actor: Any, capability: str) -> uuid.UUID:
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
        module="livestock",
        source="web",
        metadata=metadata or {},
    )


def _event(event_type: str, *, aggregate_type: str, aggregate_id: uuid.UUID, payload: dict[str, Any]) -> None:
    outbox.publish(event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id, payload=payload)


def create_batch(
    *,
    actor: Any,
    entry_date: Any,
    public_code: str = "",
    species_ref: Any = None,
    product_ref: Any = None,
    variety: str = "",
    color: str = "",
    grade: str = "",
    origin_text: str = "",
    supplier_ref: str = "",
    supplier_price_rial: int | None = None,
    internal_notes: str = "",
    status: str = BATCH_ACTIVE,
) -> LivestockBatch:
    actor_id = _actor(actor, CAP_MANAGE)
    code = _clean(public_code, 64) or f"LB-{uuid.uuid4().hex[:8].upper()}"
    if status not in {BATCH_DRAFT, BATCH_ACTIVE, BATCH_ARCHIVED}:
        raise ValidationError("Invalid batch status.")
    price = None
    if supplier_price_rial not in (None, ""):
        try:
            price = int(supplier_price_rial)
        except (ValueError, TypeError) as exc:
            raise ValidationError("supplier_price_rial must be an integer.") from exc
        if price < 0:
            raise ValidationError("supplier_price_rial cannot be negative.")
    entry = _date(entry_date, "entry_date")
    with transaction.atomic():
        if LivestockBatch.objects.filter(public_code=code).exists():
            raise ConflictError("A livestock batch with this public_code already exists.")
        batch = LivestockBatch.objects.create(
            public_code=code,
            species_ref=_optional_uuid(species_ref, "species_ref"),
            product_ref=_optional_uuid(product_ref, "product_ref"),
            variety=_clean(variety, 120),
            color=_clean(color, 120),
            grade=_clean(grade, 64),
            origin_text=_clean(origin_text, 300),
            entry_date=entry,
            supplier_ref=_clean(supplier_ref, 200),
            supplier_price_rial=price,
            internal_notes=_clean(internal_notes, 2000),
            status=status,
            created_by=actor_id,
            updated_by=actor_id,
        )
        _event(
            "livestock.batch.created",
            aggregate_type="LivestockBatch",
            aggregate_id=batch.public_id,
            payload={
                "batch_id": str(batch.public_id),
                "public_code": batch.public_code,
                "species_ref": str(batch.species_ref) if batch.species_ref else None,
                "entry_date": batch.entry_date.isoformat(),
            },
        )
        _audit(
            actor_id=actor_id,
            action="livestock.batch.created",
            target_type="LivestockBatch",
            target_id=batch.public_id,
            metadata={"public_code": batch.public_code},
        )
    return batch


def update_batch(*, actor: Any, batch_id: Any, **fields: Any) -> LivestockBatch:
    actor_id = _actor(actor, CAP_MANAGE)
    batch_uuid = _uuid(batch_id, "batch_id")
    allowed = {
        "variety",
        "color",
        "grade",
        "origin_text",
        "supplier_ref",
        "internal_notes",
        "status",
    }
    with transaction.atomic():
        batch = LivestockBatch.objects.select_for_update().filter(public_id=batch_uuid).first()
        if batch is None:
            raise NotFoundError("Livestock batch not found.")
        for key, value in fields.items():
            if key not in allowed:
                raise ValidationError(f"Field {key} cannot be updated here.")
            if key == "status":
                if value not in {BATCH_DRAFT, BATCH_ACTIVE, BATCH_ARCHIVED}:
                    raise ValidationError("Invalid batch status.")
                batch.status = value
            elif key in {"supplier_ref"}:
                setattr(batch, key, _clean(value, 200))
            elif key == "internal_notes":
                batch.internal_notes = _clean(value, 2000)
            else:
                setattr(batch, key, _clean(value, 300 if key != "grade" else 64))
        batch.updated_by = actor_id
        batch.save()
        _audit(
            actor_id=actor_id,
            action="livestock.batch.updated",
            target_type="LivestockBatch",
            target_id=batch.public_id,
            metadata={"fields": sorted(fields.keys())},
        )
    return batch


def register_animal(
    *,
    actor: Any,
    product_ref: Any,
    batch: Any = None,
    public_code: str = "",
    species_ref: Any = None,
    variety: str = "",
    color: str = "",
    grade: str = "",
    initial_state: str = "quarantined",
    unit_cost_rial: int | None = None,
    notes: str = "",
) -> IndividualAnimal:
    """Create biological identity and the one matching StockUnit idempotently."""
    actor_id = _actor(actor, CAP_MANAGE)
    product_uuid = _uuid(product_ref, "product_ref")
    code = _clean(public_code, 64) or f"LA-{uuid.uuid4().hex[:8].upper()}"
    batch_instance: LivestockBatch | None = None
    if batch is not None:
        batch_uuid = _uuid(batch, "batch")
        batch_instance = LivestockBatch.objects.filter(public_id=batch_uuid).first()
        if batch_instance is None:
            raise NotFoundError("Livestock batch not found.")
    with transaction.atomic():
        existing = IndividualAnimal.objects.filter(public_code=code).first()
        if existing is not None:
            raise ConflictError("An animal with this public_code already exists.")
        animal = IndividualAnimal.objects.create(
            public_code=code,
            batch=batch_instance,
            species_ref=_optional_uuid(species_ref, "species_ref"),
            product_ref=product_uuid,
            variety=_clean(variety, 120),
            color=_clean(color, 120),
            grade=_clean(grade, 64),
            status=ANIMAL_ACTIVE,
            created_by=actor_id,
            updated_by=actor_id,
        )
        inventory_services.intake_unit(
            actor=actor,
            product_public_id=product_uuid,
            state=initial_state,
            animal_ref=animal.public_id,
            batch_ref=batch_instance.public_id if batch_instance else None,
            reason="Livestock animal registration",
            idempotency_key=f"livestock-animal:{animal.public_id}",
            unit_cost_rial=unit_cost_rial,
            notes=notes,
        )
        _audit(
            actor_id=actor_id,
            action="livestock.animal.registered",
            target_type="IndividualAnimal",
            target_id=animal.public_id,
            metadata={"public_code": animal.public_code, "initial_state": initial_state},
        )
    return animal


def add_health_observation(
    *,
    actor: Any,
    observation_date: Any,
    observation_type: str,
    description: str,
    animal: Any = None,
    batch: Any = None,
    visibility: str = VISIBILITY_INTERNAL,
) -> HealthObservation:
    actor_id = _actor(actor, CAP_MANAGE)
    if bool(animal) == bool(batch):
        raise ValidationError("Exactly one of animal or batch is required.")
    if visibility not in {VISIBILITY_INTERNAL, VISIBILITY_PUBLIC}:
        raise ValidationError("Invalid visibility.")
    obs_type = _clean(observation_type, 24)
    if obs_type not in {"observation", "treatment", "quarantine_check", "feeding", "behavior", "other"}:
        raise ValidationError("Invalid observation type.")
    text = _clean(description, 4000)
    if not text:
        raise ValidationError("Description is required.")
    animal_obj = None
    batch_obj = None
    if animal:
        animal_obj = IndividualAnimal.objects.filter(public_id=_uuid(animal, "animal")).first()
        if animal_obj is None:
            raise NotFoundError("Individual animal not found.")
    if batch:
        batch_obj = LivestockBatch.objects.filter(public_id=_uuid(batch, "batch")).first()
        if batch_obj is None:
            raise NotFoundError("Livestock batch not found.")
    with transaction.atomic():
        obs = HealthObservation.objects.create(
            animal=animal_obj,
            batch=batch_obj,
            observation_date=_date(observation_date, "observation_date"),
            observation_type=obs_type,
            description=text,
            visibility=visibility,
            actor_id=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="livestock.health_observation.created",
            target_type="HealthObservation",
            target_id=obs.public_id,
            metadata={"observation_type": obs_type, "visibility": visibility},
        )
    return obs


def add_holding_parameter(
    *,
    actor: Any,
    parameter: str,
    value: Any,
    recorded_at: Any,
    animal: Any = None,
    batch: Any = None,
    visibility: str = VISIBILITY_INTERNAL,
    notes: str = "",
) -> HoldingParameterLog:
    actor_id = _actor(actor, CAP_MANAGE)
    if bool(animal) == bool(batch):
        raise ValidationError("Exactly one of animal or batch is required.")
    if parameter not in {"temperature", "ph", "gh", "kh", "tds"}:
        raise ValidationError("Unsupported holding parameter.")
    if visibility not in {VISIBILITY_INTERNAL, VISIBILITY_PUBLIC}:
        raise ValidationError("Invalid visibility.")
    try:
        from decimal import Decimal, InvalidOperation

        numeric = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError("Parameter value must be numeric.") from exc
    if recorded_at in (None, ""):
        recorded = timezone.now()
    elif isinstance(recorded_at, datetime):
        recorded = recorded_at
    else:
        try:
            recorded = datetime.fromisoformat(str(recorded_at))
        except ValueError:
            recorded = timezone.now()
        if timezone.is_naive(recorded):
            recorded = timezone.make_aware(recorded)
    animal_obj = (
        IndividualAnimal.objects.filter(public_id=_uuid(animal, "animal")).first() if animal else None
    )
    batch_obj = LivestockBatch.objects.filter(public_id=_uuid(batch, "batch")).first() if batch else None
    if animal and animal_obj is None:
        raise NotFoundError("Individual animal not found.")
    if batch and batch_obj is None:
        raise NotFoundError("Livestock batch not found.")
    with transaction.atomic():
        log = HoldingParameterLog.objects.create(
            animal=animal_obj,
            batch=batch_obj,
            parameter=parameter,
            value=numeric,
            recorded_at=recorded,
            visibility=visibility,
            notes=_clean(notes, 300),
            actor_id=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="livestock.holding_parameter.recorded",
            target_type="HoldingParameterLog",
            target_id=log.public_id,
            metadata={"parameter": parameter, "visibility": visibility},
        )
    return log


def request_readiness(
    *,
    actor: Any,
    state: str,
    reason: str,
    animal: Any = None,
    batch: Any = None,
    quantity: int | None = None,
) -> Any:
    """Request a readiness change through inventory.services.set_readiness."""
    actor_id = _actor(actor, CAP_MANAGE)
    if bool(animal) == bool(batch):
        raise ValidationError("Exactly one of animal or batch is required.")
    animal_uuid = _uuid(animal, "animal") if animal else None
    batch_uuid = _uuid(batch, "batch") if batch else None
    if animal_uuid is not None and not IndividualAnimal.objects.filter(public_id=animal_uuid).exists():
        raise NotFoundError("Individual animal not found.")
    if batch_uuid is not None and not LivestockBatch.objects.filter(public_id=batch_uuid).exists():
        raise NotFoundError("Livestock batch not found.")
    with transaction.atomic():
        result = inventory_services.set_readiness(
            actor=actor,
            state=state,
            reason=reason,
            animal_ref=animal_uuid,
            batch_ref=batch_uuid,
            quantity=quantity,
            idempotency_key=f"livestock-readiness:{animal_uuid or batch_uuid}:{state}",
        )
        subject_id = animal_uuid if animal_uuid is not None else batch_uuid
        if subject_id is None:  # pragma: no cover - guarded above
            raise ValidationError("An animal or batch reference is required.")
        _event(
            "livestock.readiness.requested",
            aggregate_type="IndividualAnimal" if animal_uuid else "LivestockBatch",
            aggregate_id=subject_id,
            payload={
                "animal_id": str(animal_uuid) if animal_uuid else None,
                "batch_id": str(batch_uuid) if batch_uuid else None,
                "requested_state": state,
                "reason": _clean(reason, 300),
            },
        )
        _audit(
            actor_id=actor_id,
            action="livestock.readiness.requested",
            target_type="IndividualAnimal" if animal_uuid else "LivestockBatch",
            target_id=animal_uuid or batch_uuid,
            metadata={"requested_state": state},
        )
    return result


def publish_passport(
    *,
    actor: Any,
    animal: Any = None,
    batch: Any = None,
    public_origin_text: str = "",
    approved_media: list[Any] | None = None,
    species_ref: Any = None,
) -> PassportPublication:
    actor_id = _actor(actor, CAP_PUBLISH)
    if bool(animal) == bool(batch):
        raise ValidationError("Exactly one of animal or batch is required.")
    animal_obj = None
    batch_obj = None
    if animal:
        animal_obj = IndividualAnimal.objects.filter(public_id=_uuid(animal, "animal")).first()
        if animal_obj is None:
            raise NotFoundError("Individual animal not found.")
    if batch:
        batch_obj = LivestockBatch.objects.filter(public_id=_uuid(batch, "batch")).first()
        if batch_obj is None:
            raise NotFoundError("Livestock batch not found.")
    media_ids: list[str] = []
    for raw in approved_media or []:
        asset_uuid = _uuid(raw, "approved_media")
        asset = MediaAsset.objects.filter(public_id=asset_uuid, status=MediaAsset.STATUS_READY).first()
        if asset is None:
            raise NotFoundError("Approved media asset not found or not ready.")
        media_ids.append(str(asset.public_id))
    species_uuid = _optional_uuid(species_ref, "species_ref")
    if species_uuid is None:
        source = animal_obj or batch_obj
        species_uuid = source.species_ref if source else None
    with transaction.atomic():
        existing = PassportPublication.objects.select_for_update().filter(
            publication_state=PUBLICATION_PUBLISHED,
            animal=animal_obj,
            batch=batch_obj,
        )
        # Supersede previous publication by unpublishing it (audited), then create new.
        if existing.exists():
            existing.update(
                publication_state=PUBLICATION_UNPUBLISHED,
                unpublished_at=timezone.now(),
                updated_at=timezone.now(),
            )
        publication = PassportPublication.objects.create(
            animal=animal_obj,
            batch=batch_obj,
            species_ref=species_uuid,
            public_origin_text=_clean(public_origin_text, 300),
            approved_media=media_ids,
            publication_state=PUBLICATION_PUBLISHED,
            published_at=timezone.now(),
            published_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="livestock.passport.published",
            target_type="PassportPublication",
            target_id=publication.public_id,
            metadata={
                "subject_type": "animal" if animal_obj else "batch",
                "media_count": len(media_ids),
            },
        )
    return publication


def unpublish_passport(*, actor: Any, publication_id: Any) -> PassportPublication:
    actor_id = _actor(actor, CAP_PUBLISH)
    pub_uuid = _uuid(publication_id, "publication_id")
    with transaction.atomic():
        pub = PassportPublication.objects.select_for_update().filter(public_id=pub_uuid).first()
        if pub is None:
            raise NotFoundError("Passport publication not found.")
        if pub.publication_state == PUBLICATION_DRAFT:
            raise ConflictError("Draft publication cannot be unpublished.")
        pub.publication_state = PUBLICATION_UNPUBLISHED
        pub.unpublished_at = timezone.now()
        pub.save(update_fields=["publication_state", "unpublished_at", "updated_at"])
        _audit(
            actor_id=actor_id,
            action="livestock.passport.unpublished",
            target_type="PassportPublication",
            target_id=pub.public_id,
        )
    return pub
