"""Pure deterministic compatibility engine plus rule publication services (ADR-019).

Stored rules are data only. The evaluator interprets an explicit allowlist of
rule types and parameter keys. No eval/exec/SQL/expression evaluation is used.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import require_capability
from apps.l2.species import queries as species_queries
from apps.l3.compatibility.models import (
    RESULT_COMPATIBLE,
    RESULT_COMPATIBLE_WITH_CONDITIONS,
    RESULT_HIGH_RISK,
    RESULT_INCOMPATIBLE,
    RESULT_INSUFFICIENT,
    RULE_TYPE_CHOICES,
    CompatibilityEvaluation,
    CompatibilityRule,
    RuleSet,
    RuleSource,
)

SEVERITY_ORDER = {
    RESULT_COMPATIBLE: 0,
    RESULT_COMPATIBLE_WITH_CONDITIONS: 1,
    RESULT_HIGH_RISK: 2,
    RESULT_INCOMPATIBLE: 3,
}
PARAMETERS = ("temperature", "ph", "gh", "kh", "tds")
INPUT_PARAMETER_KEYS = {
    "temperature": "temperature_c",
    "ph": "ph",
    "gh": "gh",
    "kh": "kh",
    "tds": "tds",
    "volume_liters": "volume_liters",
}
INPUT_BOUNDS = {
    "volume_liters": (Decimal("0.1"), Decimal("1000000")),
    "temperature_c": (Decimal("-10"), Decimal("60")),
    "ph": (Decimal("0"), Decimal("14")),
    "gh": (Decimal("0"), Decimal("100000")),
    "kh": (Decimal("0"), Decimal("100000")),
    "tds": (Decimal("0"), Decimal("100000")),
}
BEHAVIOR_TRAITS = {"temperament", "predation_risk", "fin_nipping", "schooling", "territorial", "nocturnal"}
BEHAVIOR_OPERATORS = {"equals", "in", "not_in", "is_true", "is_false"}
CARE_RANK = {"easy": 0, "moderate": 1, "advanced": 2}
_ALLOWED_PARAM_KEYS = {
    "parameter_overlap": {"parameter"},
    "input_parameter": {"parameter", "required"},
    "environment_volume": {"min_liters", "per_species_liters"},
    "behavior_trait": {"subject_trait", "operator", "value", "values"},
    "care_level": {"max_level"},
}
_REQUIRED_PARAM_KEYS = {
    "parameter_overlap": {"parameter"},
    "input_parameter": {"parameter"},
    "environment_volume": {"min_liters"},
    "behavior_trait": {"subject_trait", "operator"},
    "care_level": {"max_level"},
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


def _validate_uuid(value: Any, field: str) -> uuid.UUID | None:
    if value in (None, ""):
        return None
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _number(value: Any, field: str) -> float:
    try:
        number = float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be numeric.") from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise ValidationError(f"{field} must be a finite number.")
    return number


def validate_rule_params(
    rule_type: str, params: Any, *, subject_species: Any = None, object_species: Any = None
) -> dict[str, Any]:
    """Validate declarative rule payloads against the allowlist; reject anything else."""
    if rule_type not in {code for code, _ in RULE_TYPE_CHOICES}:
        raise ValidationError("Unsupported rule type.")
    if not isinstance(params, dict):
        raise ValidationError("Rule params must be an object.")
    allowed = _ALLOWED_PARAM_KEYS[rule_type]
    unknown = set(params) - allowed
    if unknown:
        raise ValidationError(f"Rule params contain unsupported keys: {sorted(unknown)}")
    missing = _REQUIRED_PARAM_KEYS[rule_type] - set(params)
    if missing:
        raise ValidationError(f"Rule params are missing required keys: {sorted(missing)}")
    cleaned: dict[str, Any] = {}
    subject = _validate_uuid(subject_species, "subject_species")
    obj = _validate_uuid(object_species, "object_species")
    if rule_type == "parameter_overlap":
        if params["parameter"] not in PARAMETERS:
            raise ValidationError("parameter_overlap requires a water parameter.")
        if subject is None or obj is None:
            raise ValidationError("parameter_overlap requires subject_species and object_species.")
        cleaned = {"parameter": params["parameter"]}
    elif rule_type == "input_parameter":
        if params["parameter"] not in INPUT_PARAMETER_KEYS:
            raise ValidationError("input_parameter requires a supported parameter.")
        required = params.get("required", True)
        if not isinstance(required, bool):
            raise ValidationError("input_parameter required must be a boolean.")
        cleaned = {"parameter": params["parameter"], "required": required}
    elif rule_type == "environment_volume":
        min_liters = _number(params["min_liters"], "min_liters")
        if min_liters <= 0:
            raise ValidationError("min_liters must be positive.")
        cleaned = {"min_liters": min_liters}
        if "per_species_liters" in params:
            per = _number(params["per_species_liters"], "per_species_liters")
            if per < 0:
                raise ValidationError("per_species_liters cannot be negative.")
            cleaned["per_species_liters"] = per
    elif rule_type == "behavior_trait":
        if params["subject_trait"] not in BEHAVIOR_TRAITS:
            raise ValidationError("Unsupported behavior trait.")
        operator = params["operator"]
        if operator not in BEHAVIOR_OPERATORS:
            raise ValidationError("Unsupported behavior operator.")
        cleaned = {"subject_trait": params["subject_trait"], "operator": operator}
        if operator in {"equals", "in", "not_in"}:
            if operator == "equals":
                if "value" not in params or isinstance(params["value"], (dict, list)):
                    raise ValidationError("equals requires a scalar value.")
                cleaned["value"] = params["value"]
            else:
                values = params.get("values")
                if not isinstance(values, list) or not values or len(values) > 20:
                    raise ValidationError("in/not_in require a bounded value list.")
                if not all(isinstance(item, (str, bool, int, float)) for item in values):
                    raise ValidationError("Behavior values must be scalar.")
                cleaned["values"] = values
        elif "value" in params or "values" in params:
            raise ValidationError("is_true/is_false do not accept value/values.")
    elif rule_type == "care_level":
        if params["max_level"] not in CARE_RANK:
            raise ValidationError("max_level must be easy, moderate, or advanced.")
        cleaned = {"max_level": params["max_level"]}
    return cleaned


# ---------------------------------------------------------------------------
# Rule administration
# ---------------------------------------------------------------------------


def _audit(
    actor_uuid: uuid.UUID,
    action: str,
    target_type: str,
    target_id: Any,
    metadata: dict[str, Any] | None = None,
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_uuid,
        actor_type="user",
        target_type=target_type,
        target_public_id=target_id,
        module="compatibility",
        metadata=metadata or {},
    )


def create_rule_set(
    *,
    actor: Any,
    version: int | None = None,
    effective_from: Any = None,
    notes: str = "",
) -> RuleSet:
    actor_uuid = _actor_uuid(actor, "compatibility.manage")
    if version is None:
        latest = RuleSet.objects.order_by("-version").values_list("version", flat=True).first() or 0
        version = latest + 1
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValidationError("Rule set version must be a positive integer.")
    if RuleSet.objects.filter(version=version).exists():
        raise ConflictError("A rule set with this version already exists.")
    with transaction.atomic():
        rule_set = RuleSet.objects.create(
            version=version,
            status=RuleSet.STATUS_DRAFT,
            effective_from=effective_from or timezone.now(),
            notes=_clean(notes),
            created_by=actor_uuid,
        )
        _audit(actor_uuid, "compatibility.ruleset.created", "RuleSet", f"v{version}")
    return rule_set


def add_rule_source(
    *, actor: Any, rule_set: RuleSet, title: str, citation: str = "", url: str = ""
) -> RuleSource:
    actor_uuid = _actor_uuid(actor, "compatibility.manage")
    if rule_set.status != RuleSet.STATUS_DRAFT:
        raise ValidationError("Sources can only be added to draft rule sets.")
    clean_title = _clean(title, max_length=300)
    if not clean_title:
        raise ValidationError("Source title is required.")
    if not _clean(citation) and not _clean(url):
        raise ValidationError("A rule source must include a citation or URL.")
    with transaction.atomic():
        locked = RuleSet.objects.select_for_update().get(pk=rule_set.pk)
        source = RuleSource.objects.create(
            rule_set=locked,
            title=clean_title,
            citation=_clean(citation),
            url=_clean(url),
            created_by=actor_uuid,
        )
        _audit(actor_uuid, "compatibility.rulesource.added", "RuleSet", f"v{locked.version}")
    return source


def add_rule(
    *,
    actor: Any,
    rule_set: RuleSet,
    code: str,
    rule_type: str,
    severity: str,
    message_fa: str,
    params: dict[str, Any] | None = None,
    subject_species: Any = None,
    object_species: Any = None,
    message_en: str = "",
    evidence_reference: str = "",
    enabled: bool = True,
) -> CompatibilityRule:
    actor_uuid = _actor_uuid(actor, "compatibility.manage")
    if rule_set.status != RuleSet.STATUS_DRAFT:
        raise ValidationError("Rules can only be added to draft rule sets.")
    clean_code = _clean(code, max_length=80).lower()
    if not clean_code:
        raise ValidationError("Rule code is required.")
    if severity not in SEVERITY_ORDER:
        raise ValidationError("Rule severity is not a valid outcome severity.")
    if not _clean(message_fa):
        raise ValidationError("A Persian message is required.")
    if CompatibilityRule.objects.filter(rule_set=rule_set, code=clean_code).exists():
        raise ConflictError("A rule with this code already exists in the rule set.")
    cleaned_params = validate_rule_params(
        rule_type, params or {}, subject_species=subject_species, object_species=object_species
    )
    subject_uuid = _validate_uuid(subject_species, "subject_species")
    object_uuid = _validate_uuid(object_species, "object_species")
    if subject_uuid is not None and not species_queries.profile_exists(subject_uuid):
        raise ValidationError("subject_species does not reference a species profile.")
    if object_uuid is not None and not species_queries.profile_exists(object_uuid):
        raise ValidationError("object_species does not reference a species profile.")
    try:
        with transaction.atomic():
            locked = RuleSet.objects.select_for_update().get(pk=rule_set.pk)
            if locked.status != RuleSet.STATUS_DRAFT:
                raise ValidationError("Rules can only be added to draft rule sets.")
            rule = CompatibilityRule.objects.create(
                rule_set=locked,
                code=clean_code,
                rule_type=rule_type,
                subject_species=subject_uuid,
                object_species=object_uuid,
                params=cleaned_params,
                severity=severity,
                message_fa=_clean(message_fa),
                message_en=_clean(message_en),
                evidence_reference=_clean(evidence_reference, max_length=300),
                enabled=bool(enabled),
                created_by=actor_uuid,
            )
            _audit(
                actor_uuid,
                "compatibility.rule.added",
                "RuleSet",
                f"v{locked.version}",
                {"code": clean_code, "rule_type": rule_type},
            )
    except Exception as exc:
        if isinstance(exc, (ValidationError, ConflictError)):
            raise
        raise ValidationError("The rule conflicts with an existing record.") from exc
    return rule


def publish_rule_set(*, actor: Any, rule_set: RuleSet) -> RuleSet:
    actor_uuid = _actor_uuid(actor, "compatibility.publish")
    with transaction.atomic():
        locked = RuleSet.objects.select_for_update().get(pk=rule_set.pk)
        if locked.status != RuleSet.STATUS_DRAFT:
            raise ValidationError("Only draft rule sets can be published.")
        rules = list(locked.rules.all())
        if not rules:
            raise ValidationError("A rule set must contain at least one rule before publication.")
        if not locked.sources.exists():
            raise ValidationError("A rule set must include at least one source before publication.")
        for rule in rules:
            if rule.enabled:
                validate_rule_params(
                    rule.rule_type,
                    rule.params,
                    subject_species=rule.subject_species,
                    object_species=rule.object_species,
                )
        now = timezone.now()
        locked.status = RuleSet.STATUS_PUBLISHED
        locked.published_by = actor_uuid
        locked.published_at = now
        if locked.effective_from > now:
            locked.effective_from = now
        locked.save(update_fields=["status", "published_by", "published_at", "effective_from", "updated_at"])
        outbox.publish(
            "compatibility.ruleset.published",
            aggregate_type="RuleSet",
            aggregate_id=_ruleset_aggregate_id(locked),
            payload={"version": locked.version},
        )
        _audit(actor_uuid, "compatibility.ruleset.published", "RuleSet", f"v{locked.version}")
    return locked


def _ruleset_aggregate_id(rule_set: RuleSet) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"aip:compatibility:ruleset:{rule_set.version}")


def archive_rule_set(*, actor: Any, rule_set: RuleSet) -> RuleSet:
    actor_uuid = _actor_uuid(actor, "compatibility.publish")
    with transaction.atomic():
        locked = RuleSet.objects.select_for_update().get(pk=rule_set.pk)
        if locked.status != RuleSet.STATUS_PUBLISHED:
            raise ValidationError("Only published rule sets can be archived.")
        locked.status = RuleSet.STATUS_ARCHIVED
        locked.save(update_fields=["status", "updated_at"])
        _audit(actor_uuid, "compatibility.ruleset.archived", "RuleSet", f"v{locked.version}")
    return locked


# ---------------------------------------------------------------------------
# Pure evaluation
# ---------------------------------------------------------------------------


def normalize_input(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("Compatibility input must be an object.")
    species_raw = payload.get("species")
    if not isinstance(species_raw, list):
        raise ValidationError("species must be a list.")
    species: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in species_raw:
        if not isinstance(item, dict):
            raise ValidationError("Each species entry must be an object.")
        raw_id = item.get("species_id")
        try:
            species_uuid = str(uuid.UUID(str(raw_id)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValidationError("species_id must be a UUID.") from exc
        if species_uuid in seen:
            raise ValidationError("Duplicate species entries are not allowed.")
        seen.add(species_uuid)
        count = item.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1 or count > 10000:
            raise ValidationError("count must be an integer between 1 and 10000.")
        species.append({"species_id": species_uuid, "count": count})
    result: dict[str, Any] = {"species": species}
    for key, (low, high) in INPUT_BOUNDS.items():
        if key in payload and payload[key] not in (None, ""):
            value = _number(payload[key], key)
            if value < float(low) or value > float(high):
                raise ValidationError(f"{key} is outside the physically valid range.")
            result[key] = value
    return result


def _finding(
    rule: CompatibilityRule,
    rule_set_version: int,
    severity: str,
    explanation: str,
    *,
    insufficient: bool = False,
    parameters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "rule_id": rule.pk,
        "rule_code": rule.code,
        "rule_version": rule_set_version,
        "severity": severity,
        "insufficient": insufficient,
        "explanation_key": rule.code,
        "explanation": explanation,
        "evidence_reference": rule.evidence_reference,
        "parameters": parameters or {},
    }


def _profile_ranges(profile: dict[str, Any]) -> dict[str, tuple[float, float]]:
    ranges: dict[str, tuple[float, float]] = {}
    for param, bounds in (profile.get("ranges") or {}).items():
        ranges[param] = (float(bounds["min"]), float(bounds["max"]))
    return ranges


def _evaluate_rule(
    rule: CompatibilityRule,
    *,
    rule_set_version: int,
    input_data: dict[str, Any],
    profiles: dict[str, dict[str, Any]],
    language: str,
) -> list[dict[str, Any]]:
    explanation = rule.message_en if language == "en" and rule.message_en else rule.message_fa
    params = rule.params or {}
    findings: list[dict[str, Any]] = []
    species_entries = input_data["species"]
    total_count = sum(entry["count"] for entry in species_entries)
    subject_ids = (
        [str(rule.subject_species)]
        if rule.subject_species
        else [entry["species_id"] for entry in species_entries]
    )
    if rule.subject_species and str(rule.subject_species) not in {e["species_id"] for e in species_entries}:
        return findings
    try:
        if rule.rule_type == "parameter_overlap":
            subject_profile = profiles.get(str(rule.subject_species))
            object_profile = profiles.get(str(rule.object_species))
            if not subject_profile or not object_profile:
                return findings
            param = params["parameter"]
            subject_range = _profile_ranges(subject_profile).get(param)
            object_range = _profile_ranges(object_profile).get(param)
            if subject_range is None or object_range is None:
                findings.append(
                    _finding(
                        rule,
                        rule_set_version,
                        rule.severity,
                        explanation,
                        insufficient=True,
                        parameters={"parameter": param},
                    )
                )
                return findings
            if max(subject_range[0], object_range[0]) > min(subject_range[1], object_range[1]):
                findings.append(
                    _finding(
                        rule,
                        rule_set_version,
                        rule.severity,
                        explanation,
                        parameters={
                            "parameter": param,
                            "subject_range": list(subject_range),
                            "object_range": list(object_range),
                        },
                    )
                )
        elif rule.rule_type == "input_parameter":
            parameter = params["parameter"]
            key = INPUT_PARAMETER_KEYS[parameter]
            provided = input_data.get(key)
            required = bool(params.get("required", True))
            for species_entry in species_entries:
                species_id = species_entry["species_id"]
                if str(rule.subject_species) and str(rule.subject_species) != species_id:
                    continue
                profile = profiles.get(species_id)
                if profile is None:
                    continue
                if parameter == "volume_liters":
                    continue
                species_range = _profile_ranges(profile).get(parameter)
                if species_range is None or provided is None:
                    if required:
                        findings.append(
                            _finding(
                                rule,
                                rule_set_version,
                                rule.severity,
                                explanation,
                                insufficient=True,
                                parameters={
                                    "parameter": parameter,
                                    "missing": "input" if provided is None else "species_range",
                                },
                            )
                        )
                    continue
                if float(provided) < species_range[0] or float(provided) > species_range[1]:
                    findings.append(
                        _finding(
                            rule,
                            rule_set_version,
                            rule.severity,
                            explanation,
                            parameters={
                                "parameter": parameter,
                                "provided": float(provided),
                                "species_range": list(species_range),
                                "species_id": species_id,
                            },
                        )
                    )
        elif rule.rule_type == "environment_volume":
            volume = input_data.get("volume_liters")
            required_liters = float(params["min_liters"])
            if "per_species_liters" in params:
                required_liters = max(required_liters, float(params["per_species_liters"]) * total_count)
            if volume is None:
                findings.append(
                    _finding(
                        rule,
                        rule_set_version,
                        rule.severity,
                        explanation,
                        insufficient=True,
                        parameters={"required_liters": required_liters},
                    )
                )
            elif float(volume) < required_liters:
                findings.append(
                    _finding(
                        rule,
                        rule_set_version,
                        rule.severity,
                        explanation,
                        parameters={"provided_liters": float(volume), "required_liters": required_liters},
                    )
                )
        elif rule.rule_type == "behavior_trait":
            trait = params["subject_trait"]
            operator = params["operator"]
            for species_id in subject_ids:
                profile = profiles.get(species_id)
                if profile is None:
                    continue
                value = profile.get(trait)
                if value is None or value == "":
                    findings.append(
                        _finding(
                            rule,
                            rule_set_version,
                            rule.severity,
                            explanation,
                            insufficient=True,
                            parameters={"trait": trait, "species_id": species_id},
                        )
                    )
                    continue
                matched = False
                if operator == "is_true":
                    matched = value is True
                elif operator == "is_false":
                    matched = value is False
                elif operator == "equals":
                    matched = value == params.get("value")
                elif operator == "in":
                    matched = value in params.get("values", [])
                elif operator == "not_in":
                    matched = value not in params.get("values", [])
                if matched:
                    findings.append(
                        _finding(
                            rule,
                            rule_set_version,
                            rule.severity,
                            explanation,
                            parameters={"trait": trait, "value": value, "species_id": species_id},
                        )
                    )
        elif rule.rule_type == "care_level":
            max_level = params["max_level"]
            max_rank = CARE_RANK[max_level]
            for species_id in subject_ids:
                profile = profiles.get(species_id)
                if profile is None:
                    continue
                level = profile.get("care_level") or ""
                if level not in CARE_RANK:
                    findings.append(
                        _finding(
                            rule,
                            rule_set_version,
                            rule.severity,
                            explanation,
                            insufficient=True,
                            parameters={"species_id": species_id, "missing": "care_level"},
                        )
                    )
                    continue
                if CARE_RANK[level] > max_rank:
                    findings.append(
                        _finding(
                            rule,
                            rule_set_version,
                            rule.severity,
                            explanation,
                            parameters={
                                "species_id": species_id,
                                "care_level": level,
                                "max_level": max_level,
                            },
                        )
                    )
    except KeyError, TypeError, ValueError:
        findings.append(
            _finding(rule, rule_set_version, rule.severity, explanation, insufficient=True, parameters=params)
        )
    return findings


def _select_rule_set(*, version: int | None = None) -> RuleSet | None:
    if version is not None:
        return RuleSet.objects.filter(
            version=version, status__in=[RuleSet.STATUS_PUBLISHED, RuleSet.STATUS_ARCHIVED]
        ).first()
    now = timezone.now()
    return (
        RuleSet.objects.filter(status=RuleSet.STATUS_PUBLISHED, effective_from__lte=now)
        .order_by("-version")
        .first()
    )


def evaluate(
    payload: dict[str, Any],
    *,
    rule_set_version: int | None = None,
    language: str = "fa",
    persist: bool = True,
) -> dict[str, Any]:
    """Evaluate compatibility deterministically.

    The input is normalized and validated. Results are identical for the same
    input and rule-set version; persisted evaluations keep their rule version
    so later rule changes do not rewrite historical results.
    """
    if language not in {"fa", "en"}:
        language = "fa"
    input_data = normalize_input(payload)
    input_hash = hashlib.sha256(
        json.dumps(input_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    rule_set = _select_rule_set(version=rule_set_version)
    if rule_set is None:
        return {
            "result": RESULT_INSUFFICIENT,
            "reason": "no_published_rule_set",
            "rule_set_version": None,
            "findings": [],
            "input": input_data,
            "input_hash": input_hash,
            "species_snapshot": {},
            "evaluation_id": None,
        }
    profiles: dict[str, dict[str, Any]] = {}
    missing_species: list[str] = []
    for entry in input_data["species"]:
        profile = species_queries.get_profile(entry["species_id"])
        if profile is None:
            missing_species.append(entry["species_id"])
        else:
            profiles[entry["species_id"]] = profile
    findings: list[dict[str, Any]] = []
    if missing_species:
        findings.append(
            {
                "rule_id": None,
                "rule_code": "species_profile_missing",
                "rule_version": rule_set.version,
                "severity": RESULT_INSUFFICIENT,
                "insufficient": True,
                "explanation_key": "species_profile_missing",
                "explanation": "One or more species profiles are missing."
                if language == "en"
                else "اطلاعات پروفایل یک یا چند گونه موجود نیست.",
                "evidence_reference": "",
                "parameters": {"missing_species": missing_species},
            }
        )
    for rule in rule_set.rules.filter(enabled=True).order_by("id"):
        findings.extend(
            _evaluate_rule(
                rule,
                rule_set_version=rule_set.version,
                input_data=input_data,
                profiles=profiles,
                language=language,
            )
        )
    findings.sort(key=lambda item: (item["rule_id"] is None, item["rule_id"] or 0, item["rule_code"]))
    if any(item["insufficient"] for item in findings):
        aggregate = RESULT_INSUFFICIENT
    elif findings:
        aggregate = max(findings, key=lambda item: SEVERITY_ORDER.get(item["severity"], 0))["severity"]
    else:
        aggregate = RESULT_COMPATIBLE
    evaluation_id = None
    if persist:
        evaluation = CompatibilityEvaluation.objects.create(
            rule_set=rule_set,
            rule_set_version=rule_set.version,
            input_snapshot=input_data,
            input_hash=input_hash,
            aggregate_result=aggregate,
            findings=findings,
            species_snapshot={
                species_id: {
                    "scientific_name": profile["scientific_name"],
                    "ranges": profile["ranges"],
                    "care_level": profile["care_level"],
                    "temperament": profile["temperament"],
                    "predation_risk": profile["predation_risk"],
                    "fin_nipping": profile["fin_nipping"],
                    "schooling": profile["schooling"],
                    "territorial": profile["territorial"],
                    "nocturnal": profile["nocturnal"],
                    "version": profile["version"],
                }
                for species_id, profile in sorted(profiles.items())
            },
        )
        evaluation_id = str(evaluation.public_id)
    return {
        "result": aggregate,
        "reason": "",
        "rule_set_version": rule_set.version,
        "findings": findings,
        "input": input_data,
        "input_hash": input_hash,
        "species_snapshot": {
            species_id: {
                "scientific_name": profile["scientific_name"],
                "ranges": profile["ranges"],
                "care_level": profile["care_level"],
            }
            for species_id, profile in sorted(profiles.items())
        },
        "evaluation_id": evaluation_id,
    }


def re_evaluate(evaluation: CompatibilityEvaluation, *, language: str = "fa") -> dict[str, Any]:
    """Reproduce a stored evaluation using the exact stored rule-set version (no new row)."""
    return evaluate(
        evaluation.input_snapshot,
        rule_set_version=evaluation.rule_set_version,
        language=language,
        persist=False,
    )


def get_evaluation(evaluation_id: Any) -> CompatibilityEvaluation | None:
    try:
        evaluation_uuid = uuid.UUID(str(evaluation_id))
    except ValueError, TypeError, AttributeError:
        return None
    return (
        CompatibilityEvaluation.objects.select_related("rule_set").filter(public_id=evaluation_uuid).first()
    )
