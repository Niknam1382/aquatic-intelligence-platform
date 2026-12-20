"""Livestock biological identity, health, holding parameters, and passport.

Livestock owns animal biological identity and public passport projections. It
stores no stock quantity and never mutates inventory counters; all inventory
changes call inventory owning services. Species facts are read from species.
"""

from __future__ import annotations

import uuid

from django.db import models

BATCH_DRAFT = "draft"
BATCH_ACTIVE = "active"
BATCH_ARCHIVED = "archived"
BATCH_STATUS_CHOICES = [
    (BATCH_DRAFT, "Draft"),
    (BATCH_ACTIVE, "Active"),
    (BATCH_ARCHIVED, "Archived"),
]

ANIMAL_ACTIVE = "active"
ANIMAL_DECEASED = "deceased"
ANIMAL_ARCHIVED = "archived"
ANIMAL_STATUS_CHOICES = [
    (ANIMAL_ACTIVE, "Active"),
    (ANIMAL_DECEASED, "Deceased"),
    (ANIMAL_ARCHIVED, "Archived"),
]

OBSERVATION_TYPES = [
    ("observation", "Observation"),
    ("treatment", "Treatment"),
    ("quarantine_check", "Quarantine check"),
    ("feeding", "Feeding"),
    ("behavior", "Behavior"),
    ("other", "Other"),
]

PARAMETERS = [
    ("temperature", "Temperature (C)"),
    ("ph", "pH"),
    ("gh", "GH (dGH)"),
    ("kh", "KH (dKH)"),
    ("tds", "TDS (ppm)"),
]

VISIBILITY_INTERNAL = "internal"
VISIBILITY_PUBLIC = "public"
VISIBILITY_CHOICES = [(VISIBILITY_INTERNAL, "Internal"), (VISIBILITY_PUBLIC, "Public")]

PUBLICATION_DRAFT = "draft"
PUBLICATION_PUBLISHED = "published"
PUBLICATION_UNPUBLISHED = "unpublished"
PUBLICATION_STATE_CHOICES = [
    (PUBLICATION_DRAFT, "Draft"),
    (PUBLICATION_PUBLISHED, "Published"),
    (PUBLICATION_UNPUBLISHED, "Unpublished"),
]


class LivestockBatch(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    public_code = models.CharField(max_length=64, unique=True)
    species_ref = models.UUIDField(null=True, blank=True, db_index=True)
    product_ref = models.UUIDField(null=True, blank=True, db_index=True)
    variety = models.CharField(max_length=120, blank=True)
    color = models.CharField(max_length=120, blank=True)
    grade = models.CharField(max_length=64, blank=True)
    origin_text = models.CharField(max_length=300, blank=True)
    entry_date = models.DateField()
    supplier_ref = models.CharField(max_length=200, blank=True)
    supplier_price_rial = models.PositiveBigIntegerField(null=True, blank=True)
    internal_notes = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=BATCH_STATUS_CHOICES, default=BATCH_ACTIVE)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "livestock_batch"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "entry_date"], name="livestock_batch_status_idx"),
            models.Index(fields=["species_ref"], name="livestock_batch_species_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=~models.Q(public_code=""), name="livestock_batch_code_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["draft", "active", "archived"]),
                name="livestock_batch_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.public_code


class IndividualAnimal(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    public_code = models.CharField(max_length=64, unique=True)
    batch = models.ForeignKey(
        LivestockBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="animals"
    )
    species_ref = models.UUIDField(null=True, blank=True, db_index=True)
    product_ref = models.UUIDField(null=True, blank=True, db_index=True)
    variety = models.CharField(max_length=120, blank=True)
    color = models.CharField(max_length=120, blank=True)
    grade = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=ANIMAL_STATUS_CHOICES, default=ANIMAL_ACTIVE)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "livestock_animal"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["batch", "status"], name="livestock_animal_batch_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(public_code=""), name="livestock_animal_code_nonempty"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "deceased", "archived"]),
                name="livestock_animal_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.public_code


