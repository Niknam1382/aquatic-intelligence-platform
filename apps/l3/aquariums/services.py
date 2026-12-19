"""Owner-scoped aquarium profile and planner services (ADR-019 integration)."""

from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.l0.core.errors import NotFoundError, PermissionDeniedError, ValidationError
from apps.l2.catalog import queries as catalog_queries
from apps.l2.species import queries as species_queries
from apps.l3.aquariums.models import (
    AquariumEquipmentItem,
    AquariumParameterLog,
    AquariumPlanSnapshot,
    AquariumProfile,
    AquariumSpeciesItem,
)
from apps.l3.aquariums.queries import build_input_for_profile
from apps.l3.compatibility import services as compatibility_services


def _require_owner(owner: Any) -> Any:
    if (
        owner is None
        or not getattr(owner, "is_authenticated", False)
        or not getattr(owner, "is_active", False)
    ):
        raise PermissionDeniedError("Authentication is required.")
    return owner


def _uuid(value: Any, field: str = "identifier") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _decimal(value: Any, field: str, *, positive: bool = False) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(f"{field} must be numeric.") from exc
    if not number.is_finite():
        raise ValidationError(f"{field} must be finite.")
    if positive and number <= 0:
        raise ValidationError(f"{field} must be positive.")
    if abs(number) >= Decimal("100000000"):
        raise ValidationError(f"{field} is too large.")
    return number


def _profile_for_owner(owner: Any, profile_public_id: Any) -> AquariumProfile:
    user = _require_owner(owner)
    profile_uuid = _uuid(profile_public_id, "profile_id")
    profile = AquariumProfile.objects.filter(owner=user, public_id=profile_uuid).first()
    if profile is None:
        # Do not disclose other owners' profiles: always 404.
        raise NotFoundError("Aquarium profile not found.")
    return profile


def create_profile(
    *,
    owner: Any,
    name: str,
    length_cm: Any = None,
    width_cm: Any = None,
    height_cm: Any = None,
    volume_liters: Any = None,
    substrate: str = "",
    plants: str = "",
    equipment_notes: str = "",
    temperature_c: Any = None,
    ph: Any = None,
    gh: Any = None,
    kh: Any = None,
    tds: Any = None,
    notes: str = "",
) -> AquariumProfile:
    user = _require_owner(owner)
    clean_name = (name or "").strip()[:120]
    if not clean_name:
        raise ValidationError("Aquarium name is required.")
    length = _decimal(length_cm, "length_cm", positive=True)
    width = _decimal(width_cm, "width_cm", positive=True)
    height = _decimal(height_cm, "height_cm", positive=True)
    volume = _decimal(volume_liters, "volume_liters", positive=True)
    if volume is None and length is not None and width is not None and height is not None:
        volume = (length * width * height) / Decimal("1000")
    with transaction.atomic():
        profile = AquariumProfile.objects.create(
            owner=user,
            name=clean_name,
            length_cm=length,
            width_cm=width,
            height_cm=height,
            volume_liters=volume,
            substrate=(substrate or "").strip()[:200],
            plants=(plants or "").strip(),
            equipment_notes=(equipment_notes or "").strip(),
            temperature_c=_decimal(temperature_c, "temperature_c"),
            ph=_decimal(ph, "ph"),
            gh=_decimal(gh, "gh"),
            kh=_decimal(kh, "kh"),
            tds=_decimal(tds, "tds"),
            notes=(notes or "").strip(),
        )
    return profile


def update_profile(*, owner: Any, profile_public_id: Any, **fields: Any) -> AquariumProfile:
    profile = _profile_for_owner(owner, profile_public_id)
    with transaction.atomic():
        locked = AquariumProfile.objects.select_for_update().get(pk=profile.pk)
        if "name" in fields:
            name = (fields["name"] or "").strip()[:120]
            if not name:
                raise ValidationError("Aquarium name is required.")
            locked.name = name
        for key in ("length_cm", "width_cm", "height_cm", "volume_liters"):
            if key in fields:
                setattr(locked, key, _decimal(fields[key], key, positive=True))
        for key in ("temperature_c", "ph", "gh", "kh", "tds"):
            if key in fields:
                setattr(locked, key, _decimal(fields[key], key))
        for key, limit in (("substrate", 200), ("plants", None), ("equipment_notes", None), ("notes", None)):
            if key in fields:
                text = (fields[key] or "").strip()
                setattr(locked, key, text[:limit] if limit else text)
        if locked.volume_liters is None and locked.length_cm and locked.width_cm and locked.height_cm:
            locked.volume_liters = (locked.length_cm * locked.width_cm * locked.height_cm) / Decimal("1000")
        locked.save()
    return locked


