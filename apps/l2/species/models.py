"""Species profiles: the single authoritative source of biological facts (ADR-019)."""

from __future__ import annotations

import uuid

from django.core.validators import RegexValidator
from django.db import models

from apps.l0.core.search import normalize_text

LANGUAGES = [("fa", "Persian"), ("en", "English")]
slug_validator = RegexValidator(
    regex=r"^[a-z0-9\u0600-\u06FF]+(?:-[a-z0-9\u0600-\u06FF]+)*$",
    message="Slug must contain lowercase letters, numbers, or single hyphens.",
)


class SpeciesProfile(models.Model):
    STATUS_SUGGESTED = "suggested"
    STATUS_DRAFT = "draft"
    STATUS_IN_REVIEW = "in_review"
    STATUS_APPROVED = "approved"
    STATUS_PUBLISHED = "published"
    STATUS_ARCHIVED = "archived"
    STATUS_CHOICES = [
        (STATUS_SUGGESTED, "AI suggestion"),
        (STATUS_DRAFT, "Draft"),
        (STATUS_IN_REVIEW, "In review"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_ARCHIVED, "Archived"),
    ]

    TEMPERAMENT_CHOICES = [
        ("peaceful", "Peaceful"),
        ("semi_aggressive", "Semi-aggressive"),
        ("aggressive", "Aggressive"),
    ]
    PREDATION_CHOICES = [("low", "Low"), ("medium", "Medium"), ("high", "High")]
    CARE_LEVEL_CHOICES = [("easy", "Easy"), ("moderate", "Moderate"), ("advanced", "Advanced")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    is_ai_assisted = models.BooleanField(default=False)
    scientific_name = models.CharField(max_length=200, unique=True)
    genus = models.CharField(max_length=120, blank=True)
    family = models.CharField(max_length=120, blank=True)
    order_name = models.CharField(max_length=120, blank=True)
    class_name = models.CharField(max_length=120, blank=True)
    phylum = models.CharField(max_length=120, blank=True)
    kingdom = models.CharField(max_length=120, default="Animalia")
    care_level = models.CharField(max_length=16, choices=CARE_LEVEL_CHOICES, blank=True)
    temperament = models.CharField(max_length=20, choices=TEMPERAMENT_CHOICES, blank=True)
    predation_risk = models.CharField(max_length=10, choices=PREDATION_CHOICES, blank=True)
    fin_nipping = models.BooleanField(null=True, blank=True)
    schooling = models.BooleanField(null=True, blank=True)
    territorial = models.BooleanField(null=True, blank=True)
    nocturnal = models.BooleanField(null=True, blank=True)
    diet = models.TextField(blank=True)
    behavior = models.TextField(blank=True)
    care_requirements = models.TextField(blank=True)
    breeding_requirements = models.TextField(blank=True)
    compatibility_notes = models.TextField(blank=True)
    reviewed_by = models.UUIDField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    scientific_reviewer = models.CharField(max_length=200, blank=True)
    scientific_reviewed = models.BooleanField(default=False)
    next_review_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "species_speciesprofile"
        ordering = ["scientific_name", "id"]
        indexes = [
            models.Index(fields=["status", "published_at"], name="species_profile_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["suggested", "draft", "in_review", "approved", "published", "archived"]
                ),
                name="species_profile_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(scientific_name=""),
                name="species_profile_scientific_name_nonempty",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="published")
                | (models.Q(reviewed_at__isnull=False) & models.Q(reviewed_by__isnull=False)),
                name="species_profile_published_requires_review",
            ),
            models.CheckConstraint(
                condition=~models.Q(scientific_reviewed=True)
                | (models.Q(scientific_reviewer__gt="") & models.Q(reviewed_at__isnull=False)),
                name="species_profile_scientific_review_requires_reviewer",
            ),
        ]

    def __str__(self) -> str:
        return self.scientific_name


