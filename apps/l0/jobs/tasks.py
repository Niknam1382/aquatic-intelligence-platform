"""Celery tasks for the transactional outbox and worker heartbeats."""

from __future__ import annotations

import os

from celery import shared_task
from django.db import DatabaseError, OperationalError

from apps.l0.jobs import outbox
from apps.l0.jobs.models import WorkerHeartbeat
from apps.l0.jobs.services import record_heartbeat


@shared_task(
    name="jobs.tasks.process_outbox",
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
def process_outbox(batch_size: int | None = None) -> dict[str, int]:
    """Drain one bounded batch of outbox events.

    Handlers run inside database transactions and must not perform external
    network calls. External side effects belong to separate Celery tasks.
    """
    result = outbox.process_outbox(limit=batch_size)
    return result.as_dict()


@shared_task(
    name="jobs.tasks.archive_outbox",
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
def archive_outbox(limit: int | None = None) -> dict[str, object]:
    """Archive one bounded batch of processed outbox rows older than retention."""
    return outbox.archive_processed_events(limit=limit)


@shared_task(
    name="jobs.tasks.worker_heartbeat",
    ignore_result=True,
    acks_late=True,
    soft_time_limit=20,
    time_limit=30,
    max_retries=2,
    autoretry_for=(OperationalError, DatabaseError),
    retry_backoff=2,
    retry_backoff_max=30,
    retry_jitter=True,
)
def worker_heartbeat(name: str | None = None) -> None:
    record_heartbeat(
        WorkerHeartbeat.KIND_WORKER,
        name or os.environ.get("AIP_WORKER_NAME") or "worker",
    )


@shared_task(
    name="jobs.tasks.scheduler_heartbeat",
    ignore_result=True,
    acks_late=True,
    soft_time_limit=20,
    time_limit=30,
    max_retries=2,
    autoretry_for=(OperationalError, DatabaseError),
    retry_backoff=2,
    retry_backoff_max=30,
    retry_jitter=True,
)
def scheduler_heartbeat() -> None:
    """Runs on Celery Beat schedule; proves the scheduler is dispatching tasks."""
    record_heartbeat(WorkerHeartbeat.KIND_SCHEDULER, "scheduler")
