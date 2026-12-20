"""Reporting outbox consumers: audit receipts for real business events.

No reporting projection writes business data; receipts keep event delivery
observable so produced events never dead-letter.
"""

from __future__ import annotations

from typing import Any

from apps.l0.audit import services as audit_services
from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler


def _receipt(event: OutboxEvent) -> None:
    audit_services.record(
        actor_type="job",
        action="reporting.event.received",
        target_type="OutboxEvent",
        target_public_id=str(event.event_id),
        module="reporting",
        source="worker",
        metadata={"event_type": event.event_type},
    )


def make_handler(event_type: str) -> Any:
    def _handle(event: OutboxEvent) -> None:
        _receipt(event)

    _handle.__name__ = f"handle_{event_type.replace('.', '_')}"
    return _handle


# Real event types produced by A7 modules that have no other domain consumer.
EVENT_TYPES = (
    "livestock.batch.created",
    "livestock.readiness.requested",
    "breeding.batch.created",
    "breeding.batch.sale_ready",
    "doa.claim.opened",
    "support.ticket.updated",
    "accounting.entry_posted",
    "accounting.reconciliation_issue",
    "accounting.alert_raised",
    "report.generated",
)


def register() -> None:
    for event_type in EVENT_TYPES:
        register_handler(
            event_type,
            make_handler(event_type),
            name=f"reporting.handlers.{event_type}",
            replace=True,
        )
