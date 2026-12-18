"""Heartbeat recording and status, owned by jobs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.l0.jobs.models import OutboxEvent, WorkerHeartbeat


def record_heartbeat(kind: str, name: str, metadata: dict[str, Any] | None = None) -> None:
    if kind not in {WorkerHeartbeat.KIND_WORKER, WorkerHeartbeat.KIND_SCHEDULER}:
        raise ValueError(f"Invalid heartbeat kind: {kind}")
    WorkerHeartbeat.objects.update_or_create(
        kind=kind,
        name=name[:128],
        defaults={"last_seen_at": timezone.now(), "metadata": metadata or {}},
    )


def heartbeat_status(
    kind: str,
    *,
    name: str | None = None,
    max_age_seconds: int | None = None,
    now: Any = None,
) -> str:
    """Return ok, stale, or unknown. Never raises for missing rows."""
    threshold = max_age_seconds or settings.AIP_WORKER_HEARTBEAT_MAX_AGE_SECONDS
    current = now or timezone.now()
    qs = WorkerHeartbeat.objects.filter(kind=kind)
    if name:
        qs = qs.filter(name=name)
    latest = qs.order_by("-last_seen_at").values_list("last_seen_at", flat=True).first()
    if latest is None:
        return "unknown"
    if current - latest <= timedelta(seconds=threshold):
        return "ok"
    return "stale"


def health_snapshot(*, now: Any = None) -> dict[str, str]:
    """Health-provider hook consumed by observability through core."""
    return {
        "worker": heartbeat_status(WorkerHeartbeat.KIND_WORKER, now=now),
        "scheduler": heartbeat_status(
            WorkerHeartbeat.KIND_SCHEDULER, name="scheduler", now=now
        ),
    }


def operations_summary() -> dict[str, Any]:
    """Safe outbox backlog indicators for operator health views."""
    now = timezone.now()
    pending = OutboxEvent.objects.filter(status=OutboxEvent.STATUS_PENDING).count()
    processing = OutboxEvent.objects.filter(status=OutboxEvent.STATUS_PROCESSING).count()
    dead = OutboxEvent.objects.filter(status=OutboxEvent.STATUS_DEAD_LETTER).count()
    oldest = (
        OutboxEvent.objects.filter(status=OutboxEvent.STATUS_PENDING)
        .order_by("created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    lag = int((now - oldest).total_seconds()) if oldest is not None else 0
    return {
        "outbox_pending": pending,
        "outbox_processing": processing,
        "outbox_dead_letter": dead,
        "outbox_oldest_pending_age_seconds": max(lag, 0),
    }
