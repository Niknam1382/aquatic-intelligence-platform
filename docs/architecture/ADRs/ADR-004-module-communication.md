# ADR-004 — Internal module communication and consistency boundaries

- **Status:** Proposed (revised in Mission A0.4: financial deduplication retention)
- **Date:** 2026-12-16
- **Verified on:** 2026-12-15 (design verification only; no database or application was run)

## Context

Modules must interact without direct manipulation of each other's models. Some operations need atomic guarantees (stock reservation, payment confirmation). Others can be asynchronous (notifications, search indexing, AI indexing, reporting refresh).

The Mission A0.1 text used two names for the outbox concept: `core_outbox` in this ADR and `OutboxEvent` in SYSTEM_ARCHITECTURE. That inconsistency is resolved here.

## Decision

Use three mechanisms, in this order of preference:

1. **Synchronous application service calls** inside one database transaction for operations that must be atomic. Example: `checkout` calls `inventory.reserve()` and `orders.create_order()` in one `transaction.atomic()` block. The caller is an orchestration module; domain modules do not call a module in a higher layer.
2. **Transactional outbox** for reliable asynchronous effects. The business module writes an outbox row in the same transaction as its state change. A worker polls/consumes rows, dispatches to registered handlers, marks rows processed, and retries with backoff.
3. **Public query interfaces** (`queries.py`) for read-only data needed by other modules or templates. Cross-module writes are never allowed directly.

### Canonical outbox names and ownership

- **Canonical domain concept:** transactional outbox event.
- **Django model:** `OutboxEvent` in the `jobs` app.
- **Database table:** `jobs_outbox_event`.
- **Owner module:** `jobs` (L0). The `jobs` module owns the table, migrations, indexes, and the consumer harness.
- **Producer permission:** any module writes an outbox row only by calling `jobs.outbox.publish(event_type, aggregate_type, aggregate_id, payload, schema_version=1)` inside its own database transaction. Producers never update or delete outbox rows and never insert with raw SQL. The runtime database role has `INSERT` and `SELECT` on `jobs_outbox_event`; the worker database role (or the same application role in the single-VPS deployment) has `SELECT` and `UPDATE` on `status`, `attempts`, `next_attempt_at`, `locked_until`, and `processed_at` columns. No module deletes rows; archiving is a `jobs` maintenance task with a dedicated role.
- **Consumer permission:** consumers read event rows through the `jobs` consumer harness. Consumers write only to their own idempotency table (`jobs_processed_event`) and their own domain tables.
- The legacy name `core_outbox` is removed from the architecture. A search for `core_outbox` must return no design reference.

### Outbox event row

`OutboxEvent`: `id` (bigint), `event_id` (UUID, unique), `event_type` (canonical event name), `schema_version` (integer, default 1), `aggregate_type`, `aggregate_id` (UUID string), `payload` (JSONB, non-commercial metadata and value snapshots only), `occurred_at` (TIMESTAMPTZ), `status` in `{pending, processing, processed, dead_letter}`, `attempts` (integer, default 0), `next_attempt_at`, `locked_until`, `processed_at`, `last_error` (redacted, truncated), `created_at`.

Indexes: `(status, next_attempt_at)`, `(aggregate_type, aggregate_id)`, and `UNIQUE (event_id)`.

### Event schema and versioning

- Every event has `event_type` in the canonical catalogue (`docs/architecture/SYSTEM_ARCHITECTURE.md` section 5.4 and the module event lists in section 6). Producers and consumers use the same string.
- `schema_version` increases only for a breaking payload change. Additive optional fields do not increase the version. A breaking change adds a new `event_type` (for example `shipment.delivered.v2`) or a new version consumed side by side until old consumers are removed.
- Consumers validate required payload fields and reject and dead-letter an invalid payload; they never guess missing values.
- Payloads carry identifiers and minimal value snapshots. They must not contain secrets, card data, passwords, tokens, or private ledger data, and must not carry unnecessary personal data (name, phone, address) when the consumer can read fresh data through an owner query.
- `payload` is not used for commercial truth that belongs in a table. Amounts in an event are integer Rial with an explicit currency code (see SYSTEM_ARCHITECTURE section 8.1).

### Delivery semantics, ordering, and deduplication

- **Delivery is at-least-once.** Exactly-once delivery is not claimed. Every consumer must be idempotent.
- **Deduplication:** each handler inserts `(event_id, handler_name)` into `ProcessedEvent` (table `jobs_processed_event`, unique `(event_id, handler_name)`) in the same transaction as its domain effect. A duplicate delivery hits the unique constraint and the handler returns without a second effect.
- **Ordering:** there is no global ordering guarantee. Events for one aggregate are written in commit order, but parallel workers may process them out of order. A handler that depends on order compares the aggregate's current state or a monotonic field (for example order status or reservation status) and ignores a stale event. A handler that needs strict per-aggregate order uses the aggregate advisory lock or the row lock on the aggregate and checks state; no design depends on outbox ordering alone.
- **Retry:** exponential backoff with jitter (for example 5 s, 30 s, 2 min, 10 min, 30 min), maximum 8 attempts per event/handler pair by default, configurable per handler. A failed attempt never rolls back the producer transaction.
- **Dead letter:** after the maximum attempts, the row moves to `status = dead_letter`, an alert is raised, and an operator resolves it from admin. The failure never silently changes business state.
- **Replay:** an operator replay resets `status` to `pending` with the same `event_id`. Already-processed handlers are no-ops because of `ProcessedEvent`. A handler that must re-run after an operator fix requires the operator to delete its `ProcessedEvent` row through a separate audited admin action; this is recorded in the audit log.
- **Stuck processing recovery:** a row in `processing` whose `locked_until` is in the past is reclaimable by another worker. Handlers are idempotent, so a reclaimed event cannot double-apply.

