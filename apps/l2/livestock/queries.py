"""Livestock read queries and the explicit public passport projection."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l2.inventory import queries as inventory_queries
from apps.l2.livestock.models import (
    PUBLICATION_PUBLISHED,
    HealthObservation,
    HoldingParameterLog,
    IndividualAnimal,
    LivestockBatch,
    PassportPublication,
)
from apps.l2.species import queries as species_queries


def _as_uuid(value: Any) -> uuid.UUID:
    return uuid.UUID(str(value))


def list_batches(*, limit: int = 100) -> list[LivestockBatch]:
    return list(LivestockBatch.objects.all().order_by("-created_at", "-id")[: max(1, min(limit, 200))])


def get_batch(batch_id: Any) -> LivestockBatch | None:
    try:
        return LivestockBatch.objects.filter(public_id=_as_uuid(batch_id)).first()
    except ValueError, TypeError:
        return None


def get_animal(animal_id: Any) -> IndividualAnimal | None:
    try:
        return IndividualAnimal.objects.select_related("batch").filter(public_id=_as_uuid(animal_id)).first()
    except ValueError, TypeError:
        return None


def list_animals(batch_id: Any = None, *, limit: int = 100) -> list[IndividualAnimal]:
    qs = IndividualAnimal.objects.select_related("batch").all()
    if batch_id is not None:
        qs = qs.filter(batch__public_id=_as_uuid(batch_id))
    return list(qs.order_by("-created_at", "-id")[: max(1, min(limit, 200))])


def list_health_observations(
    *, batch_id: Any = None, animal_id: Any = None, include_internal: bool = True
) -> list[HealthObservation]:
    qs = HealthObservation.objects.all()
    if batch_id is not None:
        qs = qs.filter(batch__public_id=_as_uuid(batch_id))
    if animal_id is not None:
        qs = qs.filter(animal__public_id=_as_uuid(animal_id))
    if not include_internal:
        qs = qs.filter(visibility="public")
    return list(qs.order_by("-observation_date", "-id"))


def list_parameter_logs(
    *, batch_id: Any = None, animal_id: Any = None, include_internal: bool = True
) -> list[HoldingParameterLog]:
    qs = HoldingParameterLog.objects.all()
    if batch_id is not None:
        qs = qs.filter(batch__public_id=_as_uuid(batch_id))
    if animal_id is not None:
        qs = qs.filter(animal__public_id=_as_uuid(animal_id))
    if not include_internal:
        qs = qs.filter(visibility="public")
    return list(qs.order_by("-recorded_at", "-id"))


def list_publications(*, limit: int = 100) -> list[PassportPublication]:
    return list(PassportPublication.objects.all().order_by("-created_at", "-id")[: max(1, min(limit, 200))])


def _species_public(species_ref: Any, language: str) -> dict[str, Any] | None:
    if not species_ref:
        return None
    try:
        profile = species_queries.get_published_profile(species_ref, language=language)
    except Exception:
        profile = None
    if not isinstance(profile, dict):
        return None
    translation = profile.get("translation") or {}
    return {
        "scientific_name": profile.get("scientific_name", ""),
        "common_name": translation.get("common_name", ""),
        "care_summary": translation.get("care_summary", ""),
    }


def inventory_status(publication: PassportPublication) -> dict[str, Any]:
    if publication.animal_id is not None:
        animal = publication.animal
        if animal is None:
            return {"unit_state": "not_registered", "available": False}
        unit = inventory_queries.stock_unit_for_animal(animal.public_id)
        return {
            "unit_state": unit.state if unit is not None else "not_registered",
            "available": bool(unit is not None and unit.state == "available"),
        }
    batch = publication.batch
    if batch is None:
        return {"unit_state": "not_registered", "available": False}
    return inventory_queries.batch_public_status(batch.public_id)


def public_passport(publication_id: Any, language: str = "fa") -> dict[str, Any] | None:
    """Explicit allowlist projection. Never serializes the full model."""
    try:
        pub_uuid = _as_uuid(publication_id)
    except ValueError, TypeError:
        return None
    publication = (
        PassportPublication.objects.select_related("animal", "animal__batch", "batch")
        .filter(public_id=pub_uuid, publication_state=PUBLICATION_PUBLISHED)
        .first()
    )
    if publication is None:
        return None
    if publication.animal_id is not None:
        animal = publication.animal
        if animal is None:
            return None
        parent_batch = animal.batch
        health_rows = list_health_observations(animal_id=animal.public_id, include_internal=False)
        param_rows = list_parameter_logs(animal_id=animal.public_id, include_internal=False)
        subject_code = animal.public_code
        entry_date = parent_batch.entry_date.isoformat() if parent_batch is not None else None
        variety, color, grade = animal.variety, animal.color, animal.grade
    else:
        batch = publication.batch
        if batch is None:
            return None
        health_rows = list_health_observations(batch_id=batch.public_id, include_internal=False)
        param_rows = list_parameter_logs(batch_id=batch.public_id, include_internal=False)
        subject_code = batch.public_code
        entry_date = batch.entry_date.isoformat()
        variety, color, grade = batch.variety, batch.color, batch.grade
    media = [
        f"/{language}/passport/{publication.public_id}/media/{asset_id}/"
        for asset_id in (publication.approved_media or [])
    ]
    return {
        "publication_id": str(publication.public_id),
        "published_at": publication.published_at.isoformat() if publication.published_at else None,
        "subject_type": "animal" if publication.animal_id is not None else "batch",
        "public_code": subject_code,
        "variety": variety,
        "color": color,
        "grade": grade,
        "origin_summary": publication.public_origin_text,
        "entry_date": entry_date,
        "species": _species_public(publication.species_ref, language),
        "health": [
            {
                "date": obs.observation_date.isoformat(),
                "type": obs.observation_type,
                "description": obs.description,
            }
            for obs in health_rows
        ],
        "holding_parameters": [
            {
                "parameter": log.parameter,
                "value": str(log.value),
                "recorded_at": log.recorded_at.isoformat(),
            }
            for log in param_rows
        ],
        "readiness": inventory_status(publication),
        "media": media,
    }
