"""Transactional outbox: publish, claim, process, retry, dead-letter, replay."""

from __future__ import annotations

import os
import random
import socket
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Min, Q
from django.utils import timezone

from apps.l0.core import hooks
from apps.l0.core.correlation import get_correlation_id
from apps.l0.core.errors import ConflictError, ValidationError
from apps.l0.core.redaction import contains_sensitive_key, redact_text
from apps.l0.jobs.errors import (
    HandlerExecutionError,
    PayloadValidationError,
    PermanentHandlerError,
)
from apps.l0.jobs.models import OutboxArchive, OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import HandlerSpec, handlers_for


def publish(
    event_type: str,
    *,
    aggregate_type: str,
    aggregate_id: uuid.UUID | str,
    payload: dict[str, Any],
    schema_version: int = 1,
    event_id: uuid.UUID | str | None = None,
    occurred_at: datetime | None = None,
    correlation_id: str | None = None,
) -> OutboxEvent:
    """Write an outbox row in the caller's active transaction.

    Raises RuntimeError outside `transaction.atomic()` so a business change
    and its event always commit or roll back together.
    """
    if not connection.in_atomic_block:
        raise RuntimeError(
            "jobs.outbox.publish must be called inside the same transaction.atomic() "
            "block as the business change."
        )
    if not event_type or not isinstance(event_type, str):
        raise ValueError("event_type is required")
    if not isinstance(payload, dict):
        raise ValueError("Outbox payload must be a JSON object")
    if contains_sensitive_key(payload):
        raise ValueError("Outbox payload contains a sensitive key and was rejected")
    try:
        aggregate_uuid = uuid.UUID(str(aggregate_id))
    except (ValueError, TypeError) as exc:
        raise ValueError("aggregate_id must be a UUID") from exc
    event_uuid = uuid.UUID(str(event_id)) if event_id else uuid.uuid4()
    now = timezone.now()
    return OutboxEvent.objects.create(
        event_id=event_uuid,
        event_type=event_type[:128],
        schema_version=schema_version,
        aggregate_type=aggregate_type[:128],
        aggregate_id=aggregate_uuid,
        payload=payload,
        occurred_at=occurred_at or now,
        status=OutboxEvent.STATUS_PENDING,
        next_attempt_at=now,
        correlation_id=(correlation_id or get_correlation_id())[:64],
    )


def compute_backoff(
    attempts: int,
    *,
    base_seconds: float | None = None,
    max_seconds: float | None = None,
    rng: random.Random | None = None,
) -> float:
    """Exponential backoff with additive jitter for attempt number `attempts` (>=1)."""
    base = settings.AIP_OUTBOX_BACKOFF_BASE_SECONDS if base_seconds is None else base_seconds
    cap = settings.AIP_OUTBOX_BACKOFF_MAX_SECONDS if max_seconds is None else max_seconds
    exponent = max(attempts - 1, 0)
    delay = min(float(base) * (2**exponent), float(cap))
    generator = rng or random.SystemRandom()
    jitter = generator.uniform(0, delay * 0.25)
    return round(delay + jitter, 6)


def _worker_name(worker_name: str | None = None) -> str:
    if worker_name:
        return worker_name
    return f"worker:{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def claim_events(
    *,
    limit: int | None = None,
    lease_seconds: int | None = None,
    worker_name: str | None = None,
    now: datetime | None = None,
) -> list[OutboxEvent]:
    """Atomically claim due pending events and expired processing leases."""
    batch_size = limit or settings.AIP_OUTBOX_BATCH_SIZE
    lease = lease_seconds or settings.AIP_OUTBOX_LEASE_SECONDS
    owner = _worker_name(worker_name)
    current = now or timezone.now()
    with transaction.atomic():
        due = (
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(
                Q(status=OutboxEvent.STATUS_PENDING, next_attempt_at__lte=current)
                | Q(status=OutboxEvent.STATUS_PROCESSING)
                & (Q(locked_until__lt=current) | Q(locked_until__isnull=True))
            )
            .order_by("next_attempt_at", "id")[:batch_size]
        )
        events = list(due)
        for event in events:
            event.status = OutboxEvent.STATUS_PROCESSING
            event.attempts = event.attempts + 1
            event.lock_owner = owner
            event.locked_until = current + timedelta(seconds=lease)
            event.save(
                update_fields=[
                    "status",
                    "attempts",
                    "lock_owner",
                    "locked_until",
                    "updated_at",
                ]
            )
    return events


@dataclass
class ProcessResult:
    claimed: int = 0
    processed: int = 0
    retried: int = 0
    dead_lettered: int = 0
    skipped: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "claimed": self.claimed,
            "processed": self.processed,
            "retried": self.retried,
            "dead_lettered": self.dead_lettered,
            "skipped": self.skipped,
        }


