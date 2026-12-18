"""Outbox contracts for catalog events.

Consumers listed in A0.5 (seo, assistant, media, reporting) are later modules.
Until they exist, a catalog-owned consumer validates the canonical payload
and records a durable audit receipt. This keeps the producer/consumer contract
real without creating permanent dead-letter rows.
"""

from __future__ import annotations

import uuid

from apps.l0.core import hooks
from apps.l0.jobs.errors import PayloadValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler

CATALOG_EVENT_TYPES = (
    "catalog.product.published",
    "catalog.product.unpublished",
    "catalog.product.updated",
)


def handle_catalog_product_event(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    raw_product_id = payload.get("product_id")
    version = payload.get("version")
    try:
        product_uuid = uuid.UUID(str(raw_product_id))
    except (ValueError, TypeError) as exc:
        raise PayloadValidationError("catalog event requires a product_id UUID") from exc
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise PayloadValidationError("catalog event requires a positive integer version")
    hooks.emit_audit(
        actor_type="job",
        action="catalog.event.delivered",
        target_type="Product",
        target_public_id=str(product_uuid),
        module="catalog",
        source="worker",
        metadata={
            "event_id": str(event.event_id),
            "event_type": event.event_type,
            "schema_version": event.schema_version,
            "version": version,
        },
    )


def register() -> None:
    for event_type in CATALOG_EVENT_TYPES:
        register_handler(
            event_type,
            handle_catalog_product_event,
            name=f"catalog.handlers.{event_type}",
            replace=True,
        )
