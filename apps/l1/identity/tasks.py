"""Celery tasks owned by identity."""

from __future__ import annotations

from celery import shared_task
from django.db import DatabaseError, OperationalError

from apps.l1.identity.throttle import cleanup_expired_failures


@shared_task(
    name="identity.tasks.cleanup_login_attempts",
    ignore_result=True,
    acks_late=True,
    soft_time_limit=30,
    time_limit=60,
    max_retries=3,
    autoretry_for=(OperationalError, DatabaseError),
    retry_backoff=5,
    retry_backoff_max=300,
    retry_jitter=True,
)
def cleanup_login_attempts(batch_size: int | None = None) -> dict[str, int]:
    """Delete one bounded batch of expired LoginAttempt fallback rows.

    Active throttle windows and lockouts are protected by the cleanup query.
    """
    deleted = cleanup_expired_failures(batch_size=batch_size)
    return {"deleted": deleted}