class SpeciesProfileTranslation(models.Model):
    profile = models.ForeignKey(SpeciesProfile, on_delete=models.CASCADE, related_name="translations")
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    common_name = models.CharField(max_length=200)
    slug = models.CharField(max_length=200, validators=[slug_validator])
    description = models.TextField(blank=True)
    care_summary = models.TextField(blank=True)
    search_text = models.TextField(blank=True, editable=False)

    def save(self, *args, **kwargs):
        self.search_text = normalize_text(
            " ".join([self.common_name or "", self.description or "", self.care_summary or ""])
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"search_text"}
        super().save(*args, **kwargs)

    class Meta:
        db_table = "species_speciesprofiletranslation"
        ordering = ["profile_id", "language_code"]
        indexes = [models.Index(fields=["language_code", "slug"], name="species_trans_slug_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "language_code"], name="species_trans_profile_lang_unique"
            ),
            models.UniqueConstraint(
                fields=["language_code", "slug"], name="species_trans_language_slug_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="species_trans_language_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(slug="") & ~models.Q(common_name=""),
                name="species_trans_required_fields",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.language_code}:{self.slug}"


class SpeciesParameterRange(models.Model):
    PARAMETER_TEMPERATURE = "temperature"
    PARAMETER_PH = "ph"
    PARAMETER_GH = "gh"
    PARAMETER_KH = "kh"
    PARAMETER_TDS = "tds"
    PARAMETER_CHOICES = [
        (PARAMETER_TEMPERATURE, "Temperature (C)"),
        (PARAMETER_PH, "pH"),
        (PARAMETER_GH, "GH (dGH)"),
        (PARAMETER_KH, "KH (dKH)"),
        (PARAMETER_TDS, "TDS (ppm)"),
    ]

    profile = models.ForeignKey(SpeciesProfile, on_delete=models.CASCADE, related_name="parameter_ranges")
    parameter = models.CharField(max_length=16, choices=PARAMETER_CHOICES)
    min_value = models.DecimalField(max_digits=10, decimal_places=3)
    max_value = models.DecimalField(max_digits=10, decimal_places=3)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "species_speciesparameterrange"
        ordering = ["profile_id", "parameter"]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "parameter"], name="species_range_profile_parameter_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(parameter__in=["temperature", "ph", "gh", "kh", "tds"]),
                name="species_range_parameter_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(min_value__lte=models.F("max_value")),
                name="species_range_min_lte_max",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    parameter="temperature",
                    min_value__gte=-10,
                    max_value__lte=60,
                )
                | models.Q(parameter="ph", min_value__gte=0, max_value__lte=14)
                | models.Q(
                    parameter__in=["gh", "kh", "tds"],
                    min_value__gte=0,
                    max_value__lte=100000,
                ),
                name="species_range_physical_bounds",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.profile_id}:{self.parameter}"


class SpeciesReference(models.Model):
    profile = models.ForeignKey(SpeciesProfile, on_delete=models.CASCADE, related_name="references")
    title = models.CharField(max_length=300)
    citation = models.TextField(blank=True)
    url = models.TextField(blank=True)
    accessed_date = models.DateField(null=True, blank=True)
    reliability_note = models.CharField(max_length=300, blank=True)
    is_primary = models.BooleanField(default=False)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"SpeciesReference {self.pk}"

    class Meta:
        db_table = "species_speciesreference"
        ordering = ["profile_id", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(title=""),
                name="species_reference_title_nonempty",
            ),
        ]


class SpeciesWarning(models.Model):
    SEVERITY_CHOICES = [("info", "Info"), ("caution", "Caution"), ("danger", "Danger")]

    profile = models.ForeignKey(SpeciesProfile, on_delete=models.CASCADE, related_name="warnings")
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default="caution")
    message = models.TextField()

    def __str__(self) -> str:
        return f"SpeciesWarning {self.pk}"

    class Meta:
        db_table = "species_specieswarning"
        ordering = ["profile_id", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="species_warning_language_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(severity__in=["info", "caution", "danger"]),
                name="species_warning_severity_valid",
            ),
            models.CheckConstraint(condition=~models.Q(message=""), name="species_warning_message_nonempty"),
        ]
