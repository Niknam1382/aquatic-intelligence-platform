"""Owner-scoped aquarium queries. Every query filters by the authenticated owner."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l2.species import queries as species_queries
from apps.l3.aquariums.models import (
    AquariumEquipmentItem,
    AquariumParameterLog,
    AquariumPlanSnapshot,
    AquariumProfile,
    AquariumSpeciesItem,
)


def _owner_id(owner: Any) -> int | None:
    if (
        owner is None
        or not getattr(owner, "is_authenticated", False)
        or not getattr(owner, "is_active", False)
    ):
        return None
    return getattr(owner, "pk", None)


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError, TypeError, AttributeError:
        return None


def list_profiles(owner: Any) -> list[AquariumProfile]:
    owner_id = _owner_id(owner)
    if owner_id is None:
        return []
    return list(
        AquariumProfile.objects.filter(owner_id=owner_id)
        .prefetch_related("species_items", "equipment_items", "parameter_logs")
        .order_by("-updated_at", "-id")
    )


def get_profile_for_owner(owner: Any, profile_public_id: Any) -> AquariumProfile | None:
    owner_id = _owner_id(owner)
    profile_uuid = _uuid(profile_public_id)
    if owner_id is None or profile_uuid is None:
        return None
    return (
        AquariumProfile.objects.filter(owner_id=owner_id, public_id=profile_uuid)
        .prefetch_related("species_items", "equipment_items", "parameter_logs")
        .first()
    )


def list_plans_for_owner(owner: Any, profile_public_id: Any = None) -> list[AquariumPlanSnapshot]:
    owner_id = _owner_id(owner)
    if owner_id is None:
        return []
    qs = AquariumPlanSnapshot.objects.filter(profile__owner_id=owner_id)
    if profile_public_id:
        profile_uuid = _uuid(profile_public_id)
        if profile_uuid is None:
            return []
        qs = qs.filter(profile_public_id=profile_uuid)
    return list(qs.order_by("-created_at", "-id")[:50])


def profile_detail(owner: Any, profile: AquariumProfile, *, language: str = "fa") -> dict[str, Any]:
    species_items: list[dict[str, Any]] = []
    for item in profile.species_items.order_by("id"):
        profile_data = species_queries.get_profile(item.species_public_id)
        translation = (profile_data or {}).get("translations", {}).get(language, {})
        species_items.append(
            {
                "id": item.pk,
                "species_public_id": str(item.species_public_id),
                "count": item.count,
                "common_name": translation.get("common_name")
                or (profile_data or {}).get("scientific_name", str(item.species_public_id)),
                "scientific_name": (profile_data or {}).get("scientific_name", ""),
                "published": (profile_data or {}).get("status") == "published",
            }
        )
    return {
        "public_id": str(profile.public_id),
        "name": profile.name,
        "length_cm": profile.length_cm,
        "width_cm": profile.width_cm,
        "height_cm": profile.height_cm,
        "volume_liters": profile.volume_liters,
        "substrate": profile.substrate,
        "plants": profile.plants,
        "equipment_notes": profile.equipment_notes,
        "temperature_c": profile.temperature_c,
        "ph": profile.ph,
        "gh": profile.gh,
        "kh": profile.kh,
        "tds": profile.tds,
        "notes": profile.notes,
        "species_items": species_items,
        "equipment_items": list(profile.equipment_items.order_by("id")),
        "parameter_logs": list(profile.parameter_logs.order_by("-measured_at", "-id")[:20]),
        "plans": list(
            AquariumPlanSnapshot.objects.filter(profile=profile).order_by("-created_at", "-id")[:10]
        ),
    }


def build_input_for_profile(profile: AquariumProfile) -> dict[str, Any]:
    """Build compatibility input from canonical profile fields and latest parameter log."""
    latest_log = profile.parameter_logs.order_by("-measured_at", "-id").first()
    values = {
        "volume_liters": profile.volume_liters,
        "temperature_c": profile.temperature_c,
        "ph": profile.ph,
        "gh": profile.gh,
        "kh": profile.kh,
        "tds": profile.tds,
    }
    if latest_log is not None:
        for key in ("temperature_c", "ph", "gh", "kh", "tds"):
            log_value = getattr(latest_log, key)
            if log_value is not None:
                values[key] = log_value
    payload: dict[str, Any] = {
        "species": [
            {"species_id": str(item.species_public_id), "count": item.count}
            for item in profile.species_items.order_by("id")
        ]
    }
    for key, value in values.items():
        if value is not None:
            payload[key] = float(value)
    return payload


def species_item_rows(profile: AquariumProfile) -> list[AquariumSpeciesItem]:
    return list(profile.species_items.order_by("id"))


def equipment_rows(profile: AquariumProfile) -> list[AquariumEquipmentItem]:
    return list(profile.equipment_items.order_by("id"))


def parameter_rows(profile: AquariumProfile) -> list[AquariumParameterLog]:
    return list(profile.parameter_logs.order_by("-measured_at", "-id")[:20])
