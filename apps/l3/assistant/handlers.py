"""Outbox contracts for AI/RAG indexing and SEO rebuilds."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l0.jobs.errors import PayloadValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler


def _payload_uuid(event: OutboxEvent, keys: tuple[str, ...]) -> uuid.UUID:
    payload: dict[str, Any] = event.payload if isinstance(event.payload, dict) else {}
    for key in keys:
        raw = payload.get(key)
        if raw:
            try:
                return uuid.UUID(str(raw))
            except (ValueError, TypeError) as exc:
                raise PayloadValidationError(f"{event.event_type} requires a UUID {key}") from exc
    raise PayloadValidationError(f"{event.event_type} requires one of {keys}")


def handle_knowledge_event(event: OutboxEvent) -> None:
    from apps.l3.assistant import retrieval

    article_id = _payload_uuid(event, ("article_id",))
    if event.event_type.endswith(".published"):
        retrieval.index_knowledge_article(article_id)
    else:
        retrieval.remove_source("knowledge", article_id)


def handle_species_event(event: OutboxEvent) -> None:
    from apps.l3.assistant import retrieval

    species_id = _payload_uuid(event, ("species_id",))
    if event.event_type.endswith(".published"):
        retrieval.index_species_profile(species_id)
    else:
        retrieval.remove_source("species", species_id)


def handle_catalog_event(event: OutboxEvent) -> None:
    from apps.l3.assistant import retrieval

    product_id = _payload_uuid(event, ("product_id",))
    retrieval.index_product(product_id)


def handle_ruleset_event(event: OutboxEvent) -> None:
    """Compatibility rule set published: no content to index, no-op resolution."""
    return None


def handle_reindex_event(event: OutboxEvent) -> None:
    from apps.l3.seo import services as seo_services

    seo_services.rebuild_audit_suggestions(actor_id=None)


def register() -> None:
    mappings = {
        "knowledge.article.published": handle_knowledge_event,
        "knowledge.article.unpublished": handle_knowledge_event,
        "species.profile.published": handle_species_event,
        "species.profile.unpublished": handle_species_event,
        "catalog.product.published": handle_catalog_event,
        "catalog.product.unpublished": handle_catalog_event,
        "catalog.product.updated": handle_catalog_event,
        "compatibility.ruleset.published": handle_ruleset_event,
    }
    for event_type, func in mappings.items():
        register_handler(
            event_type,
            func,
            name=f"assistant.handlers.{event_type}",
            replace=True,
        )