def _apply_event(event: OutboxEvent, worker_name: str) -> bool:
    """Run every handler and insert its dedupe marker in one transaction."""
    specs = handlers_for(event.event_type)
    with transaction.atomic():
        locked = OutboxEvent.objects.select_for_update().get(pk=event.pk)
        if (
            locked.status != OutboxEvent.STATUS_PROCESSING
            or locked.lock_owner != worker_name
            or locked.locked_until is None
            or locked.locked_until < timezone.now()
        ):
            return False
        if not specs:
            raise PayloadValidationError(f"No handler is registered for event type {event.event_type!r}")
        for spec in specs:
            if ProcessedEvent.objects.filter(
                event_id=locked.event_id, handler_name=spec.name
            ).exists():
                continue
            try:
                spec.func(locked)
            except PermanentHandlerError:
                raise
            except Exception as exc:
                raise HandlerExecutionError(spec, exc) from exc
            ProcessedEvent.objects.create(
                event_id=locked.event_id,
                handler_name=spec.name,
                event_type=locked.event_type,
            )
        locked.status = OutboxEvent.STATUS_PROCESSED
        locked.processed_at = timezone.now()
        locked.locked_until = None
        locked.lock_owner = ""
        locked.last_error = ""
        locked.error_classification = ""
        locked.save(
            update_fields=[
                "status",
                "processed_at",
                "locked_until",
                "lock_owner",
                "last_error",
                "error_classification",
                "updated_at",
            ]
        )
    return True


def _record_failure(event: OutboxEvent, exc: Exception, *, now: datetime | None = None) -> bool:
    """Return True when the event was moved to dead-letter."""
    if isinstance(exc, HandlerExecutionError):
        original = exc.original
        spec: HandlerSpec | None = exc.spec  # type: ignore[assignment]
    else:
        original = exc
        spec = None
    permanent = isinstance(original, PermanentHandlerError)
    classification = OutboxEvent.ERROR_PERMANENT if permanent else OutboxEvent.ERROR_TRANSIENT
    max_attempts = (
        spec.max_attempts if spec is not None and spec.max_attempts else settings.AIP_OUTBOX_MAX_ATTEMPTS
    )
    current = now or timezone.now()
    with transaction.atomic():
        locked = OutboxEvent.objects.select_for_update().get(pk=event.pk)
        locked.last_error = redact_text(f"{type(original).__name__}: {original}", limit=1000)
        locked.error_classification = classification
        locked.lock_owner = ""
        locked.locked_until = None
        if permanent or locked.attempts >= max_attempts:
            locked.status = OutboxEvent.STATUS_DEAD_LETTER
            locked.next_attempt_at = current
            dead_lettered = True
        else:
            locked.status = OutboxEvent.STATUS_PENDING
            delay = compute_backoff(locked.attempts)
            locked.next_attempt_at = current + timedelta(seconds=delay)
            dead_lettered = False
        locked.save(
            update_fields=[
                "status",
                "last_error",
                "error_classification",
                "lock_owner",
                "locked_until",
                "next_attempt_at",
                "updated_at",
            ]
        )
    return dead_lettered


def process_outbox(
    *,
    limit: int | None = None,
    worker_name: str | None = None,
    now: datetime | None = None,
) -> ProcessResult:
    """Claim and process one batch of outbox events."""
    result = ProcessResult()
    owner = _worker_name(worker_name)
    events = claim_events(limit=limit, worker_name=owner, now=now)
    result.claimed = len(events)
    for event in events:
        try:
            applied = _apply_event(event, owner)
        except Exception as exc:
            was_dead = _record_failure(event, exc, now=now)
            if was_dead:
                result.dead_lettered += 1
            else:
                result.retried += 1
        else:
            if applied:
                result.processed += 1
            else:
                result.skipped += 1
    return result


