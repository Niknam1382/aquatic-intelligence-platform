"""Accounting scheduled tasks (deterministic reconciliation and alerts)."""

from __future__ import annotations

from typing import Any

from celery import shared_task

from apps.l4.accounting import services


@shared_task(name="apps.l4.accounting.tasks.run_reconciliation_task")
def run_reconciliation_task() -> dict[str, Any]:
    result = services.run_reconciliation()
    alert_result = services.evaluate_alerts()
    result["alerts_created"] = alert_result["created"]
    return result
