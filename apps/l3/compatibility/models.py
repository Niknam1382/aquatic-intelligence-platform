"""Versioned deterministic compatibility rules and stored evaluations (ADR-019)."""

from __future__ import annotations

import uuid

from django.db import models

RESULT_COMPATIBLE = "compatible"
RESULT_COMPATIBLE_WITH_CONDITIONS = "compatible_with_conditions"
RESULT_HIGH_RISK = "high_risk"
RESULT_INCOMPATIBLE = "incompatible"
RESULT_INSUFFICIENT = "insufficient_information"
RESULT_CHOICES = [
    (RESULT_COMPATIBLE, "Compatible"),
    (RESULT_COMPATIBLE_WITH_CONDITIONS, "Compatible with conditions"),
    (RESULT_HIGH_RISK, "High risk"),
    (RESULT_INCOMPATIBLE, "Incompatible"),
    (RESULT_INSUFFICIENT, "Insufficient information"),
]

RULE_TYPE_CHOICES = [
    ("parameter_overlap", "Water parameter range overlap"),
    ("input_parameter", "Input water parameter within species range"),
    ("environment_volume", "Minimum volume requirement"),
    ("behavior_trait", "Species behavior trait condition"),
    ("care_level", "Care level ceiling"),
]


class RuleSet(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_PUBLISHED = "published"
    STATUS_ARCHIVED = "archived"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_ARCHIVED, "Archived"),
    ]

    version = models.PositiveIntegerField(unique=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    effective_from = models.DateTimeField()
    notes = models.TextField(blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    published_by = models.UUIDField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "compatibility_ruleset"
        ordering = ["-version"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["draft", "published", "archived"]),
                name="compatibility_ruleset_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(status__in=["published", "archived"])
                | (models.Q(published_by__isnull=False) & models.Q(published_at__isnull=False)),
                name="compatibility_ruleset_published_requires_publisher",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="compatibility_ruleset_version_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"RuleSet v{self.version} [{self.status}]"


class RuleSource(models.Model):
    rule_set = models.ForeignKey(RuleSet, on_delete=models.CASCADE, related_name="sources")
    title = models.CharField(max_length=300)
    citation = models.TextField(blank=True)
    url = models.TextField(blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"RuleSource {self.pk}"

    class Meta:
        db_table = "compatibility_rulesource"
        ordering = ["rule_set_id", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(title=""), name="compatibility_rulesource_title_nonempty"
            ),
        ]


class CompatibilityRule(models.Model):
    rule_set = models.ForeignKey(RuleSet, on_delete=models.CASCADE, related_name="rules")
    code = models.CharField(max_length=80)
    rule_type = models.CharField(max_length=32, choices=RULE_TYPE_CHOICES)
    subject_species = models.UUIDField(null=True, blank=True)
    object_species = models.UUIDField(null=True, blank=True)
    params = models.JSONField(default=dict)
    severity = models.CharField(max_length=32, choices=RESULT_CHOICES)
    message_fa = models.TextField()
    message_en = models.TextField(blank=True)
    evidence_reference = models.CharField(max_length=300, blank=True)
    enabled = models.BooleanField(default=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"CompatibilityRule {self.pk}"

    class Meta:
        db_table = "compatibility_rule"
        ordering = ["rule_set_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["rule_set", "code"], name="compatibility_rule_set_code_unique"),
            models.CheckConstraint(
                condition=models.Q(rule_type__in=[code for code, _ in RULE_TYPE_CHOICES]),
                name="compatibility_rule_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    severity__in=[code for code, _ in RESULT_CHOICES if code != "insufficient_information"]
                ),
                name="compatibility_rule_severity_valid",
            ),
            models.CheckConstraint(condition=~models.Q(code=""), name="compatibility_rule_code_nonempty"),
            models.CheckConstraint(
                condition=~models.Q(message_fa=""), name="compatibility_rule_message_nonempty"
            ),
        ]


class CompatibilityEvaluation(models.Model):
    """Append-only stored evaluation with exact rule-set version and evidence."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    rule_set = models.ForeignKey(RuleSet, on_delete=models.PROTECT, related_name="evaluations")
    rule_set_version = models.PositiveIntegerField()
    input_snapshot = models.JSONField()
    input_hash = models.CharField(max_length=64)
    aggregate_result = models.CharField(max_length=32, choices=RESULT_CHOICES)
    findings = models.JSONField(default=list)
    species_snapshot = models.JSONField(default=dict)
    evaluated_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"CompatibilityEvaluation {self.pk}"

    class Meta:
        db_table = "compatibility_evaluation"
        ordering = ["-evaluated_at", "-id"]
        indexes = [
            models.Index(fields=["aggregate_result", "evaluated_at"], name="compatibility_eval_result_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(aggregate_result__in=[code for code, _ in RESULT_CHOICES]),
                name="compatibility_eval_result_valid",
            ),
        ]
