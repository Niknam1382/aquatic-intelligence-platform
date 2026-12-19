"""Celery tasks owned by assistant (RAG reconciliation, orphan sweep, retention purge, health)."""

from __future__ import annotations

from typing import Any

from celery import shared_task
from django.db import DatabaseError, OperationalError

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
    name="assistant.tasks.reconcile_rag",
    soft_time_limit=90,
    time_limit=120,
    **RETRY_KWARGS,
)
def reconcile_rag() -> dict[str, Any]:
    from apps.l2.knowledge import queries as knowledge_queries
    from apps.l2.knowledge.models import KnowledgeArticle
    from apps.l2.species.models import SpeciesProfile
    from apps.l3.assistant import retrieval

    indexed = 0
    for public_id in KnowledgeArticle.objects.filter(status="published").values_list("public_id", flat=True)[
        :200
    ]:
        indexed += retrieval.index_knowledge_article(public_id)
    for public_id in SpeciesProfile.objects.filter(status="published").values_list("public_id", flat=True)[
        :200
    ]:
        indexed += retrieval.index_species_profile(public_id)
    orphan = retrieval.sweep_orphans()
    return {
        "chunks_indexed": indexed,
        **orphan,
        "published_articles": knowledge_queries.count_published_articles(),
    }


@shared_task(
    name="assistant.tasks.sweep_rag_orphans",
    soft_time_limit=60,
    time_limit=90,
    **RETRY_KWARGS,
)
def sweep_rag_orphans() -> dict[str, int]:
    from apps.l3.assistant import retrieval

    return retrieval.sweep_orphans()


@shared_task(
    name="assistant.tasks.purge_ai_conversations",
    soft_time_limit=60,
    time_limit=90,
    **RETRY_KWARGS,
)
def purge_ai_conversations() -> dict[str, Any]:
    from apps.l3.assistant import services

    return services.purge_expired_conversations()


@shared_task(
    name="assistant.tasks.ai_provider_health",
    soft_time_limit=30,
    time_limit=60,
    **RETRY_KWARGS,
)
def ai_provider_health() -> dict[str, Any]:
    from apps.l3.assistant import services

    return services.provider_health_check()