class HealthObservation(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    animal = models.ForeignKey(
        IndividualAnimal, on_delete=models.PROTECT, null=True, blank=True, related_name="health_observations"
    )
    batch = models.ForeignKey(
        LivestockBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="health_observations"
    )
    observation_date = models.DateField()
    observation_type = models.CharField(max_length=24, choices=OBSERVATION_TYPES, default="observation")
    description = models.TextField()
    visibility = models.CharField(max_length=12, choices=VISIBILITY_CHOICES, default=VISIBILITY_INTERNAL)
    source_movement_ref = models.UUIDField(null=True, blank=True, unique=True, db_index=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "livestock_healthobservation"
        ordering = ["-observation_date", "-id"]
        indexes = [models.Index(fields=["animal", "observation_date"], name="livestock_obs_animal_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(animal__isnull=False, batch__isnull=True)
                    | models.Q(animal__isnull=True, batch__isnull=False)
                ),
                name="livestock_obs_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=~models.Q(description=""), name="livestock_obs_description_nonempty"
            ),
            models.CheckConstraint(
                condition=models.Q(visibility__in=["internal", "public"]),
                name="livestock_obs_visibility_valid",
            ),
        ]


class HoldingParameterLog(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    animal = models.ForeignKey(
        IndividualAnimal, on_delete=models.PROTECT, null=True, blank=True, related_name="parameter_logs"
    )
    batch = models.ForeignKey(
        LivestockBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="parameter_logs"
    )
    parameter = models.CharField(max_length=16, choices=PARAMETERS)
    value = models.DecimalField(max_digits=10, decimal_places=3)
    recorded_at = models.DateTimeField()
    visibility = models.CharField(max_length=12, choices=VISIBILITY_CHOICES, default=VISIBILITY_INTERNAL)
    notes = models.CharField(max_length=300, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "livestock_holdingparameterlog"
        ordering = ["-recorded_at", "-id"]
        indexes = [models.Index(fields=["batch", "parameter"], name="livestock_param_batch_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(animal__isnull=False, batch__isnull=True)
                    | models.Q(animal__isnull=True, batch__isnull=False)
                ),
                name="livestock_param_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=models.Q(parameter__in=["temperature", "ph", "gh", "kh", "tds"]),
                name="livestock_param_valid",
            ),
        ]


class PassportPublication(models.Model):
    """Audited public projection for one animal or livestock batch."""

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    animal = models.ForeignKey(
        IndividualAnimal, on_delete=models.PROTECT, null=True, blank=True, related_name="passports"
    )
    batch = models.ForeignKey(
        LivestockBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="passports"
    )
    species_ref = models.UUIDField(null=True, blank=True)
    public_origin_text = models.CharField(max_length=300, blank=True)
    approved_media = models.JSONField(default=list, blank=True)
    publication_state = models.CharField(
        max_length=16, choices=PUBLICATION_STATE_CHOICES, default=PUBLICATION_DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    unpublished_at = models.DateTimeField(null=True, blank=True)
    published_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "livestock_passportpublication"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(animal__isnull=False, batch__isnull=True)
                    | models.Q(animal__isnull=True, batch__isnull=False)
                ),
                name="livestock_passport_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=models.Q(publication_state__in=["draft", "published", "unpublished"]),
                name="livestock_passport_state_valid",
            ),
            models.UniqueConstraint(
                fields=["batch"],
                condition=models.Q(publication_state="published", batch__isnull=False),
                name="livestock_passport_one_published_batch",
            ),
            models.UniqueConstraint(
                fields=["animal"],
                condition=models.Q(publication_state="published", animal__isnull=False),
                name="livestock_passport_one_published_animal",
            ),
        ]

    def __str__(self) -> str:
        return f"Passport {self.public_id} ({self.publication_state})"