def delete_profile(*, owner: Any, profile_public_id: Any) -> None:
    profile = _profile_for_owner(owner, profile_public_id)
    with transaction.atomic():
        locked = AquariumProfile.objects.select_for_update().get(pk=profile.pk)
        locked.delete()


def add_species(
    *, owner: Any, profile_public_id: Any, species_id: Any, count: int = 1
) -> AquariumSpeciesItem:
    profile = _profile_for_owner(owner, profile_public_id)
    species_uuid = _uuid(species_id, "species_id")
    species = species_queries.get_profile(species_uuid)
    if species is None or species.get("status") != "published":
        raise ValidationError("Only published species profiles can be added to an aquarium plan.")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1 or count > 10000:
        raise ValidationError("Count must be an integer between 1 and 10000.")
    with transaction.atomic():
        locked = AquariumProfile.objects.select_for_update().get(pk=profile.pk)
        item, _ = AquariumSpeciesItem.objects.update_or_create(
            profile=locked, species_public_id=species_uuid, defaults={"count": count}
        )
    return item


def remove_species(*, owner: Any, profile_public_id: Any, species_id: Any) -> None:
    profile = _profile_for_owner(owner, profile_public_id)
    species_uuid = _uuid(species_id, "species_id")
    with transaction.atomic():
        AquariumSpeciesItem.objects.filter(profile=profile, species_public_id=species_uuid).delete()


def add_equipment(
    *, owner: Any, profile_public_id: Any, name: str, equipment_type: str = "other", notes: str = ""
) -> AquariumEquipmentItem:
    profile = _profile_for_owner(owner, profile_public_id)
    clean_name = (name or "").strip()[:160]
    if not clean_name:
        raise ValidationError("Equipment name is required.")
    if equipment_type not in {code for code, _ in AquariumEquipmentItem.TYPE_CHOICES}:
        raise ValidationError("Unsupported equipment type.")
    return AquariumEquipmentItem.objects.create(
        profile=profile,
        name=clean_name,
        equipment_type=equipment_type,
        notes=(notes or "").strip()[:300],
    )


def add_parameter_log(
    *,
    owner: Any,
    profile_public_id: Any,
    temperature_c: Any = None,
    ph: Any = None,
    gh: Any = None,
    kh: Any = None,
    tds: Any = None,
    note: str = "",
    measured_at: Any = None,
) -> AquariumParameterLog:
    profile = _profile_for_owner(owner, profile_public_id)
    values = {
        "temperature_c": _decimal(temperature_c, "temperature_c"),
        "ph": _decimal(ph, "ph"),
        "gh": _decimal(gh, "gh"),
        "kh": _decimal(kh, "kh"),
        "tds": _decimal(tds, "tds"),
    }
    if all(value is None for value in values.values()):
        raise ValidationError("At least one water parameter value is required.")
    return AquariumParameterLog.objects.create(
        profile=profile,
        measured_at=measured_at or timezone.now(),
        note=(note or "").strip()[:300],
        **values,
    )


