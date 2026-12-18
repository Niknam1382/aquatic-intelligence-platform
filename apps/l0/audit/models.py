from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from django.db import models
from django.db.models import QuerySet
from django.db.models.base import ModelBase


class AuditImmutableError(RuntimeError):
    """Raised when application code tries to modify or delete an audit row."""


class AuditEventQuerySet(QuerySet["AuditEvent"]):
    def update(self, **kwargs: Any) -> int:
        raise AuditImmutableError("AuditEvent rows are append-only and cannot be updated.")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise AuditImmutableError("AuditEvent rows are append-only and cannot be deleted.")


class AuditEventManager(models.Manager["AuditEvent"]):
    def get_queryset(self) -> AuditEventQuerySet:
        return AuditEventQuerySet(self.model, using=self._db)


class AuditEvent(models.Model):
    ACTOR_USER = "user"
    ACTOR_SYSTEM = "system"
    ACTOR_GUEST = "guest"
    ACTOR_JOB = "job"
    ACTOR_CHOICES = [
        (ACTOR_USER, "User"),
        (ACTOR_SYSTEM, "System"),
        (ACTOR_GUEST, "Guest"),
        (ACTOR_JOB, "Job"),
    ]

    SOURCE_WEB = "web"
    SOURCE_WORKER = "worker"
    SOURCE_SCHEDULER = "scheduler"
    SOURCE_COMMAND = "command"
    SOURCE_SYSTEM = "system"
    SOURCE_CHOICES = [
        (SOURCE_WEB, "Web"),
        (SOURCE_WORKER, "Worker"),
        (SOURCE_SCHEDULER, "Scheduler"),
        (SOURCE_COMMAND, "Command"),
        (SOURCE_SYSTEM, "System"),
    ]

    id = models.BigAutoField(primary_key=True)
    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    occurred_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor_type = models.CharField(max_length=16, choices=ACTOR_CHOICES, default=ACTOR_SYSTEM)
    actor_id = models.UUIDField(null=True, blank=True, db_index=True)
    action = models.CharField(max_length=128, db_index=True)
    target_type = models.CharField(max_length=128, blank=True)
    target_public_id = models.CharField(max_length=128, blank=True)
    module = models.CharField(max_length=64, blank=True)
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, default=SOURCE_WEB)
    request_correlation_id = models.CharField(max_length=64, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    objects = AuditEventManager()

    class Meta:
        db_table = "audit_auditevent"
        ordering = ["-occurred_at", "-id"]
        indexes = [
            models.Index(fields=["module", "occurred_at"], name="audit_mod_time_idx"),
            models.Index(fields=["target_type", "target_public_id"], name="audit_target_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(actor_type__in=["user", "system", "guest", "job"]),
                name="audit_actor_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(source__in=["web", "worker", "scheduler", "command", "system"]),
                name="audit_source_valid",
            ),
        ]

    def save(
        self,
        *,
        force_insert: bool | tuple[ModelBase, ...] = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
    ) -> None:
        if not self._state.adding or self.pk is not None:
            raise AuditImmutableError("AuditEvent rows are append-only and cannot be updated.")
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    def delete(self, using: str | None = None, keep_parents: bool = False) -> tuple[int, dict[str, int]]:
        raise AuditImmutableError("AuditEvent rows are append-only and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.action} ({self.occurred_at:%Y-%m-%d %H:%M:%S})"