### Retention

- `processed` outbox rows are archived (moved to a history table) and may be deleted from the live table after a configurable retention period, default 30 days, by a `jobs` maintenance task. Dead-letter rows are kept until resolved and then follow the same retention. The archive keeps `event_id`, `event_type`, `aggregate_id`, and payload so an operator replay uses the same `event_id`.
- **Financial deduplication evidence is never purged on the 30-day schedule.** `ProcessedEvent` rows for financial and stock handlers (`accounting`, `payments`, `inventory`, `orders`, and any handler that posts money or moves stock) are retained indefinitely (or for the full retention period chosen in ODD-11 when that decision is made). The permanent guard is also the unique source key on the business record itself (`JournalEntry (source_type, source_id, external_key)` and the movement idempotency key): replaying an archived event after any retention period is a no-op. If an operator must re-run a handler, deleting its `ProcessedEvent` row is a separate audited admin action, and the unique source key still prevents a duplicate financial effect. Durable domain keys include `payment.captured:<attempt_uuid>`, `order.paid:<order_uuid>`, `refund.completed:<refund_uuid>`, `settlement.recorded:<settlement_uuid>`, and journal `UNIQUE (source_type, source_id, external_key)`; none depends on the 30-day outbox archive.

### Dependency rules (unchanged direction, restated)

- **Dependency direction: higher layer to lower layer only, L5 → L0.** L0 is the lowest layer and L5 the highest. A module in layer Ln may import only modules in layers lower than Ln (for example L3 may import L2, L1, L0), plus modules in its own layer only where the dependency table in SYSTEM_ARCHITECTURE section 5.1 explicitly lists them. A module must never import a module in a higher layer.
- **Shared kernel:** L0 is the shared foundation (`core` is the shared kernel; `audit`, `jobs`, `observability`, and `media` are L0 infrastructure modules). Any higher layer may import them. Within L0, modules import only `core` unless the table lists another allowed edge (for example `media` imports `core` and `audit`). No L0 module imports a higher layer.
- **Cycle prevention:** the layer contract and per-module allowed-dependency contracts are declared in import-linter and run in CI. A cycle is a contract violation even if every single edge is "downward". Same-layer edges are denied by default and allowed only by the explicit list in section 5.1.
- A shared application service is appropriate for a single cross-cutting stateless capability (for example `media.attach`). It is not appropriate for business rules that belong to one domain (for example order status transitions stay in `orders`).
- Events are facts in past tense (`order.paid`, `payment.captured`, `inventory.reserved`, `shipment.delivered`). They are not commands.
- Handler failures do not roll back the producer transaction. They retry; after max attempts they move to a dead-letter state that triggers an alert and requires operator action. Failures never silently change business state.

## Alternatives considered

1. **Direct model imports between apps.** Rejected: hidden coupling and ownership violations.
2. **Full message broker event-driven architecture (Kafka/RabbitMQ).** Rejected: operational cost for the current scale. Redis plus DB outbox is enough.
3. **Django signals.** Rejected as a primary mechanism: implicit, hard to test and to guarantee delivery. Not used for cross-module business events.
4. **Synchronous calls only.** Rejected: notifications and indexing failures would slow checkout or roll it back.
5. **Outbox named `core_outbox` in one document and `OutboxEvent` in another.** Rejected in Mission A0.2: one canonical name (`OutboxEvent`, table `jobs_outbox_event`) is required for code, migrations, and documents.

## Advantages

- Reliable delivery with no extra broker for business events.
- Simple to reason about, test, and debug with SQL.
- Clear atomic vs eventual boundary per operation.
- Naming and ownership are unambiguous.

## Disadvantages

- Outbox handlers add at-least-once behavior; every consumer must be idempotent.
- Polling latency (configurable, for example 1–2 seconds) for async effects.
- No ordering guarantee; handlers must tolerate out-of-order delivery.

## Consequences

- Outbox table (`jobs_outbox_event`), `ProcessedEvent`, and the consumer harness are part of the `jobs` module in Mission A1.
- Event catalogue is maintained in the architecture document per module.

## Security implications

- Event payloads must not contain secrets or unnecessary personal data. Consumers read fresh data through services when needed.
- Outbox rows are written only by the owning module through `publish`.
- `last_error` is redacted and truncated; it never stores provider response bodies with secrets or card data.

## Performance implications

- Outbox index on `(status, next_attempt_at)` keeps polling cheap. Archiving removes old processed rows.
- `FOR UPDATE SKIP LOCKED` lets parallel workers claim batches without contention.

## Operational implications

- Dead-letter rows are visible in admin and create an alert.
- Outbox lag (oldest pending row age) is a monitored metric with a 60-second alert threshold (assumption A-14).
- Operator replay is a recorded admin action.

## Migration implications

- New async consumers can be added without touching producers.
- The initial migration creates the table, indexes, and `ProcessedEvent` unique constraint.

## Conditions that justify revisiting

- Outbox volume or latency exceeds what one worker pool handles.
- Multiple independent deployables need the same events, which would justify a real broker.
- A requirement appears for strict global ordering, which the current at-least-once outbox does not provide.
