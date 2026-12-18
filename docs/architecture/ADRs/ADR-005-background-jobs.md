# ADR-005 — Background jobs and scheduling

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

The system needs background work: reservation expiry, payment reconciliation, outbox consumption, notification sending, media processing, AI indexing, SEO audits, report generation, backups. Django 6.0+ includes a Tasks framework. Celery and RQ are mature alternatives.

## Decision

Use two layers:

1. **PostgreSQL transactional outbox** in the `jobs` module as the durable record of business async work (ADR-004).
2. **Celery with Redis broker** as the task execution engine, run by a dedicated `worker` container, and **Celery Beat** in a `scheduler` container for periodic jobs. Tasks are small and idempotent. A database-backed task record is created for tasks that matter for business state or need operator visibility.

Evaluate the built-in Django Tasks framework. Do not adopt it as the only engine now because its scheduling, monitoring, and operational maturity are newer than Celery's. Revisit after a stability period.

Queue rules:
- Queues: `default`, `outbox`, `notifications`, `media`, `ai`, `reports`.
- Retry with exponential backoff; max attempts per task type. Permanent failures move to dead-letter and alert.
- Periodic tasks are idempotent and safe to run twice (for example reservation expiry checks by `expires_at <= now()`).
- Long tasks (reports, reindex) must use bounded batches and be resumable.

## Alternatives considered

1. **Django Tasks framework only.** Tempting as built-in. Rejected as sole engine now: less operational tooling (monitoring, scheduling UI, established retry patterns).
2. **RQ.** Rejected: weaker scheduling story than Celery Beat.
3. **Database polling worker without any queue library.** Rejected: rebuilds what exists and gives up established retry tooling.
4. **No background jobs; run everything in requests.** Rejected: checkout latency and reliability suffer.

## Advantages

- Mature tooling for retries, scheduling, and monitoring.
- Business events remain durable in PostgreSQL even if Redis is flushed.
- Redis is already needed for cache, rate-limit counters, and the broker (ADR-006). Sessions are stored in PostgreSQL (ADR-007).

## Disadvantages

- Two components (broker plus outbox) add concepts to learn.
- Celery configuration needs care for Windows development; local development runs workers in Docker.

## Consequences

- The outbox consumer is the main producer of tasks. Producers never call `.delay()` inside a transaction for business-critical effects; they write an outbox row.

## Security implications

- Redis is not exposed publicly; it runs on the private Docker network and requires authentication.
- Task payloads are minimized.

## Performance implications

- Workers are isolated from web latency. Bounded concurrency avoids starving PostgreSQL.

## Operational implications

- Worker and beat health are monitored (heartbeat, queue depth, dead-letter count).
- Failed jobs do not corrupt business state; they are retried and alerted.

## Migration implications

- If Celery is replaced later, the outbox interface stays the same.

## Conditions that justify revisiting

- Django Tasks framework gains stable scheduling, monitoring, and proven maturity.
- Worker throughput requires a dedicated queue service.
