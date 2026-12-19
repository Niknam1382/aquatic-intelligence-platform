"""Permission-filtered retrieval over KnowledgeChunk (all filters in SQL before ranking)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from django.db import connection, transaction
from django.db.models import BooleanField, Q, QuerySet
from django.db.models.expressions import RawSQL

from apps.l0.core.search import build_and_prefix_query, build_or_prefix_query, normalize_text
from apps.l2.knowledge import queries as knowledge_queries
from apps.l2.species import queries as species_queries
from apps.l3.assistant.gateway import WORKFLOW_ALLOWED_SOURCES
from apps.l3.assistant.models import KnowledgeChunk

DEFAULT_LIMIT = 5


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def allowed_sources_for(workflow: str, configured: list[str] | None = None) -> tuple[str, ...]:
    base = WORKFLOW_ALLOWED_SOURCES.get(workflow, ())
    if not configured:
        return base
    return tuple(source for source in configured if source in base)


def _apply_permission_filter(
    qs: QuerySet[KnowledgeChunk],
    *,
    source_types: tuple[str, ...],
    language: str,
    owner_public_id: str | None,
    allow_private_sources: tuple[str, ...] = ("aquarium", "order"),
) -> QuerySet[KnowledgeChunk]:
    """All permission and visibility conditions are part of the SQL WHERE clause."""
    qs = qs.filter(source_type__in=source_types, language=language)
    public_q = Q(visibility="public", permission_scope="public")
    private_types = tuple(t for t in source_types if t in allow_private_sources)
    if owner_public_id and private_types:
        qs = qs.filter(
            public_q
            | Q(
                visibility="private",
                permission_scope=f"owner:{owner_public_id}",
                permission_owner_ref=uuid.UUID(str(owner_public_id)),
                source_type__in=private_types,
            )
        )
    else:
        qs = qs.filter(public_q)
    return qs


def retrieve(
    *,
    workflow: str,
    language: str,
    query: str,
    owner_public_id: str | None = None,
    configured_sources: list[str] | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[dict[str, Any]]:
    """Return ranked, permission-filtered chunks with citations."""
    source_types = allowed_sources_for(workflow, configured_sources)
    if not source_types:
        return []
    base = _apply_permission_filter(
        KnowledgeChunk.objects.all(),
        source_types=source_types,
        language=language,
        owner_public_id=owner_public_id,
    )
    normalized = normalize_text(query)[:200]
    rows = []
    if normalized:
        def _matched(tsquery: str):
            return (
                base.annotate(
                    rank=RawSQL(
                        "ts_rank(to_tsvector('simple', coalesce(search_text, '')), "
                        "to_tsquery('simple', %s))",
                        [tsquery],
                    )
                )
                .filter(
                    RawSQL(
                        "to_tsvector('simple', coalesce(search_text, '')) "
                        "@@ to_tsquery('simple', %s)",
                        [tsquery],
                        output_field=BooleanField(),
                    )
                )
                .order_by("-rank", "source_type", "source_id", "chunk_index")
                .values(
                    "id",
                    "source_type",
                    "source_id",
                    "title",
                    "content",
                    "url",
                    "source_version",
                    "permission_scope",
                )
            )

        and_tsquery = build_and_prefix_query(normalized)
        matched = _matched(and_tsquery)
        if not matched.exists():
            or_tsquery = build_or_prefix_query(normalized)
            if or_tsquery and or_tsquery != and_tsquery:
                matched = _matched(or_tsquery)
        rows = list(matched[: max(1, min(int(limit), 12))])
    if not rows:
        # Simple token overlap fallback still runs on the permission-filtered queryset.
        tokens = [t for t in normalized.split(" ") if len(t) >= 2][:6]
        qs = base
        for token in tokens:
            qs = qs.filter(search_text__contains=token)
        rows = list(
            qs.order_by("source_type", "source_id", "chunk_index").values(
                "id",
                "source_type",
                "source_id",
                "title",
                "content",
                "url",
                "source_version",
                "permission_scope",
            )[: max(1, min(int(limit), 12))]
        )
    citations: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        citations.append(
            {
                "ref": index,
                "source_type": row["source_type"],
                "source_id": str(row["source_id"]),
                "title": row["title"],
                "url": row["url"],
                "source_version": row["source_version"],
                "excerpt": row["content"][:240],
            }
        )
    return citations


# ---------------------------------------------------------------------------
# Indexing (outbox-driven) and de-indexing
# ---------------------------------------------------------------------------


def _upsert_chunks(
    *,
    source_type: str,
    source_id: uuid.UUID,
    language: str,
    chunks: list[dict[str, Any]],
    visibility: str = "public",
    permission_scope: str = "public",
    permission_owner_ref: uuid.UUID | None = None,
    source_version: int = 1,
    source_updated_at: datetime | None = None,
) -> int:
    with transaction.atomic():
        KnowledgeChunk.objects.filter(
            source_type=source_type, source_id=source_id, language=language
        ).delete()
        for index, chunk in enumerate(chunks):
            content = str(chunk.get("content", ""))[:4000]
            title = str(chunk.get("title", ""))[:300]
            if not content.strip():
                continue
            KnowledgeChunk.objects.create(
                source_type=source_type,
                source_id=source_id,
                language=language,
                visibility=visibility,
                permission_scope=permission_scope,
                permission_owner_ref=permission_owner_ref,
                title=title,
                content=content,
                content_hash=_hash(title + "\n" + content),
                search_text=normalize_text(title + " " + content),
                url=str(chunk.get("url", ""))[:400],
                chunk_index=index,
                source_version=source_version,
                source_updated_at=source_updated_at,
            )
    return len(chunks)


def remove_source(source_type: str, source_id: Any, *, language: str | None = None) -> int:
    try:
        source_uuid = uuid.UUID(str(source_id))
    except ValueError, TypeError, AttributeError:
        return 0
    qs = KnowledgeChunk.objects.filter(source_type=source_type, source_id=source_uuid)
    if language:
        qs = qs.filter(language=language)
    deleted, _ = qs.delete()
    return int(deleted)


def index_knowledge_article(article_id: Any) -> int:
    payload = knowledge_queries.get_article_for_indexing(article_id)
    if payload is None:
        remove_source("knowledge", article_id)
        return 0
    article_uuid = uuid.UUID(payload["public_id"])
    total = 0
    for translation in payload["translations"]:
        language = translation["language_code"]
        body = (translation.get("body") or "")[:3500]
        summary = translation.get("summary") or ""
        name = translation["title"]
        content = (summary + "\n" + body).strip()
        total += _upsert_chunks(
            source_type="knowledge",
            source_id=article_uuid,
            language=language,
            chunks=[
                {
                    "title": name,
                    "content": content,
                    "url": f"/{language}/knowledge/{translation['slug']}/",
                }
            ],
            source_version=payload["version"],
            source_updated_at=datetime.fromisoformat(payload["updated_at"]),
        )
    return total


def index_species_profile(species_id: Any) -> int:
    profile = species_queries.get_profile(species_id)
    if profile is None or profile.get("status") != "published":
        remove_source("species", species_id)
        return 0
    species_uuid = uuid.UUID(profile["public_id"])
    total = 0
    for language, translation in profile["translations"].items():
        ranges = "; ".join(
            f"{param}: {bounds['min']}-{bounds['max']}" for param, bounds in profile["ranges"].items()
        )
        content = " ".join(
            part
            for part in [
                translation.get("description") or "",
                translation.get("care_summary") or "",
                profile.get("care_requirements") or "",
                f"Care level: {profile.get('care_level')}" if profile.get("care_level") else "",
                f"Water ranges: {ranges}" if ranges else "",
            ]
            if part
        )
        total += _upsert_chunks(
            source_type="species",
            source_id=species_uuid,
            language=language,
            chunks=[
                {
                    "title": f"{translation['common_name']} ({profile['scientific_name']})",
                    "content": content,
                    "url": f"/{language}/species/{translation['slug']}/",
                }
            ],
            source_version=profile["version"],
        )
    return total


def index_public_chunks(
    *,
    source_type: str,
    source_id: Any,
    language: str,
    title: str,
    content: str,
    url: str = "",
    source_version: int = 1,
) -> int:
    """Generic public source indexer (store pages, etc.). Private sources call _upsert_chunks."""
    try:
        source_uuid = uuid.UUID(str(source_id))
    except ValueError, TypeError, AttributeError:
        return 0
    return _upsert_chunks(
        source_type=source_type,
        source_id=source_uuid,
        language=language,
        chunks=[{"title": title[:300], "content": content[:3500], "url": url[:400]}],
        source_version=source_version,
    )


def sweep_orphans() -> dict[str, int]:
    """Remove chunks whose public source is no longer published (de-indexing guarantee)."""
    from apps.l3.assistant.models import KnowledgeChunk as Chunk

    removed = 0
    knowledge_ids = set()
    for chunk in Chunk.objects.filter(source_type="knowledge").only("source_id").distinct():
        knowledge_ids.add(chunk.source_id)
    for source_id in knowledge_ids:
        if knowledge_queries.get_article_for_indexing(source_id) is None:
            removed += remove_source("knowledge", source_id)
    species_ids = set()
    for chunk in Chunk.objects.filter(source_type="species").only("source_id").distinct():
        species_ids.add(chunk.source_id)
    for source_id in species_ids:
        profile = species_queries.get_profile(source_id)
        if profile is None or profile.get("status") != "published":
            removed += remove_source("species", source_id)
    return {"removed_chunks": removed}


def chunk_count(*, source_type: str | None = None) -> int:
    qs = KnowledgeChunk.objects.all()
    if source_type:
        qs = qs.filter(source_type=source_type)
    return qs.count()


def sql_permission_probe(*, actor_public_id: str, language: str = "fa") -> list[dict[str, Any]]:
    """Diagnostics helper: confirms private chunks never match another owner by SQL."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM assistant_knowledgechunk WHERE visibility = 'private' "
            "AND permission_scope <> %s AND permission_owner_ref = %s",
            [f"owner:{actor_public_id}", actor_public_id],
        )
        row = cursor.fetchone()
    return [{"mismatched_private_scope_rows": int(row[0]) if row else 0}]


