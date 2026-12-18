"""Celery tasks owned by inventory."""

from __future__ import annotations

from celery import shared_task
from django.db import DatabaseError, OperationalError

from apps.l2.inventory.services import expire_due_reservations


@shared_task(
    name="inventory.tasks.expire_reservations",
    ignore_result=True,
    acks_late=True,
    soft_time_limit=60,
    time_limit=90,
    max_retries=3,
    autoretry_for=(OperationalError, DatabaseError),
    retry_backoff=5,
    retry_backoff_max=300,
    retry_jitter=True,
)
def expire_reservations(limit: int | None = None) -> dict[str, int]:
    """Expire due active reservation groups in bounded, skip-locked batches."""
    return expire_due_reservations(limit=limit)
