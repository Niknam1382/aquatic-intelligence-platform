"""Customer-owned aquarium profiles, parameter logs, and plan snapshots."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from apps.l3.compatibility.models import RESULT_CHOICES


class AquariumProfile(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="aquarium_profiles"
    )
    name = models.CharField(max_length=120)
    length_cm = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    width_cm = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    height_cm = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    volume_liters = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    substrate = models.CharField(max_length=200, blank=True)
    plants = models.TextField(blank=True)
    equipment_notes = models.TextField(blank=True)
    temperature_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    ph = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    gh = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    kh = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    tds = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "aquariums_aquariumprofile"
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["owner", "updated_at"], name="aquariums_owner_updated_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(name=""), name="aquariums_profile_name_nonempty"),
            models.CheckConstraint(
                condition=models.Q(length_cm__isnull=True) | models.Q(length_cm__gt=0),
                name="aquariums_profile_length_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(width_cm__isnull=True) | models.Q(width_cm__gt=0),
                name="aquariums_profile_width_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(height_cm__isnull=True) | models.Q(height_cm__gt=0),
                name="aquariums_profile_height_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(volume_liters__isnull=True) | models.Q(volume_liters__gt=0),
                name="aquariums_profile_volume_positive",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class AquariumSpeciesItem(models.Model):
    profile = models.ForeignKey(AquariumProfile, on_delete=models.CASCADE, related_name="species_items")
    species_public_id = models.UUIDField()
    count = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AquariumSpeciesItem {self.pk}"

    class Meta:
        db_table = "aquariums_speciesitem"
        ordering = ["profile_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "species_public_id"], name="aquariums_speciesitem_profile_species_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(count__gte=1) & models.Q(count__lte=10000),
                name="aquariums_speciesitem_count_bounds",
            ),
        ]


class AquariumEquipmentItem(models.Model):
    TYPE_CHOICES = [
        ("filter", "Filter"),
        ("heater", "Heater"),
        ("light", "Light"),
        ("co2", "CO2"),
        ("pump", "Pump"),
        ("other", "Other"),
    ]

    profile = models.ForeignKey(AquariumProfile, on_delete=models.CASCADE, related_name="equipment_items")
    name = models.CharField(max_length=160)
    equipment_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default="other")
    notes = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AquariumEquipmentItem {self.pk}"

    class Meta:
        db_table = "aquariums_equipmentitem"
        ordering = ["profile_id", "id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(name=""), name="aquariums_equipment_name_nonempty"),
            models.CheckConstraint(
                condition=models.Q(equipment_type__in=["filter", "heater", "light", "co2", "pump", "other"]),
                name="aquariums_equipment_type_valid",
            ),
        ]


class AquariumParameterLog(models.Model):
    profile = models.ForeignKey(AquariumProfile, on_delete=models.CASCADE, related_name="parameter_logs")
    measured_at = models.DateTimeField()
    temperature_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    ph = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    gh = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    kh = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    tds = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AquariumParameterLog {self.pk}"

    class Meta:
        db_table = "aquariums_parameterlog"
        ordering = ["profile_id", "-measured_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(temperature_c__isnull=False)
                | models.Q(ph__isnull=False)
                | models.Q(gh__isnull=False)
                | models.Q(kh__isnull=False)
                | models.Q(tds__isnull=False),
                name="aquariums_parameterlog_has_value",
            ),
        ]


class AquariumPlanSnapshot(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    profile = models.ForeignKey(
        AquariumProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="plans"
    )
    profile_public_id = models.UUIDField()
    profile_name = models.CharField(max_length=120)
    rule_set_version = models.PositiveIntegerField(null=True, blank=True)
    aggregate_result = models.CharField(max_length=32, choices=RESULT_CHOICES)
    input_snapshot = models.JSONField()
    findings = models.JSONField(default=list)
    recommendations = models.JSONField(default=list)
    species_snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AquariumPlanSnapshot {self.pk}"

    class Meta:
        db_table = "aquariums_plansnapshot"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["profile", "created_at"], name="aquariums_plan_profile_idx")]