def index_product(product_id: Any) -> int:
    from apps.l2.catalog import queries as catalog_queries

    rows = catalog_queries.active_products_for_indexing(product_id)
    if not rows:
        remove_source("product", product_id)
        return 0
    total = 0
    for row in rows:
        product_uuid = uuid.UUID(row["public_id"])
        for translation in row["translations"]:
            language = translation["language_code"]
            total += _upsert_chunks(
                source_type="product",
                source_id=product_uuid,
                language=language,
                chunks=[
                    {
                        "title": translation["name"],
                        "content": " ".join(
                            [translation["name"], translation.get("description") or "", f"SKU: {row['sku']}"]
                        ).strip(),
                        "url": f"/{language}/catalog/{translation['slug']}/",
                    }
                ],
                source_version=int(row.get("version") or 1),
            )
    return total


def index_private_source(
    *,
    source_type: str,
    source_id: Any,
    owner_public_id: Any,
    language: str,
    title: str,
    content: str,
    url: str = "",
) -> int:
    """Index an owner-scoped private chunk (aquarium/order). Never visible to other users."""
    try:
        source_uuid = uuid.UUID(str(source_id))
        owner_uuid = uuid.UUID(str(owner_public_id))
    except ValueError, TypeError, AttributeError:
        return 0
    return _upsert_chunks(
        source_type=source_type,
        source_id=source_uuid,
        language=language,
        chunks=[{"title": title[:300], "content": content[:3500], "url": url[:400]}],
        visibility="private",
        permission_scope=f"owner:{owner_uuid}",
        permission_owner_ref=owner_uuid,
    )
