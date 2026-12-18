from __future__ import annotations

import uuid

from django.db import models
from django.utils import timezone


class OutboxEvent(models.Model):
    STATUS_PENDING = "pending"
    STATUS_PROCESSING = "processing"
    STATUS_PROCESSED = "processed"
    STATUS_DEAD_LETTER = "dead_letter"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_PROCESSED, "Processed"),
        (STATUS_DEAD_LETTER, "Dead letter"),
    ]

    ERROR_TRANSIENT = "transient"
    ERROR_PERMANENT = "permanent"
    ERROR_CHOICES = [
        ("", "None"),
        (ERROR_TRANSIENT, "Transient"),
        (ERROR_PERMANENT, "Permanent"),
    ]

    id = models.BigAutoField(primary_key=True)
    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    event_type = models.CharField(max_length=128, db_index=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    aggregate_type = models.CharField(max_length=128)
    aggregate_id = models.UUIDField()
    payload = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    locked_until = models.DateTimeField(null=True, blank=True)
    lock_owner = models.CharField(max_length=128, blank=True)
    last_error = models.TextField(blank=True)
    error_classification = models.CharField(max_length=16, choices=ERROR_CHOICES, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "jobs_outbox_event"
        ordering = ["next_attempt_at", "id"]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="jobs_outbox_claim_idx"),
            models.Index(fields=["aggregate_type", "aggregate_id"], name="jobs_outbox_aggregate_idx"),
            models.Index(fields=["status", "locked_until"], name="jobs_outbox_lease_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "processing", "processed", "dead_letter"]),
                name="jobs_outbox_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(schema_version__gte=1),
                name="jobs_outbox_schema_version_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} [{self.event_id}] ({self.status})"


class OutboxArchive(models.Model):
    """Immutable history copy of a processed outbox row removed from the live table.

    Per ADR-004, archive keeps event_id, event_type, aggregate_id, payload, and
    timing so an operator can audit or replay with the same event_id. Archive
    rows are never deleted by the retention task. ProcessedEvent rows are kept
    separately and are never purged by this task.
    """

    id = models.BigAutoField(primary_key=True)
    event_id = models.UUIDField(unique=True, editable=False)
    event_type = models.CharField(max_length=128, db_index=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    aggregate_type = models.CharField(max_length=128)
    aggregate_id = models.UUIDField()
    payload = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField()
    processed_at = models.DateTimeField(null=True, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    archived_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "jobs_outbox_archive"
        ordering = ["-archived_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(schema_version__gte=1),
                name="jobs_outbox_archive_schema_version_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} [{self.event_id}] (archived)"


class ProcessedEvent(models.Model):
    id = models.BigAutoField(primary_key=True)
    event_id = models.UUIDField(db_index=True)
    handler_name = models.CharField(max_length=160)
    event_type = models.CharField(max_length=128)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "jobs_processed_event"
        constraints = [
            models.UniqueConstraint(
                fields=["event_id", "handler_name"],
                name="jobs_processed_event_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_id}:{self.handler_name}"


class WorkerHeartbeat(models.Model):
    """Operational heartbeat, owned by jobs per A0.5 section 6.1.

    Observability reads heartbeat state through the core health-provider hook,
    so it never imports jobs directly.
    """

    KIND_WORKER = "worker"
    KIND_SCHEDULER = "scheduler"
    KIND_CHOICES = [(KIND_WORKER, "Worker"), (KIND_SCHEDULER, "Scheduler")]

    id = models.BigAutoField(primary_key=True)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    name = models.CharField(max_length=128)
    last_seen_at = models.DateTimeField(db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "jobs_worker_heartbeat"
        constraints = [
            models.UniqueConstraint(fields=["kind", "name"], name="jobs_heartbeat_unique"),
            models.CheckConstraint(
                condition=models.Q(kind__in=["worker", "scheduler"]),
                name="jobs_heartbeat_kind_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind}:{self.name}"
