"""Species profile write services: capability-checked, audited, workflow-controlled (ADR-020)."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import require_capability
from apps.l2.species.models import (
    SpeciesParameterRange,
    SpeciesProfile,
    SpeciesProfileTranslation,
    SpeciesReference,
    SpeciesWarning,
)

_SLUG_RE = re.compile(r"^[a-z0-9\u0600-\u06FF]+(?:-[a-z0-9\u0600-\u06FF]+)*$")
_RANGE_BOUNDS = {
    "temperature": (Decimal("-10"), Decimal("60")),
    "ph": (Decimal("0"), Decimal("14")),
    "gh": (Decimal("0"), Decimal("100000")),
    "kh": (Decimal("0"), Decimal("100000")),
    "tds": (Decimal("0"), Decimal("100000")),
}


def _actor_uuid(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _clean(value: Any, *, max_length: int | None = None) -> str:
    text = "" if value is None else str(value).strip()
    if max_length is not None:
        text = text[:max_length]
    return text


def _validate_slug(value: Any) -> str:
    text = _clean(value).lower()
    if not text or len(text) > 200 or not _SLUG_RE.match(text):
        raise ValidationError(
            "Slug must use lowercase ASCII or Persian letters, numbers, and single hyphens."
        )
    return text


def _profile_by_id(profile: SpeciesProfile | str | uuid.UUID) -> SpeciesProfile:
    if isinstance(profile, SpeciesProfile):
        return profile
    try:
        profile_uuid = uuid.UUID(str(profile))
    except (ValueError, TypeError, AttributeError) as exc:
        raise NotFoundError("Species profile not found.") from exc
    found = SpeciesProfile.objects.filter(public_id=profile_uuid).first()
    if found is None:
        raise NotFoundError("Species profile not found.")
    return found


def _audit(
    actor_uuid: uuid.UUID, action: str, profile: SpeciesProfile, metadata: dict[str, Any] | None = None
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_uuid,
        actor_type="user",
        target_type="SpeciesProfile",
        target_public_id=profile.public_id,
        module="species",
        metadata=metadata or {},
    )


def create_profile(
    *,
    actor: Any,
    scientific_name: str,
    genus: str = "",
    family: str = "",
    order_name: str = "",
    class_name: str = "",
    phylum: str = "",
    kingdom: str = "Animalia",
    care_level: str = "",
    temperament: str = "",
    predation_risk: str = "",
    fin_nipping: bool | None = None,
    schooling: bool | None = None,
    territorial: bool | None = None,
    nocturnal: bool | None = None,
    diet: str = "",
    behavior: str = "",
    care_requirements: str = "",
    breeding_requirements: str = "",
    compatibility_notes: str = "",
) -> SpeciesProfile:
    actor_uuid = _actor_uuid(actor, "species.create")
    name = _clean(scientific_name, max_length=200)
    if not name:
        raise ValidationError("Scientific name is required.")
    if SpeciesProfile.objects.filter(scientific_name=name).exists():
        raise ConflictError("A species profile with this scientific name already exists.")
    _validate_choice(care_level, {c for c, _ in SpeciesProfile.CARE_LEVEL_CHOICES}, "Care level")
    _validate_choice(temperament, {c for c, _ in SpeciesProfile.TEMPERAMENT_CHOICES}, "Temperament")
    _validate_choice(predation_risk, {c for c, _ in SpeciesProfile.PREDATION_CHOICES}, "Predation risk")
    try:
        with transaction.atomic():
            profile = SpeciesProfile.objects.create(
                scientific_name=name,
                genus=_clean(genus, max_length=120),
                family=_clean(family, max_length=120),
                order_name=_clean(order_name, max_length=120),
                class_name=_clean(class_name, max_length=120),
                phylum=_clean(phylum, max_length=120),
                kingdom=_clean(kingdom, max_length=120) or "Animalia",
                care_level=care_level,
                temperament=temperament,
                predation_risk=predation_risk,
                fin_nipping=fin_nipping,
                schooling=schooling,
                territorial=territorial,
                nocturnal=nocturnal,
                diet=_clean(diet),
                behavior=_clean(behavior),
                care_requirements=_clean(care_requirements),
                breeding_requirements=_clean(breeding_requirements),
                compatibility_notes=_clean(compatibility_notes),
                created_by=actor_uuid,
                updated_by=actor_uuid,
            )
            _audit(actor_uuid, "species.profile.created", profile, {"scientific_name": name})
    except IntegrityError as exc:
        raise ValidationError("The species profile conflicts with an existing record.") from exc
    return profile


def _validate_choice(value: str, allowed: set[str], label: str) -> None:
    if value and value not in allowed:
        raise ValidationError(f"{label} is not a valid option.")


def create_ai_suggestion(*, actor: Any, scientific_name: str, **fields: Any) -> SpeciesProfile:
    """AI-created species content is always a non-authoritative suggestion (ADR-020)."""
    actor_uuid = _actor_uuid(actor, "species.create")
    profile = create_profile(actor=actor, scientific_name=scientific_name, **fields)
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=profile.pk)
        locked.status = SpeciesProfile.STATUS_SUGGESTED
        locked.is_ai_assisted = True
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "is_ai_assisted", "updated_by", "updated_at"])
        _audit(
            actor_uuid, "species.ai_suggestion.created", locked, {"scientific_name": locked.scientific_name}
        )
    return locked


def update_profile(*, actor: Any, profile: SpeciesProfile | str | uuid.UUID, **fields: Any) -> SpeciesProfile:
    actor_uuid = _actor_uuid(actor, "species.edit")
    target = _profile_by_id(profile)
    allowed = {
        "scientific_name": 200,
        "genus": 120,
        "family": 120,
        "order_name": 120,
        "class_name": 120,
        "phylum": 120,
        "kingdom": 120,
        "care_level": None,
        "temperament": None,
        "predation_risk": None,
        "diet": None,
        "behavior": None,
        "care_requirements": None,
        "breeding_requirements": None,
        "compatibility_notes": None,
    }
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status in {SpeciesProfile.STATUS_PUBLISHED, SpeciesProfile.STATUS_ARCHIVED}:
            raise ValidationError(
                "Published or archived profiles cannot be edited; unpublish or create a new draft."
            )
        for key, value in fields.items():
            if key in {"fin_nipping", "schooling", "territorial", "nocturnal"}:
                setattr(locked, key, value)
            elif key in allowed:
                if key == "scientific_name":
                    name = _clean(value, max_length=200)
                    if not name:
                        raise ValidationError("Scientific name is required.")
                    if SpeciesProfile.objects.filter(scientific_name=name).exclude(pk=locked.pk).exists():
                        raise ConflictError("A species profile with this scientific name already exists.")
                    locked.scientific_name = name
                elif key == "care_level":
                    _validate_choice(
                        value or "", {c for c, _ in SpeciesProfile.CARE_LEVEL_CHOICES}, "Care level"
                    )
                    locked.care_level = value or ""
                elif key == "temperament":
                    _validate_choice(
                        value or "", {c for c, _ in SpeciesProfile.TEMPERAMENT_CHOICES}, "Temperament"
                    )
                    locked.temperament = value or ""
                elif key == "predation_risk":
                    _validate_choice(
                        value or "", {c for c, _ in SpeciesProfile.PREDATION_CHOICES}, "Predation risk"
                    )
                    locked.predation_risk = value or ""
                else:
                    limit = allowed[key]
                    setattr(locked, key, _clean(value, max_length=limit))
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save()
        _audit(actor_uuid, "species.profile.updated", locked, {"version": locked.version})
    return locked


def upsert_translation(
    *,
    actor: Any,
    profile: SpeciesProfile | str | uuid.UUID,
    language: str,
    common_name: str,
    slug: str,
    description: str = "",
    care_summary: str = "",
) -> SpeciesProfileTranslation:
    actor_uuid = _actor_uuid(actor, "species.edit")
    if language not in {"fa", "en"}:
        raise ValidationError("Unsupported language.")
    target = _profile_by_id(profile)
    clean_name = _clean(common_name, max_length=200)
    if not clean_name:
        raise ValidationError("Common name is required.")
    clean_slug = _validate_slug(slug)
    try:
        with transaction.atomic():
            locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
            if locked.status in {SpeciesProfile.STATUS_PUBLISHED, SpeciesProfile.STATUS_ARCHIVED}:
                raise ValidationError("Published or archived profiles cannot be edited.")
            if (
                SpeciesProfileTranslation.objects.filter(language_code=language, slug=clean_slug)
                .exclude(profile=locked)
                .exists()
            ):
                raise ConflictError("This slug is already used in the selected language.")
            translation, _ = SpeciesProfileTranslation.objects.update_or_create(
                profile=locked,
                language_code=language,
                defaults={
                    "common_name": clean_name,
                    "slug": clean_slug,
                    "description": _clean(description),
                    "care_summary": _clean(care_summary),
                },
            )
            locked.version += 1
            locked.updated_by = actor_uuid
            locked.save(update_fields=["version", "updated_by", "updated_at"])
            _audit(actor_uuid, "species.translation.updated", locked, {"language": language})
    except IntegrityError as exc:
        raise ValidationError("The translation conflicts with an existing record.") from exc
    return translation


def set_parameter_range(
    *,
    actor: Any,
    profile: SpeciesProfile | str | uuid.UUID,
    parameter: str,
    min_value: Any,
    max_value: Any,
    notes: str = "",
) -> SpeciesParameterRange:
    actor_uuid = _actor_uuid(actor, "species.edit")
    if parameter not in _RANGE_BOUNDS:
        raise ValidationError("Unsupported water parameter.")
    target = _profile_by_id(profile)
    try:
        lower = Decimal(str(min_value))
        upper = Decimal(str(max_value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("Range bounds must be numeric.") from exc
    if not lower.is_finite() or not upper.is_finite():
        raise ValidationError("Range bounds must be finite.")
    if lower > upper:
        raise ValidationError("Minimum cannot be greater than maximum.")
    low_bound, high_bound = _RANGE_BOUNDS[parameter]
    if lower < low_bound or upper > high_bound:
        raise ValidationError("Range is outside the physically valid bounds.")
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status in {SpeciesProfile.STATUS_PUBLISHED, SpeciesProfile.STATUS_ARCHIVED}:
            raise ValidationError("Published or archived profiles cannot be edited.")
        row, _ = SpeciesParameterRange.objects.update_or_create(
            profile=locked,
            parameter=parameter,
            defaults={"min_value": lower, "max_value": upper, "notes": _clean(notes, max_length=300)},
        )
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(update_fields=["version", "updated_by", "updated_at"])
        _audit(actor_uuid, "species.range.updated", locked, {"parameter": parameter})
    return row


def add_reference(
    *,
    actor: Any,
    profile: SpeciesProfile | str | uuid.UUID,
    title: str,
    citation: str = "",
    url: str = "",
    accessed_date: date | None = None,
    reliability_note: str = "",
    is_primary: bool = False,
) -> SpeciesReference:
    actor_uuid = _actor_uuid(actor, "species.edit")
    target = _profile_by_id(profile)
    clean_title = _clean(title, max_length=300)
    if not clean_title:
        raise ValidationError("Reference title is required.")
    if not _clean(citation) and not _clean(url):
        raise ValidationError("A reference must include a citation or URL.")
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status in {SpeciesProfile.STATUS_PUBLISHED, SpeciesProfile.STATUS_ARCHIVED}:
            raise ValidationError("Published or archived profiles cannot be edited.")
        ref = SpeciesReference.objects.create(
            profile=locked,
            title=clean_title,
            citation=_clean(citation),
            url=_clean(url),
            accessed_date=accessed_date,
            reliability_note=_clean(reliability_note, max_length=300),
            is_primary=bool(is_primary),
            created_by=actor_uuid,
        )
        _audit(actor_uuid, "species.reference.added", locked, {"title": clean_title})
    return ref


def add_warning(
    *,
    actor: Any,
    profile: SpeciesProfile | str | uuid.UUID,
    language: str,
    message: str,
    severity: str = "caution",
) -> SpeciesWarning:
    actor_uuid = _actor_uuid(actor, "species.edit")
    target = _profile_by_id(profile)
    if language not in {"fa", "en"}:
        raise ValidationError("Unsupported language.")
    if severity not in {"info", "caution", "danger"}:
        raise ValidationError("Unsupported warning severity.")
    clean_message = _clean(message)
    if not clean_message:
        raise ValidationError("Warning message is required.")
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status in {SpeciesProfile.STATUS_PUBLISHED, SpeciesProfile.STATUS_ARCHIVED}:
            raise ValidationError("Published or archived profiles cannot be edited.")
        warning = SpeciesWarning.objects.create(
            profile=locked, language_code=language, severity=severity, message=clean_message
        )
        _audit(actor_uuid, "species.warning.added", locked, {"severity": severity})
    return warning


def submit_for_review(*, actor: Any, profile: SpeciesProfile | str | uuid.UUID) -> SpeciesProfile:
    actor_uuid = _actor_uuid(actor, "species.edit")
    target = _profile_by_id(profile)
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status not in {SpeciesProfile.STATUS_DRAFT, SpeciesProfile.STATUS_SUGGESTED}:
            raise ValidationError("Only draft or suggested profiles can be submitted for review.")
        if not locked.translations.filter(language_code="fa").exists():
            raise ValidationError("A Persian translation is required before review.")
        locked.status = SpeciesProfile.STATUS_IN_REVIEW
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "version", "updated_by", "updated_at"])
        _audit(actor_uuid, "species.profile.submitted", locked)
    return locked


def review_approve(
    *,
    actor: Any,
    profile: SpeciesProfile | str | uuid.UUID,
    approve: bool = True,
    notes: str = "",
    next_review_at: datetime | None = None,
) -> SpeciesProfile:
    actor_uuid = _actor_uuid(actor, "species.review")
    target = _profile_by_id(profile)
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status != SpeciesProfile.STATUS_IN_REVIEW:
            raise ValidationError("Only profiles in review can be reviewed.")
        if locked.references.count() == 0:
            raise ValidationError("At least one source reference is required for review approval.")
        if approve:
            locked.status = SpeciesProfile.STATUS_APPROVED
            locked.reviewed_by = actor_uuid
            locked.reviewed_at = timezone.now()
            locked.next_review_at = next_review_at
        else:
            locked.status = SpeciesProfile.STATUS_DRAFT
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "next_review_at",
                "version",
                "updated_by",
                "updated_at",
            ]
        )
        _audit(
            actor_uuid,
            "species.profile.reviewed",
            locked,
            {"approved": bool(approve), "notes": _clean(notes, max_length=500)},
        )
    return locked


def mark_scientific_reviewed(
    *,
    actor: Any,
    profile: SpeciesProfile | str | uuid.UUID,
    scientific_reviewer: str,
    next_review_at: datetime | None = None,
) -> SpeciesProfile:
    """Scientific review is gated until ODD-09 defines reviewer and accepted sources."""
    actor_uuid = _actor_uuid(actor, "species.review")
    if not getattr(settings, "AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED", False):
        raise ValidationError(
            "Scientific review claims are disabled until ODD-09 defines the reviewer and accepted sources."
        )
    reviewer = _clean(scientific_reviewer, max_length=200)
    if not reviewer:
        raise ValidationError("A named scientific reviewer is required.")
    target = _profile_by_id(profile)
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status not in {SpeciesProfile.STATUS_APPROVED, SpeciesProfile.STATUS_IN_REVIEW}:
            raise ValidationError("Only reviewed profiles may record scientific review.")
        if locked.references.count() == 0:
            raise ValidationError("A sourced reference is required before scientific review.")
        locked.scientific_reviewed = True
        locked.scientific_reviewer = reviewer
        locked.reviewed_at = timezone.now()
        locked.reviewed_by = actor_uuid
        locked.next_review_at = next_review_at
        locked.updated_by = actor_uuid
        locked.save()
        _audit(actor_uuid, "species.profile.scientifically_reviewed", locked, {"reviewer": reviewer})
    return locked


def publish_profile(*, actor: Any, profile: SpeciesProfile | str | uuid.UUID) -> SpeciesProfile:
    actor_uuid = _actor_uuid(actor, "species.publish")
    target = _profile_by_id(profile)
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status != SpeciesProfile.STATUS_APPROVED:
            raise ValidationError("Only approved profiles can be published.")
        if not locked.reviewed_by or not locked.reviewed_at:
            raise ValidationError("Published profiles require a completed human review.")
        if not locked.translations.filter(language_code="fa").exists():
            raise ValidationError("A Persian translation is required before publication.")
        locked.status = SpeciesProfile.STATUS_PUBLISHED
        locked.published_at = timezone.now()
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "published_at", "updated_by", "updated_at"])
        outbox.publish(
            "species.profile.published",
            aggregate_type="SpeciesProfile",
            aggregate_id=locked.public_id,
            payload={"species_id": str(locked.public_id), "version": locked.version},
        )
        _audit(actor_uuid, "species.profile.published", locked, {"version": locked.version})
    return locked


def unpublish_profile(*, actor: Any, profile: SpeciesProfile | str | uuid.UUID) -> SpeciesProfile:
    actor_uuid = _actor_uuid(actor, "species.publish")
    target = _profile_by_id(profile)
    with transaction.atomic():
        locked = SpeciesProfile.objects.select_for_update().get(pk=target.pk)
        if locked.status != SpeciesProfile.STATUS_PUBLISHED:
            raise ValidationError("Only published profiles can be unpublished.")
        locked.status = SpeciesProfile.STATUS_ARCHIVED
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "updated_by", "updated_at"])
        outbox.publish(
            "species.profile.unpublished",
            aggregate_type="SpeciesProfile",
            aggregate_id=locked.public_id,
            payload={"species_id": str(locked.public_id), "version": locked.version},
        )
        _audit(actor_uuid, "species.profile.unpublished", locked)
    return locked
