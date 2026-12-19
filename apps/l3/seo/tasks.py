"""Celery tasks owned by seo growth."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from celery import shared_task
from django.db import DatabaseError, OperationalError
from django.utils import timezone

RETRY_KWARGS = {
    "acks_late": True,
    "ignore_result": True,
    "max_retries": 3,
    "autoretry_for": (OperationalError, DatabaseError),
    "retry_backoff": 10,
    "retry_backoff_max": 600,
    "retry_jitter": True,
}


@shared_task(
    name="seo.tasks.rebuild_audit_suggestions",
    soft_time_limit=90,
    time_limit=120,
    **RETRY_KWARGS,
)
def rebuild_audit_suggestions() -> dict[str, Any]:
    from apps.l3.seo import services

    return services.rebuild_audit_suggestions(actor_id=None)


@shared_task(
    name="seo.tasks.sync_gsc_metrics",
    soft_time_limit=120,
    time_limit=150,
    **RETRY_KWARGS,
)
def sync_gsc_metrics(connection_public_id: str | None = None) -> dict[str, Any]:
    from apps.l3.seo import services
    from apps.l3.seo.models import GscConnection

    connection = (
        GscConnection.objects.filter(public_id=connection_public_id).first()
        if connection_public_id
        else GscConnection.objects.filter(status=GscConnection.STATUS_CONNECTED)
        .order_by("-created_at")
        .first()
    )
    if connection is None:
        return {"status": "skipped", "reason": "no_connected_gsc"}
    today = timezone.now().date()
    start = today - timedelta(days=3)
    key = f"sync-{connection.public_id}-{start.isoformat()}-{today.isoformat()}"
    return services.sync_gsc(
        connection_public_id=connection.public_id,
        start_date=start,
        end_date=today,
        idempotency_key=key,
    )