def replay_dead_letter(
    event_id: uuid.UUID | str,
    *,
    actor_id: uuid.UUID | str,
    reason: str,
    requeue_handler: str | None = None,
) -> OutboxEvent:
    """Safely requeue a dead-lettered event with the same event_id.

    Processed handlers remain no-ops because their ProcessedEvent rows still
    exist. Re-running a specific handler requires `requeue_handler`, which is
    recorded as a separate audited action.
    """
    if not str(reason or "").strip():
        raise ValidationError("A replay reason is required")
    try:
        event_uuid = uuid.UUID(str(event_id))
    except (ValueError, TypeError) as exc:
        raise ValidationError("event_id must be a UUID") from exc
    try:
        actor_uuid = uuid.UUID(str(actor_id))
    except (ValueError, TypeError) as exc:
        raise ValidationError("actor_id must be a UUID") from exc
    with transaction.atomic():
        event = (
            OutboxEvent.objects.select_for_update()
            .filter(event_id=event_uuid)
            .first()
        )
        if event is None:
            raise ValidationError("Outbox event not found")
        if event.status != OutboxEvent.STATUS_DEAD_LETTER:
            raise ConflictError("Only dead-letter events can be replayed")
        event.status = OutboxEvent.STATUS_PENDING
        event.attempts = 0
        event.next_attempt_at = timezone.now()
        event.locked_until = None
        event.lock_owner = ""
        event.last_error = ""
        event.error_classification = ""
        event.processed_at = None
        event.save(
            update_fields=[
                "status",
                "attempts",
                "next_attempt_at",
                "locked_until",
                "lock_owner",
                "last_error",
                "error_classification",
                "processed_at",
                "updated_at",
            ]
        )
        hooks.emit_audit(
            actor_type="user",
            actor_id=actor_uuid,
            action="jobs.outbox.replayed",
            target_type="OutboxEvent",
            target_public_id=str(event.event_id),
            module="jobs",
            reason=reason,
            metadata={"event_type": event.event_type, "requeue_handler": requeue_handler},
        )
        if requeue_handler:
            deleted, _ = ProcessedEvent.objects.filter(
                event_id=event.event_id, handler_name=requeue_handler
            ).delete()
            hooks.emit_audit(
                actor_type="user",
                actor_id=actor_uuid,
                action="jobs.outbox.handler_requeued",
                target_type="OutboxEvent",
                target_public_id=str(event.event_id),
                module="jobs",
                reason=reason,
                metadata={"handler_name": requeue_handler, "markers_deleted": deleted},
            )
    return event


def archive_processed_events(
    *,
    now: datetime | None = None,
    retention_days: int | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Archive one bounded batch of processed outbox rows, then remove live copies.

    ADR-004 rules enforced here:
    - Only `processed` rows older than the retention period are touched.
    - The archive copy is inserted in the same transaction before live deletion.
    - Pending/processing/dead-letter rows are never archived or deleted.
    - `ProcessedEvent` deduplication rows are never deleted by this task.
    - Batch size is bounded. Archive rows are durable and never auto-purged.
    """
    current = now or timezone.now()
    days = (
        int(settings.AIP_OUTBOX_PROCESSED_RETENTION_DAYS)
        if retention_days is None
        else int(retention_days)
    )
    if days < 0:
        raise ValueError("retention_days must be >= 0")
    batch_size = limit or int(getattr(settings, "AIP_OUTBOX_ARCHIVE_BATCH_SIZE", 500))
    if batch_size < 1:
        raise ValueError("limit must be >= 1")
    cutoff = current - timedelta(days=days)
    archived = 0
    deleted = 0
    with transaction.atomic():
        rows = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(
                status=OutboxEvent.STATUS_PROCESSED,
                processed_at__isnull=False,
                processed_at__lt=cutoff,
            )
            .order_by("processed_at", "id")[:batch_size]
        )
        for event in rows:
            _archive, created = OutboxArchive.objects.get_or_create(
                event_id=event.event_id,
                defaults={
                    "event_type": event.event_type,
                    "schema_version": event.schema_version,
                    "aggregate_type": event.aggregate_type,
                    "aggregate_id": event.aggregate_id,
                    "payload": event.payload,
                    "occurred_at": event.occurred_at,
                    "processed_at": event.processed_at,
                    "correlation_id": event.correlation_id,
                },
            )
            if created:
                archived += 1
            event.delete()
            deleted += 1
    return {"archived": archived, "deleted": deleted, "cutoff": cutoff.isoformat()}


def outbox_stats(*, now: datetime | None = None) -> dict[str, Any]:
    """Queryable operational indicator for outbox health."""
    current = now or timezone.now()
    counts = {
        row["status"]: row["count"]
        for row in OutboxEvent.objects.values("status").annotate(count=Count("id"))
    }
    oldest = OutboxEvent.objects.filter(
        status__in=[OutboxEvent.STATUS_PENDING, OutboxEvent.STATUS_PROCESSING]
    ).aggregate(oldest=Min("occurred_at"))
    oldest_at: datetime | None = oldest["oldest"]
    lag_seconds = max((current - oldest_at).total_seconds(), 0.0) if oldest_at else 0.0
    return {
        "pending": counts.get(OutboxEvent.STATUS_PENDING, 0),
        "processing": counts.get(OutboxEvent.STATUS_PROCESSING, 0),
        "processed": counts.get(OutboxEvent.STATUS_PROCESSED, 0),
        "dead_letter": counts.get(OutboxEvent.STATUS_DEAD_LETTER, 0),
        "oldest_unprocessed_at": oldest_at.isoformat() if oldest_at else None,
        "oldest_unprocessed_age_seconds": round(lag_seconds, 3),
    }
