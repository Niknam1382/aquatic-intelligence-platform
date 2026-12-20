"""Reporting persistence: deterministic snapshots, saved reports, widget config."""

from __future__ import annotations

import uuid

from django.db import models

from apps.l1.identity.models import Role


class ReportSnapshot(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    report_type = models.CharField(max_length=48, db_index=True)
    filters = models.JSONField(default=dict, blank=True)
    result = models.JSONField(default=dict)
    generated_by = models.UUIDField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "reporting_reportsnapshot"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["report_type", "created_at"], name="reporting_snap_type_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=~models.Q(report_type=""), name="reporting_snap_type_nonempty"),
        ]


class SavedReport(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    owner_ref = models.UUIDField(db_index=True)
    name = models.CharField(max_length=120)
    report_type = models.CharField(max_length=48)
    filters = models.JSONField(default=dict, blank=True)
    is_shared = models.BooleanField(default=False)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reporting_savedreport"
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["owner_ref", "name"], name="reporting_saved_owner_name_uni"),
            models.CheckConstraint(condition=~models.Q(report_type=""), name="reporting_saved_type_nonempty"),
            models.CheckConstraint(condition=~models.Q(name=""), name="reporting_saved_name_nonempty"),
        ]


class DashboardWidgetConfig(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="reporting_widgets")
    widget_code = models.CharField(max_length=48)
    enabled = models.BooleanField(default=True)
    position = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reporting_dashboardwidgetconfig"
        ordering = ["position", "widget_code", "id"]
        constraints = [
            models.UniqueConstraint(fields=["role", "widget_code"], name="reporting_widget_role_code_uni"),
        ]
