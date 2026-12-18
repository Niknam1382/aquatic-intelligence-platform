# ADR-006 — Cache and shared-state strategy with Redis

- **Status:** Proposed (revised in Mission A0.1)
- **Date:** 2026-12-15

## Context

The app runs in one process today but should scale to multiple web processes or instances without a rewrite. Shared state must be externalized: sessions, cache, rate-limit counters, and the Celery broker.

## Decision

Use **Redis** for:
- Django cache backend (page fragments, expensive queries).
- Rate-limit counters (fixed window via atomic `INCR` with expiry) at application level.
- Celery broker (ADR-005).

Session storage is **not** in Redis: use **database-backed sessions** (PostgreSQL, ADR-007) for stronger auditability and simple restore. This keeps security state in PostgreSQL and avoids losing sessions on Redis flush.

Rules:
- Redis is an accelerator only. Losing all Redis data must not corrupt business data or lock users out permanently.
- Cache keys include language and permission scope. User-specific fragments are never served to another user.
- Do not use Redis as a source of truth for stock reservations, cart contents, sessions, or totals. Cart is persisted in PostgreSQL; Redis may cache read fragments.
- **No Redis distributed locks.** Mission A0.1 removed the earlier "distributed locks if needed" wording. Stock, checkout, payments, coupons, and ledger concurrency use PostgreSQL row locks and constraints inside short transactions (ADR-010, ADR-011, ADR-012). If a use case for a Redis lock appears later, it needs its own ADR with a concrete failure analysis. A lock that disappears when Redis restarts is not a safety control.
- Cache invalidation is versioned or time-bounded (short TTL) with explicit invalidation on writes for product pages.

## Alternatives considered

1. **Memcached.** Rejected: no persistence, no atomic counters pattern for queues, and Redis already serves as broker.
2. **Database cache.** Possible for tiny scale, but adds database load on hot pages.
3. **In-memory per-process cache.** Rejected: breaks with multiple workers and instances.

## Advantages

- Scales horizontally: any web instance can serve any request.
- Fast rate-limit enforcement across instances.

## Disadvantages

- One more container to operate and monitor.
- Cache invalidation bugs can show stale data.

## Consequences

- Security state (sessions, permissions) is not stored in Redis.
- Rate limiting has an application-level limiter plus reverse-proxy limits at the edge.

## Security implications

- Redis is bound to the Docker internal network, requires a password, and is not reachable from the internet.
- No personal data in cache keys.

## Performance implications

- Fragment caching targets the LCP element and repeated queries. TTLs keep memory bounded.

## Operational implications

- Redis data volume is small and memory-limited. Health check is part of readiness.

## Migration implications

- Moving from one instance to several needs no cache changes.

## Conditions that justify revisiting

- Measured session read latency from PostgreSQL becomes a bottleneck (would need an ADR revision; database sessions remain the default).
- Rate-limit workload needs a dedicated store.
- A future use case needs cross-process coordination that cannot use PostgreSQL row locks or SKIP LOCKED (would need a new ADR).
