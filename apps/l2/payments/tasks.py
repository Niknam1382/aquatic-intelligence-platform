"""Celery tasks for payment reconciliation and captured-but-uncommitted recovery."""

from __future__ import annotations

import logging
from typing import Any

from celery import shared_task
from django.db import DatabaseError, OperationalError

logger = logging.getLogger("aip.payments.tasks")


@shared_task(
    name="payments.tasks.reconcile_payments",
    ignore_result=True,
    acks_late=True,
    soft_time_limit=90,
    time_limit=120,
    max_retries=3,
    autoretry_for=(OperationalError, DatabaseError),
    retry_backoff=10,
    retry_backoff_max=600,
    retry_jitter=True,
)
def reconcile_payments() -> dict[str, Any]:
    """Recovery sweep: verify unresolved attempts with authority and fulfil captures."""
    from apps.l2.payments import services

    fulfilment = services.fulfil_uncommitted_captured()
    reconciliation = services.reconcile_pending()
    logger.info("payments.reconcile_payments", extra={"fulfilment": fulfilment, "reconcile": reconciliation})
    return {"fulfilment": fulfilment, "reconciliation": reconciliation}
