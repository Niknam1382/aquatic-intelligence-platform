"""Canonical species read queries. Other modules read biological facts only through this module."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import Exists, OuterRef, Prefetch, Q

from apps.l0.core.search import normalize_text, tokenize
from apps.l2.species.models import (
    SpeciesParameterRange,
    SpeciesProfile,
    SpeciesProfileTranslation,
    SpeciesReference,
    SpeciesWarning,
)

PARAMETERS = ("temperature", "ph", "gh", "kh", "tds")


def _profile_payload(profile: SpeciesProfile) -> dict[str, Any]:
    ranges = {row.parameter: row for row in profile.parameter_ranges.all()}
    return {
        "public_id": str(profile.public_id),
        "scientific_name": profile.scientific_name,
        "status": profile.status,
        "version": profile.version,
        "taxonomy": {
            "kingdom": profile.kingdom,
            "phylum": profile.phylum,
            "class_name": profile.class_name,
            "order": profile.order_name,
            "family": profile.family,
            "genus": profile.genus,
        },
        "care_level": profile.care_level,
        "temperament": profile.temperament,
        "predation_risk": profile.predation_risk,
        "fin_nipping": profile.fin_nipping,
        "schooling": profile.schooling,
        "territorial": profile.territorial,
        "nocturnal": profile.nocturnal,
        "diet": profile.diet,
        "behavior": profile.behavior,
        "care_requirements": profile.care_requirements,
        "breeding_requirements": profile.breeding_requirements,
        "compatibility_notes": profile.compatibility_notes,
        "ranges": {
            param: {
                "min": float(ranges[param].min_value),
                "max": float(ranges[param].max_value),
            }
            for param in PARAMETERS
            if param in ranges
        },
        "references": [
            {
                "title": ref.title,
                "citation": ref.citation,
                "url": ref.url,
                "reliability_note": ref.reliability_note,
            }
            for ref in profile.references.all()
        ],
        "warnings": [
            {"severity": warning.severity, "language_code": warning.language_code, "message": warning.message}
            for warning in profile.warnings.all()
        ],
        "scientific_reviewed": profile.scientific_reviewed,
        "scientific_reviewer": profile.scientific_reviewer,
        "reviewed_at": profile.reviewed_at.isoformat() if profile.reviewed_at else None,
        "next_review_at": profile.next_review_at.isoformat() if profile.next_review_at else None,
        "translations": {
            t.language_code: {
                "common_name": t.common_name,
                "slug": t.slug,
                "description": t.description,
                "care_summary": t.care_summary,
            }
            for t in profile.translations.all()
        },
    }


def _base_queryset():
    return SpeciesProfile.objects.prefetch_related(
        "translations",
        Prefetch("parameter_ranges", queryset=SpeciesParameterRange.objects.order_by("parameter")),
        Prefetch("references", queryset=SpeciesReference.objects.order_by("id")),
        Prefetch("warnings", queryset=SpeciesWarning.objects.order_by("id")),
    )


def profile_exists(species_id: Any) -> bool:
    try:
        profile_uuid = uuid.UUID(str(species_id))
    except ValueError, TypeError, AttributeError:
        return False
    return SpeciesProfile.objects.filter(public_id=profile_uuid).exists()


def get_profile(species_id: Any) -> dict[str, Any] | None:
    """Canonical biological facts by public UUID, any lifecycle state (for rules/planner)."""
    try:
        profile_uuid = uuid.UUID(str(species_id))
    except ValueError, TypeError, AttributeError:
        return None
    profile = _base_queryset().filter(public_id=profile_uuid).first()
    return _profile_payload(profile) if profile else None


def get_published_profile(species_id: Any, *, language: str = "fa") -> dict[str, Any] | None:
    try:
        profile_uuid = uuid.UUID(str(species_id))
    except ValueError, TypeError, AttributeError:
        return None
    profile = _base_queryset().filter(public_id=profile_uuid, status=SpeciesProfile.STATUS_PUBLISHED).first()
    if profile is None:
        return None
    payload = _profile_payload(profile)
    if language not in payload["translations"]:
        return None
    payload["translation"] = payload["translations"][language]
    return payload


def get_profile_by_slug(language: str, slug: str) -> dict[str, Any] | None:
    profile = (
        _base_queryset()
        .filter(
            status=SpeciesProfile.STATUS_PUBLISHED,
            translations__language_code=language,
            translations__slug=slug,
        )
        .first()
    )
    if profile is None:
        return None
    payload = _profile_payload(profile)
    payload["translation"] = payload["translations"].get(language)
    if payload["translation"] is None:
        return None
    return payload


def list_published_profiles(
    *, language: str = "fa", query: str = "", limit: int = 100
) -> list[dict[str, Any]]:
    qs = _base_queryset().filter(
        status=SpeciesProfile.STATUS_PUBLISHED,
        translations__language_code=language,
    )
    text = (query or "").strip()[:100]
    tokens = tokenize(text)
    if text and not tokens:
        return []
    for token in tokens:
        qs = qs.filter(
            Exists(
                SpeciesProfileTranslation.objects.filter(
                    profile=OuterRef("pk"),
                    language_code=language,
                    search_text__contains=token,
                )
            )
            | Q(scientific_name__icontains=token)
        )
    profiles = list(qs.distinct().order_by("scientific_name")[: max(1, min(int(limit), 200))])
    normalized_query = normalize_text(text)
    scored = []
    for profile in profiles:
        payload = _profile_payload(profile)
        payload["translation"] = payload["translations"].get(language)
        if payload["translation"] is None:
            continue
        common_norm = normalize_text(payload["translation"]["common_name"])
        score = 0
        if normalized_query:
            if common_norm == normalized_query:
                score += 6
            elif common_norm.startswith(normalized_query):
                score += 4
            elif normalized_query in common_norm:
                score += 3
            if all(token in common_norm for token in tokens):
                score += 2
            if normalize_text(payload["scientific_name"]).startswith(normalized_query):
                score += 3
        scored.append((score, payload["scientific_name"], payload))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[: max(1, min(int(limit), 200))]]


def list_all_profiles(*, status: str | None = None) -> list[SpeciesProfile]:
    qs = SpeciesProfile.objects.prefetch_related("translations").order_by("-updated_at", "-id")
    if status:
        qs = qs.filter(status=status)
    return list(qs)


def get_profile_model(species_id: Any) -> SpeciesProfile | None:
    try:
        profile_uuid = uuid.UUID(str(species_id))
    except ValueError, TypeError, AttributeError:
        return None
    return SpeciesProfile.objects.filter(public_id=profile_uuid).first()