def _recommendations(
    profile: AquariumProfile, result: dict[str, Any], *, language: str
) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    selected_ids = [str(item.species_public_id) for item in profile.species_items.all()]
    selected_raw = [species_queries.get_profile(species_id) for species_id in selected_ids]
    selected_profiles: list[dict[str, Any]] = [item for item in selected_raw if item is not None]
    latest = profile.parameter_logs.order_by("-measured_at", "-id").first()
    water = {
        "temperature": float(latest.temperature_c)
        if latest and latest.temperature_c is not None
        else (float(profile.temperature_c) if profile.temperature_c is not None else None),
        "ph": float(latest.ph)
        if latest and latest.ph is not None
        else (float(profile.ph) if profile.ph is not None else None),
        "gh": float(latest.gh)
        if latest and latest.gh is not None
        else (float(profile.gh) if profile.gh is not None else None),
        "kh": float(latest.kh)
        if latest and latest.kh is not None
        else (float(profile.kh) if profile.kh is not None else None),
        "tds": float(latest.tds)
        if latest and latest.tds is not None
        else (float(profile.tds) if profile.tds is not None else None),
    }
    for parameter, value in water.items():
        if value is None:
            recommendations.append(
                {
                    "type": "measure_parameter",
                    "parameter": parameter,
                    "text_en": f"Record {parameter} for this aquarium so guidance can be checked.",
                    "text_fa": f"مقدار {parameter} آکواریوم را ثبت کنید تا راهنمایی قابل بررسی باشد.",
                }
            )
        else:
            for species in selected_profiles:
                bounds = (species.get("ranges") or {}).get(parameter)
                if bounds and not (bounds["min"] <= value <= bounds["max"]):
                    recommendations.append(
                        {
                            "type": "adjust_parameter",
                            "parameter": parameter,
                            "species_id": species["public_id"],
                            "scientific_name": species["scientific_name"],
                            "text_en": (
                                f"{parameter} is outside the recorded range for "
                                f"{species['scientific_name']}."
                            ),
                            "text_fa": (
                                f"مقدار {parameter} خارج از محدوده ثبت‌شده برای "
                                f"{species['scientific_name']} است."
                            ),
                        }
                    )
    # Species suggestions are also deterministic compatibility calls (no AI).
    if selected_ids:
        base_input = build_input_for_profile(profile)
        options = species_queries.list_published_profiles(language="fa" if language == "fa" else "en")
        suggestions: list[dict[str, Any]] = []
        for option in options:
            if option["public_id"] in selected_ids or option["public_id"] in {
                item["species_id"] for item in base_input["species"]
            }:
                continue
            candidate_input = {
                **base_input,
                "species": base_input["species"] + [{"species_id": option["public_id"], "count": 1}],
            }
            try:
                candidate = compatibility_services.evaluate(candidate_input, language=language, persist=False)
            except Exception:  # noqa: S112
                continue
            if candidate["result"] in {"compatible", "compatible_with_conditions"}:
                translation = option.get("translations", {}).get(language, {})
                suggestions.append(
                    {
                        "type": "suggested_species",
                        "species_id": option["public_id"],
                        "scientific_name": option["scientific_name"],
                        "common_name": translation.get("common_name", option["scientific_name"]),
                        "result": candidate["result"],
                        "rule_set_version": candidate["rule_set_version"],
                    }
                )
        recommendations.extend(suggestions[:3])
    for species_id in selected_ids:
        for product in catalog_queries.products_for_species(species_id, language=language):
            recommendations.append({"type": "related_product", "species_id": species_id, **product})
    return recommendations


def evaluate_profile(
    *, owner: Any, profile_public_id: Any, language: str = "fa", persist: bool = True
) -> dict[str, Any]:
    profile = _profile_for_owner(owner, profile_public_id)
    payload = build_input_for_profile(profile)
    if not payload["species"]:
        raise ValidationError("Add at least one species before evaluating the aquarium.")
    return compatibility_services.evaluate(payload, language=language, persist=persist)


def save_plan(*, owner: Any, profile_public_id: Any, language: str = "fa") -> AquariumPlanSnapshot:
    profile = _profile_for_owner(owner, profile_public_id)
    payload = build_input_for_profile(profile)
    if not payload["species"]:
        raise ValidationError("Add at least one species before saving a plan.")
    result = compatibility_services.evaluate(payload, language=language, persist=True)
    recommendations = _recommendations(profile, result, language=language)
    with transaction.atomic():
        locked = AquariumProfile.objects.select_for_update().get(pk=profile.pk)
        snapshot = AquariumPlanSnapshot.objects.create(
            profile=locked,
            profile_public_id=locked.public_id,
            profile_name=locked.name,
            rule_set_version=result["rule_set_version"],
            aggregate_result=result["result"],
            input_snapshot=result["input"],
            findings=result["findings"],
            recommendations=recommendations,
            species_snapshot=result["species_snapshot"],
        )
    return snapshot
