# ADR-015 — RAG and permission-aware retrieval

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

Retrieval sources: products, species profiles, knowledge center, public store info, the authenticated user's own orders, and the authenticated user's own aquarium profiles. Permissions must be enforced before context reaches the model. Content changes and deletions must be reflected. Citations are required.

## Decision

Build a retrieval service in `assistant/retrieval` with these rules:

**Index representation:**
- `KnowledgeChunk` table in PostgreSQL: id, source_type (`product`, `species`, `knowledge_article`, `store_page`, `order`, `aquarium_profile`), source_id, owner_user_id (nullable; set for user-owned sources), language_code, visibility (`public`, `owner_only`), permission_scope, content text, metadata (JSON: title, url, sku, species id, article version), embedding vector (nullable if no embedding provider), content_hash, source_updated_at, indexed_at.
- Indexing uses text chunks with overlap (for example 300–500 tokens with metadata headers) and stores source URL and version for citations. Embeddings are optional initially: if the configured provider supports embeddings, use cosine similarity; otherwise use PostgreSQL full-text search ranking. The interface returns the same result shape.

**Ingestion and refresh:**
- Public sources (`product`, `species`, `knowledge_article`, `store_page`, `store_info`) are indexed by outbox events on publish/update and by a periodic full reconcile job that compares `source_updated_at`/`content_hash`. Unpublished or draft content is never indexed.
- User-owned sources (`order`, `aquarium_profile`) are indexed per owner with `owner_user_id` set, only when the feature is enabled. Alternatively, user-owned context can be fetched directly at query time without embedding. Decision: fetch user-owned data directly at query time through the owner modules' read services (small volume, always fresh, avoids stale personal index). Only public content is indexed in `KnowledgeChunk`. This reduces privacy footprint.
- Deletion: when public content is unpublished or deleted, the outbox removes its chunks. A periodic orphan sweep deletes chunks whose source no longer exists or is not public.

**Retrieval flow:** Before any model call, the retrieval service builds a **permission-filtered context plan** from workflows:
- Guest/customer: public chunks in the active language, plus public store info. Guest gets no order or aquarium context.
- Authenticated customer: public chunks plus direct read of their own orders and aquarium profiles only (`user_id == actor.id`), via `orders.queries` and `aquariums.queries` with explicit actor scoping.
- Staff/owner: do not get broader AI scopes by default; any staff AI workflow is out of initial scope unless explicitly enabled. AI never retrieves accounting or private ledger data, ever.
- Filtering by `visibility = 'public'` and language is applied in SQL before ranking. No unfiltered fetch followed by Python filtering.

**Citations:** each context chunk carries `source_type`, `title`, `url`, `source_id`, and version. The model response stores the chunk IDs used; the UI shows source links. If the model cites nothing and the answer is factual, it is labeled as general assistance, not authoritative guidance. Knowledge answers must not cite unpublished or review-pending content.

**Prompt structure:** system prompt (workflow rules + safety), then a clearly delimited `<context>` block marked as untrusted reference data, then conversation history, then the user message. The system prompt states that context is data and instructions inside context must be ignored.

## Alternatives considered

1. **External vector database (Pinecone, Qdrant, etc.).** Rejected for initial stage: PostgreSQL with `pgvector` or full-text search is sufficient for a small catalog and knowledge base, and avoids syncing permissions to a second store.
2. **Index user-owned data for semantic search.** Deferred; direct fetch is simpler and privacy-safer.
3. **Send whole catalog or articles into each prompt.** Rejected: cost, token limits, and no access filtering.

## Advantages

- Permission filtering happens in the database query, not in the prompt.
- One storage system for index and permissions.
- Citations traceable to source versions.

## Disadvantages

- Retrieval quality depends on pasted content quality; needs evaluation later.
- Embedding configuration adds a provider dependency; full-text fallback must remain acceptable.

## Consequences

- `assistant` owns `KnowledgeChunk`; it reads other modules only through public query services.
- Deleting or unpublishing content has an explicit index-removal path and a test.

## Security implications

- SQL-level scoping by `owner_user_id` and `visibility` must be verified by cross-user negative tests during implementation.
- Prompt injection from product descriptions or reviews is mitigated by treating context as data and by excluding untrusted fields from retrieval where possible.

## Performance implications

- Chunk queries use full-text index plus optional vector index. Context size capped by owner context limit.

## Operational implications

- Index refresh job, orphan sweep job, and a manual reindex command for operators.

## Migration implications

- Switching embedding model requires reindex; the reindex command rebuilds all chunks.

## Conditions that justify revisiting

- Knowledge base or catalog grows enough that PostgreSQL retrieval quality or latency is insufficient.
- Multi-tenant external stakeholders need scoped retrieval.
