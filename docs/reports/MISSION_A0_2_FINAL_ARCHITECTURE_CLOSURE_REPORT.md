# Mission A0.2 — Final Architecture Closure & Implementation Readiness Report

- **Mission ID:** A0.2
- **Date:** 2026-12-15
- **Type:** Documentation-only final architecture audit, correction, consistency check, and readiness assessment
- **Status:** Complete (documentation only); independent architecture review pending; Mission A1 not started
- **Authority:** Authoritative result of Mission A0.2. Earlier reports (`MISSION_A0_ARCHITECTURE_REPORT.md`, `MISSION_A0_1_CORRECTION_REPORT.md`) are preserved unchanged.
- **Repository:** `aquatic-intelligence-platform` at `D:/GitHub Desktop/aquatic-intelligence-platform`

This report is divided into 10 numbered Parts. Parts 2, 4, 6, 7, and 8 include the exact final content of the corrected source documents. All checks are documentation checks; no application, database, provider, or browser test was executed.

## Part 1 — Final repository verification

| Item | Verified value |
| --- | --- |
| Absolute path | `D:/GitHub Desktop/aquatic-intelligence-platform` |
| Repository name | `aquatic-intelligence-platform` |
| Current branch | `main` |
| HEAD commit | `9f685435b9915d6788eb852b43fe45023f438ab1` |
| Remote URL | `https://github.com/Niknam1382/aquatic-intelligence-platform.git` (fetch and push) |
| Git working tree | Not clean: ` M README.md`, `?? .gitignore`, `?? docs/`, `?? tools/` (all documentation; `docs/` and `tools/` untracked) |
| Commit / push in A0.2 | None. No commit, no push, no branch change. |
| Application implementation | None. No `manage.py`, `package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, or `docker-compose.yml` exists. No Django code, models, migrations, APIs, views, templates, JS, payment adapter, dependency install, deployment, or provider call. |

**Read-only snapshot before editing:** 38 files (`README.md` + 37 files under `docs/`), SHA-256 manifest at system temp `a02/manifest_before.sha256`, manifest file SHA-256 `0bb64db6ced9f81d327e1017ab7b7b2b34c2697d6c9f45914e699b2b6e361248`.
**After A0.2 edits (before adding the report):** 38 files, manifest file SHA-256 `976b034cc2785b760d7b05261c10bbde37f33a6b7e5c07ab7443b433e9231c58`. 20 files changed, 0 deleted, 0 new among those 38; 18 unchanged. No misleading zero-file manifest was created.

**Exact files changed by Mission A0.2 (20 existing files):**

1. `README.md`
2. `docs/product/PRODUCT_BASELINE.md`
3. `docs/architecture/SYSTEM_ARCHITECTURE.md`
4. `docs/architecture/ADR_INDEX.md`
5. `docs/architecture/ADRs/ADR-003-postgresql-data-ownership.md`
6. `docs/architecture/ADRs/ADR-004-module-communication.md`
7. `docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md`
8. `docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md`
9. `docs/architecture/ADRs/ADR-011-payment-boundaries.md`
10. `docs/architecture/ADRs/ADR-012-financial-ledger.md`
11. `docs/architecture/ADRs/ADR-013-owner-private-ledger-isolation.md`
12. `docs/architecture/ADRs/ADR-017-deployment-topology.md`
13. `docs/architecture/OPEN_DECISIONS.md`
14. `docs/architecture/TRACEABILITY_MATRIX.md`
15. `docs/architecture/THREAT_MODEL.md`
16. `docs/architecture/TEST_STRATEGY.md`
17. `docs/architecture/diagrams/02-container-runtime.mmd`
18. `docs/architecture/diagrams/04-data-relationships.mmd`
19. `docs/architecture/diagrams/05-order-payment-workflow.mmd`
20. `docs/architecture/diagrams/06-deployment-topology.mmd`

**Files created in Mission A0.2:**

- `docs/reports/MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md` (this report; authoritative)
- `tools/validate_docs_a02.py` (read-only documentation validation script; no application code)
- Not in repository: read-only manifest and diff helper under system temp (`a02/`), not part of the project.

**Preserved unchanged:** `MISSION_A0_ARCHITECTURE_REPORT.md`, `MISSION_A0_1_CORRECTION_REPORT.md`, all other ADRs except ADR-003 (one money line), all other diagrams (01, 03, 07), `.gitignore`.

**Confirmation:** Mission A1 has not been started. No ADR status was changed to Accepted; all 21 ADRs remain Proposed. No business decision was silently resolved (ODD-23 to ODD-28 remain open).

## Part 2 — Critical architecture corrections

The complete final text of ADR-004, ADR-009, ADR-010, ADR-011, ADR-012, and ADR-013 is reproduced verbatim in the sub-parts below, in source order. The important final decisions are summarized here first:

| ADR | File path | Core corrections in A0.2 |
| --- | --- | --- |
| ADR-004 | `docs/architecture/ADRs/ADR-004-module-communication.md` | Canonical outbox: model `OutboxEvent`, table `jobs_outbox_event`, owned by `jobs`. `core_outbox` removed. Producer writes only via `jobs.outbox.publish`; worker updates status columns; at-least-once; dedupe `(event_id, handler_name)`; no ordering guarantee; schema versioning; retention 30 days; dead-letter + alert; safe operator replay; PII restrictions; bounded retry/backoff. |
| ADR-009 | `docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md` | Added `UNIQUE (id, definition_id)` on `ProductAttributeValue` so the composite FK from `ProductAttributeChoice` is valid. Added copied `product_type_id` with two composite FKs for product-type applicability. One authoritative trigger `catalog_assert_multi_choice_parent` (BEFORE INSERT OR UPDATE OF value_id, definition_id; parent lookup; SQLSTATE 23514; concurrency; migration; failure). Complete rule-to-mechanism table separates FK/CHECK/UNIQUE/trigger from service rules (bounds, required-at-publish). |
| ADR-010 | `docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md` | Selected Option A: pools are homogeneous by readiness class; mixed batch = several pools with the same `batch_ref`; reclassify movement transfers quantity. Formal bucket equations: per pool `on_hand`, `reserved`, `available = on_hand - reserved` for saleable classes; quarantined/unavailable/damaged are derived sums; `lost_total` is a cumulative historical counter from `mortality`/`loss`/`reconciliation_loss`, not a bucket. Full movement delta table. `StockReservationGroup` per submission with `submission_key UNIQUE`; allocation rows per line/pool; full-cart and group-level expiry atomicity. Bounded grace window (30 min after expiry, max hold 60 min) while a payment attempt is unresolved; late capture → `NEEDS_STOCK_RESOLUTION`. |
| ADR-011 | `docs/architecture/ADRs/ADR-011-payment-boundaries.md` | Unresolved attempt (`initiated`, `redirected`, `verification_pending`, `unknown`) blocks a new attempt; uncertain initiation blocks retry and requires operator evidence. Callback `NOK` is verified via verify/inquiry, never trusted alone. Capture recorded as durable payment fact in step 3a (with `payment.captured`), fulfillment in separate step 3b; inventory failure never rolls back capture. Complete `PaymentAttempt` and `PaymentIntent` state transition tables. Authoritative lock order. Timeouts 3 s connect / 8 s read / 15 s total, retry limits, circuit breaker, 1-minute reconciliation, 10/15-minute escalation, 2-minute claim TTL. Zarinpal inquiry and refund sources added. |
| ADR-012 | `docs/architecture/ADRs/ADR-012-financial-ledger.md` | Functional currency enforced by BEFORE INSERT trigger reading `LedgerConfig` (cross-table CHECK removed). Canonical money: integer Rial (`IRR`) with explicit currency; Toman display only via factor 10; ODD-17/ODD-26 remain open and do not conflict. Reversal triggers, partial unique index, no draft state in ledger tables, deferred balance trigger, runtime INSERT/SELECT-only role. Canonical events `shipment.delivered` and `order.completed` replace `order.delivered`. Day-one cost capture for ODD-24/ODD-25 without computing valuation/allocation. Accounting event reliability table. |
| ADR-013 | `docs/architecture/ADRs/ADR-013-owner-private-ledger-isolation.md` | Process credential matrix: in Stage 1 only `web` holds `aip_private` credential; `worker` and `scheduler` have no private credential or alias; backup/migrate use separate credentials and keys. Owner route requires owner flag + `private_ledger.access` + TOTP MFA + 15-minute password re-auth. Stage 1 residual risk still explicitly accepted in ODD-27; Stage 2 privilege matrix defined, not built. |

### 2.1 ADR-004 — module communication (complete final text)

````markdown
# ADR-004 — Internal module communication and consistency boundaries

- **Status:** Proposed (revised in Mission A0.2: canonical outbox name and delivery contract)
- **Date:** 2026-12-15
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

- `processed` rows are archived (moved to a history table or deleted) after a configurable retention period, default 30 days, by a `jobs` maintenance task. Dead-letter rows are kept until resolved and then follow the same retention. The retention value is aligned with ODD-22 (audit retention) at deployment; no business record depends on outbox row retention because business state is in domain tables.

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
````

### 2.2 ADR-009 — dynamic product attributes (complete final text)

````markdown
# ADR-009 — Dynamic product attributes

- **Status:** Proposed (revised in Mission A0.2: valid composite foreign keys, product-type applicability, single authoritative multi-choice mechanism)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15 (PostgreSQL constraint behavior is documented behavior; no database was run in this mission)

## Context

Products have type-specific structured attributes (shrimp grade, color, size; betta tail type; aquarium volume, dimensions, glass thickness; equipment wattage, flow rate). Commercial fields (price, SKU, status, stock) must stay first-class.

The Mission A0 draft used a `CHECK` constraint that read the attribute data type from the `AttributeDefinition` row. A normal PostgreSQL `CHECK` constraint cannot read rows in another table. That design was not implementable and was replaced in Mission A0.1.

The Mission A0.1 text left three gaps that Mission A0.2 closes:

1. The composite foreign key `(value_id, definition_id) REFERENCES ProductAttributeValue (id, definition_id)` had no matching `UNIQUE` or primary key on `ProductAttributeValue (id, definition_id)`. A primary key on `id` alone is not a valid target for that composite foreign key.
2. Multi-choice integrity was ambiguous between "service rule" and "small trigger"; one authoritative mechanism is required.
3. Product-type applicability (a value must belong to a definition of the product's type) was not enforced, and the integrity model was not stated rule by rule with exact mechanisms.

## Decision

Use **one `ProductAttributeValue` table with copied discriminators, typed columns, declarative constraints that only read columns in the same row, and composite foreign keys whose target columns carry matching unique constraints**, plus **one trigger for the multi-choice parent rule**. All tables are owned by `catalog`.

### Identifier type

`Product.id`, `AttributeDefinition.id`, `AttributeOption.id`, and `ProductAttributeValue.id` are internal big integers (Django `BigAutoField`). No cross-module reference is stored in these tables except `Product.primary_species_ref`, which is a UUID (section "Product fields outside attributes").

### Tables, columns, and constraints

- **`AttributeDefinition`**: `id`, `product_type_id` (FK `ProductType`), `key` (validated identifier), `data_type` in `{text, integer, decimal, boolean, measurement, choice, multi_choice}`, `unit` (for measurement, for example cm, L, W, ppm), `min_value`, `max_value` (nullable validation bounds), `is_filterable`, `is_required`, `sort_order`, `is_active`.
  - `UNIQUE (product_type_id, key)`.
  - `UNIQUE (id, data_type)` — target of the value discriminator composite FK.
  - `UNIQUE (id, product_type_id)` — target of the value product-type composite FK.
  - `data_type` is immutable while any value row references the definition (enforced by the composite FK `ON UPDATE RESTRICT`).
  - `product_type_id` is immutable while any value row references the definition (same composite FK `ON UPDATE RESTRICT`).

- **`AttributeOption`**: `id`, `definition_id` (FK `AttributeDefinition`), `slug`, `sort_order`, `is_active`.
  - `UNIQUE (definition_id, slug)`.
  - `UNIQUE (definition_id, id)` — target of the value and multi-choice option composite FKs.
  - Translations live in `AttributeOptionTranslation` (`option_id`, `language_code`, `label`), unique `(option_id, language_code)`.

- **`Product`** (existing catalog table): `id`, `product_type_id` (FK `ProductType`), and the commercial fields listed below.
  - `UNIQUE (id, product_type_id)` — target of the value product-type composite FK.
  - The product's `product_type_id` is immutable while it has attribute value rows (enforced by the value composite FK `ON UPDATE RESTRICT`). Changing a product's type requires removing or migrating values first through the catalog service.

- **`ProductAttributeValue`**: `id`, `product_id` (FK `Product`), `definition_id` (FK `AttributeDefinition`), `product_type_id` (copied discriminator from the product), `data_type` (copied discriminator from the definition), `value_text`, `value_int`, `value_decimal`, `value_bool`, `option_id` (nullable), `created_at`, `updated_at`.
  - **`UNIQUE (id, definition_id)`** — required target for the `ProductAttributeChoice -> ProductAttributeValue` composite foreign key. (This is the rule that was missing in Mission A0.1.)
  - `UNIQUE (product_id, definition_id)` — one value row per product and definition.
  - **Composite FK 1 (type):** `(definition_id, data_type) REFERENCES AttributeDefinition (id, data_type) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the copied `data_type` equals the definition's type; a value cannot contradict its definition's type. Also blocks changing a definition's `data_type` while values exist.
  - **Composite FK 2 (product-type applicability):** `(definition_id, product_type_id) REFERENCES AttributeDefinition (id, product_type_id) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the value's copied `product_type_id` equals the definition's product type.
  - **Composite FK 3 (product owns that type):** `(product_id, product_type_id) REFERENCES Product (id, product_type_id) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the product has the same product type as the definition. Together, FK 2 and FK 3 guarantee that a value can only reference a definition that applies to the product's type.
  - **Composite FK 4 (option ownership):** `(definition_id, option_id) REFERENCES AttributeOption (definition_id, id) ON UPDATE RESTRICT ON DELETE RESTRICT` with standard `MATCH SIMPLE` (enforced only when `option_id` is not null). Guarantees a selected option belongs to the same attribute definition.
  - **Row-local CHECK 1 (typed value):** one `CHECK` constraint that inspects only columns of this row (block below).
  - `product_type_id` and `data_type` copied columns are written by the catalog service from the product row and the definition row inside the same transaction; they are not client inputs. A direct write with a wrong copy fails FK 1, 2, or 3.

- **`ProductAttributeChoice`**: `id`, `value_id`, `definition_id` (copied discriminator), `option_id`.
  - **Composite FK A:** `(value_id, definition_id) REFERENCES ProductAttributeValue (id, definition_id) ON UPDATE RESTRICT ON DELETE CASCADE`. This FK is valid because `ProductAttributeValue` declares `UNIQUE (id, definition_id)`. `ON UPDATE RESTRICT` protects the discriminator; `ON DELETE CASCADE` removes choices when the parent value is deleted through the catalog service.
  - **Composite FK B:** `(definition_id, option_id) REFERENCES AttributeOption (definition_id, id) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the option belongs to the same definition as the value row.
  - `UNIQUE (value_id, option_id)` — no duplicate option on the same value row.
  - **Trigger `catalog_assert_multi_choice_parent`** (authoritative mechanism for the parent-type rule; see below) rejects a choice row unless its parent value row has `data_type = 'multi_choice'`.

### Type validation (row-local CHECK constraints)

`ProductAttributeValue` has one `CHECK` constraint (`catalog_productattributevalue_typed_value`) that inspects only its own columns:

| `data_type` | Required value column | Other value columns | `option_id` |
| --- | --- | --- | --- |
| `text` | `value_text IS NOT NULL` | `value_int`, `value_decimal`, `value_bool` null | null |
| `integer` | `value_int IS NOT NULL` | `value_text`, `value_decimal`, `value_bool` null | null |
| `decimal` | `value_decimal IS NOT NULL` | `value_text`, `value_int`, `value_bool` null | null |
| `boolean` | `value_bool IS NOT NULL` | `value_text`, `value_int`, `value_decimal` null | null |
| `measurement` | `value_decimal IS NOT NULL` | `value_text`, `value_int`, `value_bool` null | null |
| `choice` | `option_id IS NOT NULL` | all scalar value columns null | not null |
| `multi_choice` | all scalar value columns and `option_id` null | choices live in `ProductAttributeChoice` | null |

The constraint is written as an OR of one branch per allowed `data_type`. Because the copied `data_type` is tied to the definition by Composite FK 1, a value cannot contradict its declared type. An ordinary `CHECK` constraint is never used to read `AttributeDefinition`.

`min_value` and `max_value` bounds stay on `AttributeDefinition` and are validated by the catalog service on write, because a row-local `CHECK` cannot read them (see the integrity model table). The service errors are surfaced in admin forms.

### Authoritative multi-choice enforcement (one mechanism)

The rule "`ProductAttributeChoice` may reference only a parent `ProductAttributeValue` whose `data_type = 'multi_choice'`" is enforced by **one database trigger**. The catalog service also checks it and returns a friendly form error, but the trigger is the authoritative guard and the only mechanism relied on for integrity. The composite FKs cover definition and option ownership and are not replaced by the trigger.

- **Trigger name:** `catalog_productattributechoice_multi_choice_guard`.
- **Table:** `catalog_productattributechoice`.
- **Timing and event:** `BEFORE INSERT OR UPDATE OF value_id, definition_id ON catalog_productattributechoice FOR EACH ROW EXECUTE FUNCTION catalog_assert_multi_choice_parent()`.
- **Required parent lookup:** `SELECT v.data_type INTO v_type FROM catalog_productattributevalue v WHERE v.id = NEW.value_id AND v.definition_id = NEW.definition_id`. If no row is found, raise `check_violation` (SQLSTATE `23514`). Composite FK A also rejects that case; the trigger fails first with a clear message.
- **Behavior on insert:** if no parent row or `v_type <> 'multi_choice'`, raise `check_violation` with message `attribute choice requires a multi_choice parent value`. The insert fails and the transaction rolls back.
- **Behavior on update:** if `value_id` or `definition_id` changes, the same lookup runs against the new parent and rejects a non-multi-choice parent. Updates to `option_id` alone still pass through Composite FK B and `UNIQUE (value_id, option_id)`.
- **Parent type change:** the parent's `data_type` cannot change while it has value rows (Composite FK 1 `ON UPDATE RESTRICT`). A change to `ProductAttributeValue.data_type` alone fails Composite FK 1 because the referenced definition's type is unchanged. Therefore a value row that currently has choices cannot become a scalar row without deleting its choices first, which the catalog service does explicitly.
- **Concurrency:** the trigger runs in the inserting or updating transaction under PostgreSQL MVCC and reads the parent row as of that transaction. The parent row's type is protected by Composite FK 1 from concurrent change. Two concurrent inserts of choices against the same parent are serialized by the unique constraint `(value_id, option_id)` where applicable; different options may insert concurrently and both see the same immutable parent type.
- **Migration implementation:** the function and trigger are created in the first `catalog` migration with `migrations.RunSQL` inside `SeparateDatabaseAndState`, in the same migration that creates the tables and composite FKs. The reverse SQL drops the trigger and function. A migration comment states that Django does not model the trigger in `Meta`, so schema introspection includes it and restore/load tooling must not drop it.
- **Failure behavior:** PostgreSQL raises SQLSTATE `23514`. Django wraps it in `IntegrityError`. The admin form catches it and shows a field error; API/service callers receive a domain validation error. The transaction rolls back; no partial choice set is stored.

### Complete integrity model (rule → exact enforcement mechanism)

| # | Rule | Enforcement mechanism | Class |
| --- | --- | --- | --- |
| 1 | A value row's copied type equals its definition's type; a value cannot contradict the definition | Composite FK 1 `(definition_id, data_type) -> AttributeDefinition(id, data_type)` | Database constraint (FK) |
| 2 | A definition's `data_type` is immutable while values exist | Same Composite FK 1 with `ON UPDATE RESTRICT` (target `AttributeDefinition(id, data_type)` cannot change) | Database constraint (FK) |
| 3 | A definition's `product_type_id` is immutable while values exist | Composite FK 2 with `ON UPDATE RESTRICT` | Database constraint (FK) |
| 4 | A value's definition applies to the product's product type | Copied `product_type_id` + Composite FK 2 `(definition_id, product_type_id) -> AttributeDefinition(id, product_type_id)` + Composite FK 3 `(product_id, product_type_id) -> Product(id, product_type_id)` | Database constraint (FKs) |
| 5 | A product's product type cannot change while it has attribute values | Composite FK 3 with `ON UPDATE RESTRICT` | Database constraint (FK) |
| 6 | Exactly one scalar column, or `option_id`, is populated according to `data_type`; multi-choice rows contain no scalar value and no `option_id`; single-choice requires `option_id` | Row-local `CHECK` `catalog_productattributevalue_typed_value` on columns of the same row | Database constraint (CHECK) |
| 7 | Single-choice option belongs to the same definition | Composite FK 4 `(definition_id, option_id) -> AttributeOption(definition_id, id)` | Database constraint (FK) |
| 8 | Multi-choice parent row exists and has `data_type = 'multi_choice'` | Trigger `catalog_assert_multi_choice_parent` (authoritative) | Database trigger |
| 9 | Multi-choice link definition matches the parent value row's definition | Composite FK A `(value_id, definition_id) -> ProductAttributeValue(id, definition_id)` (target declared `UNIQUE (id, definition_id)`) | Database constraint (FK) |
| 10 | Multi-choice option belongs to the same definition | Composite FK B `(definition_id, option_id) -> AttributeOption(definition_id, id)` | Database constraint (FK) |
| 11 | No duplicate option on one multi-choice value | `UNIQUE (value_id, option_id)` | Database constraint (UNIQUE) |
| 12 | One value row per product and definition | `UNIQUE (product_id, definition_id)` | Database constraint (UNIQUE) |
| 13 | Referenced definition cannot be deleted; referenced option cannot be deleted; referenced option's definition cannot change | `ON DELETE RESTRICT` / `ON UPDATE RESTRICT` on FKs 1, 2, 4, A, B | Database constraint (FK actions) |
| 14 | Option deactivation does not destroy historical meaning | `AttributeOption.is_active = false`; rows and translations are kept; FK rows remain valid; queries hide inactive options from new selections | Service rule + data retention (no delete path in service) |
| 15 | A product cannot publish without its required attributes | `catalog.services.publish` checks that every active `AttributeDefinition` with `is_required = true` for the product's type has a value row; fails with a list of missing keys | Service validation (not a DB constraint) |
| 16 | Value is within `min_value`/`max_value` and uses the definition's unit | `catalog.services.set_attribute_value` compares the typed value with the definition bounds read in the same transaction; unit is copied from the definition at display time and is never a client field | Service validation (a row-local CHECK cannot read bounds from another table) |
| 17 | `key` is a valid identifier; labels are safe text | Form/model validator for `key`; translations rendered with Django autoescaping | Service/application validation |
| 18 | Attribute key unique per product type | `UNIQUE (product_type_id, key)` | Database constraint (UNIQUE) |

Notes:

- Service validation is never described as a database constraint. Rules 1–13 are enforced by PostgreSQL for every writer, including bulk tools that bypass the ORM. Rules 14–17 are service or application validation; a direct SQL insert that violates rule 16 can write an out-of-range value, so bulk imports and data migrations must call the service or run the validation report.
- Required-attribute validation happens at publish time, not at row insert time, because a draft product may be incomplete. The database guarantees the stored values are structurally valid; the service guarantees a published product is complete.

### Django implementation

- Models declare the columns, simple foreign keys, and the `CHECK` and `UNIQUE` constraints with normal Django `Meta.constraints`.
- Django's model layer does not model composite foreign keys or triggers directly. The composite foreign keys and the multi-choice trigger function/trigger are added in the same initial `catalog` migration with `RunSQL` inside `SeparateDatabaseAndState`, and their state is documented in the migration. The required `UNIQUE (id, definition_id)` on `ProductAttributeValue` is declared in `Meta.constraints` so Django state and the database agree.
- Normal ORM writes go through the catalog service, which sets `data_type` and `product_type_id` from the definition and product and fills the correct value column.
- The admin form is generated per product type from the definitions. Saving a value re-reads the definition and product type inside the transaction and refuses a mismatch.
- A schema test during implementation asserts that `UNIQUE (id, definition_id)` exists and that the composite FKs and trigger exist (`INV-22`).

### Query and index implications

- Indexes: `(definition_id, value_int)`, `(definition_id, value_decimal)`, `(definition_id, value_text) WHERE value_text IS NOT NULL`, `(definition_id, option_id) WHERE option_id IS NOT NULL`, `(product_id)`, `(definition_id, product_type_id)`, and `ProductAttributeChoice (option_id, value_id)`.
- Filtering by a definition key joins `AttributeDefinition` on `(product_type_id, key)` and the value table on `(definition_id, value_*)`. `is_filterable` keeps filter indexes selective.
- Facet counts per category and language are computed from the same indexed columns and cached; cache invalidation follows product publish and attribute change events.
- Filtering never needs a cast of text to number, because typed columns are separate.

### Update behavior when a definition changes

- Changing `data_type` while values exist is rejected by Composite FK 1 (`ON UPDATE RESTRICT`). A type change is a new definition plus a data migration; the old definition is archived.
- Changing `min_value`/`max_value` or `unit` does not rewrite existing values. The service runs a validation report over existing values and flags out-of-range values for review; the admin shows the count before saving.
- Adding a definition is data, not a migration. Removing a definition with values is rejected (`ON DELETE RESTRICT`); it is archived with `is_active = false`.
- Deleting an option that is referenced is rejected; it is deactivated. Deactivated options stay valid for historical values and are hidden from new selections.

### Data migration implications

- Definitions and options are seeded by a management command, not by hardcoded migration constants.
- A type change or option merge is a management-command-style data migration: create the replacement definition, backfill `ProductAttributeValue` rows in batches, verify counts, then archive the old definition. Existing wrong-type values are not silently dropped; they go to a review list.

### Concurrency implications

- Foreign keys, `CHECK` constraints, and the trigger are evaluated by PostgreSQL on every insert/update, so concurrent writes cannot bypass them.
- Only one value row per `(product_id, definition_id)` exists (unique constraint); concurrent admin saves on the same product and definition serialize on the unique index and one gets a clear conflict error.
- A definition type change is restricted while value rows exist; there is no window where a value row and its definition disagree.

### Product fields outside attributes

- Products keep first-class columns: `sku` (unique), `price_amount_rial` + `currency_code` (canonical money, SYSTEM_ARCHITECTURE section 8.1), `sale_price_amount_rial`, `sale_status` (draft, active, archived), `product_type_id`, `category_id`.
- **Shipping classification is owned by `shipping`.** `catalog` stores no `shipping_class` field and does not import `shipping`. `shipping` owns `ProductShippingClass` and `ProductShippingAssignment (product_id UUID, shipping_class_id)` keyed by the catalog product's UUID public identifier. `shipping.queries.classification(product_ids)` returns the class; checkout and order creation copy the classification code into the order-line snapshot as an opaque value. See the cross-module reference rules in SYSTEM_ARCHITECTURE section 5.3.
- **Species reference is an opaque external reference.** `catalog` stores `primary_species_ref` (a UUID value, no foreign key, no import of `species`) on `Product`. The product page is composed by the presentation layer (storefront views, L5), which calls `catalog.queries` and `species.queries` and passes the profile to the template. `catalog` never copies biological ranges.
- Display title, body, short description, care summary text, and localized slug live in `ProductTranslation` (owned by `catalog`).
- SEO metadata (meta title, meta description, canonical, robots) is owned by `seo` as `SeoMetadata` keyed by object type, object UUID, and language; `catalog` does not store SEO fields directly.
- No commercial field is stored in JSON. JSON is allowed only for raw imported provider data or non-commercial metadata.

## Alternatives considered

1. **Typed discriminator copied into the value row with constraints (selected).** The discriminator is tied to the definition by a composite FK; a row-local `CHECK` validates the typed columns; option ownership uses a composite FK; product-type applicability uses copied `product_type_id` with two composite FKs. Implementable in PostgreSQL, queryable with simple indexes, and compatible with Django (composite FKs added by migration SQL).
2. **Separate typed value tables** (`ProductAttributeText`, `ProductAttributeInt`, `ProductAttributeDecimal`, `ProductAttributeBool`, `ProductAttributeChoice`, ...). Rejected as the primary design: seven tables plus search/filter queries that union them; the rule "one value per product and definition across all types" needs cross-table enforcement or a uniqueness guard row; admin and reporting code gets larger. It would be a valid choice if the attribute count grew very large.
3. **Trigger-only validation with a copied discriminator.** Rejected as the sole mechanism: constraints are hidden from Django migrations and schema introspection, easier to forget when a table is restored or loaded by bulk tools, and harder to test. A trigger is kept only for the one rule that needs a parent lookup (rule 8).
4. **Child references only the primary key of `ProductAttributeValue` with a separate service check for definition ownership.** Rejected: a composite foreign key with `UNIQUE (id, definition_id)` gives declarative database integrity at no extra table and removes a class of bugs. The unique constraint on `(id, definition_id)` is cheap because `id` is already unique.

## Advantages

- Admin can add attributes without schema migrations.
- Database-level typing, product-type applicability, and option ownership; no value can contradict its type or use another type's definition or option.
- One authoritative, documented mechanism for multi-choice parent integrity.
- Fast indexed filtering for catalog facets.
- No `CHECK` constraint reads another table.

## Disadvantages

- Composite foreign keys and the multi-choice trigger are added by migration SQL because Django does not model them directly.
- More complex admin forms; needs per-type form generation.
- Range bounds, required-at-publish, and immutability of key/unit changes remain service-validated, not database-enforced.

## Consequences

- `catalog` owns `ProductType`, `Category`, `Product`, `AttributeDefinition`, `AttributeOption`, `ProductAttributeValue`, `ProductAttributeChoice`, `ProductImage`, `RelatedProduct`.
- `species` biology data does not live in attributes; livestock attributes refer to `species.SpeciesProfile` by opaque UUID for biological facts (ADR-019).
- `shipping` owns product shipping classification; `catalog` has no dependency on `shipping`.

## Security implications

- Admin attribute editing requires catalog permission. Attribute keys are validated identifiers; labels are auto-escaped text and cannot inject templates.
- Composite FKs, CHECK constraints, and the multi-choice trigger are database controls; the admin service is not the only guard.

## Performance implications

- Indexes on filterable definitions. Facet counts cached per category and language.
- No JSON extraction or text-to-number casts on hot filter queries.
- The trigger performs one indexed primary-key lookup per `ProductAttributeChoice` write; writes are low-volume admin operations.

## Operational implications

- Deleting a definition with existing values is restricted (archive instead of delete).
- Type changes are planned data migrations with verification counts.
- Bulk restore/load tools must preserve the migration-created trigger; a schema test asserts it exists.

## Migration implications

- Attribute definitions are data, seeded by a management command per product type at setup, not hardcoded in migrations.
- The composite FKs, `UNIQUE (id, definition_id)`, and the trigger are created together with the tables in the first catalog migration.

## Conditions that justify revisiting

- A product type grows a large set of type-only fields and a concrete table is simpler.
- A database-level range check becomes mandatory; that needs a trigger or a per-type table, not a cross-table `CHECK`.
- External PIM integration is required.
````

### 2.3 ADR-010 — live inventory model (complete final text)

````markdown
# ADR-010 — Live inventory model and concurrency control

- **Status:** Proposed (revised in Mission A0.2: split pools by readiness, formal bucket and movement mathematics, reservation groups, coordinated unknown-payment expiry)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15 (design verification only; no database or application was run)

## Context

The store sells live animals. Some are batch stock (shrimp), some are unique individuals (betta fish). Stock must never oversell under concurrent checkout. Stock changes must be auditable. Reservations must expire and release.

Mission A0.1 left these problems, which Mission A0.2 fixes:

1. A single readiness state on a `StockPool` contradicts a physical batch that contains animals in different readiness states (for example 60 ready, 25 under observation, 10 quarantined, 5 damaged).
2. The bucket formula and the `lost_total` relation were not formal; historical loss counters were mixed with current stock buckets.
3. Per-allocation idempotency keys included the allocation plan, so a retry with a different plan could be unsafe.
4. Reservation expiry was not coordinated with an unknown payment outcome.

## Decision

### 1. Inventory shape: split pools by readiness/saleability class (Option A)

Each `StockPool` is **homogeneous in one readiness/saleability class**. A physical batch that contains animals in different readiness states is represented by **several `StockPool` rows connected to the same product and the same opaque batch reference**. Moving animals from one readiness class to another is a stock movement between pools (a reclassification transfer).

- `InventoryItem` is the common parent carrying `product_id` (opaque catalog product UUID, no import of `catalog` models), item kind (pool or unit), and common attributes.
- **`StockPool` (batch):** `id`, `inventory_item_id`, `product_id` (UUID, opaque), `batch_ref` (opaque UUID of a breeding/livestock batch, nullable), `readiness_class` in `{in_quarantine, acclimating, temporarily_unavailable, damaged, ready_for_sale, ready_for_shipping}`, `on_hand`, `reserved`, `unit_cost_rial` (nullable cost reference), `location`, `notes`.
  - `CHECK (on_hand >= 0)`, `CHECK (reserved >= 0)`, `CHECK (reserved <= on_hand)`.
  - `CHECK (reserved = 0 OR readiness_class IN ('ready_for_sale', 'ready_for_shipping'))` — non-saleable stock can never hold a reservation.
  - `CHECK (readiness_class <> 'damaged' OR reserved = 0)` (implied by the rule above, kept explicit in documentation).
- **`StockUnit` (individual):** `id`, `inventory_item_id`, `product_id` (UUID, opaque), `public_code` (unique), `batch_ref` (opaque UUID, nullable), one exclusive `state` in `{quarantined, acclimating, unavailable, damaged, available, reserved, sold, lost}`, `shipping_ready_at` (nullable timestamp set by the packing inspection), optional `pool_ref` for animals temporarily grouped with a batch, individual photo asset UUIDs, notes.
  - **Why one exclusive state:** the Mission A0.1 separate readiness field allowed a unit to be both quarantined and available. With one state field that is impossible: saleable state is exactly `state = 'available'`; street-ready-for-shipping is `shipping_ready_at IS NOT NULL` checked at packing.
- **Readiness/saleability mapping for pools:**

  | `readiness_class` | Saleable? | Can be reserved? | Counts as quarantined / unavailable / damaged? |
  | --- | --- | --- | --- |
  | `ready_for_sale` | Yes (only class offered in cart) | Yes | No |
  | `ready_for_shipping` | Yes for fulfilment; not offered as new cart stock unless moved to `ready_for_sale` | No new reservation; packing only | No |
  | `in_quarantine` | No | No | Quarantined |
  | `acclimating` | No | No | Temporarily unavailable |
  | `temporarily_unavailable` | No | No | Temporarily unavailable |
  | `damaged` | No | No | Damaged |

- **Mixed-batch example:** the 100-animal batch becomes four pools with the same `batch_ref`: pool A `ready_for_sale` on_hand 60, pool B `acclimating` on_hand 25, pool C `in_quarantine` on_hand 10, pool D `damaged` on_hand 5. No animal can be in two classes; quarantined and available are disjoint by construction. Quarantined, temporarily unavailable, and damaged quantities are **derived sums over pools**, not stored columns. An animal that becomes ready is moved from pool B to pool A by a `reclassify` movement of quantity q (pool B −q, pool A +q; total `on_hand` for the item unchanged).

- **Option comparison (why Option A):**
  - Option B (quantified readiness sub-buckets on one pool) needs `ready_qty`, `quarantine_qty`, `acclimating_qty`, `unavailable_qty`, `damaged_qty`, `reserved_qty`, plus constraints that keep the sum equal to `on_hand` and that no quantity is in two categories. Every movement touches several columns and the availability formula becomes a multi-column CHECK; overlap bugs are possible.
  - Option A has one readiness class and two constrained numbers per pool (`on_hand`, `reserved`). Disjointness is structural (one column value per pool). Queries sum small groups of pools. Operational complexity is one extra step: a reclassification transfer between pools (wrapped in one transaction by `inventory.services.reclassify`). Breeding workflows already create pools per batch; a batch with several readiness classes is several pools with the same `batch_ref`. Integrity and simplicity win over the one extra movement.

### 2. Stock bucket semantics (unambiguous definitions)

| Quantity | Meaning | Physical presence | In `on_hand`? | Saleable? |
| --- | --- | --- | --- | --- |
| `on_hand` | Animals currently present at the facility in this pool (per pool). Total physical = sum over all pools and present units. | Yes | Yes (it is the pool total) | Not directly |
| `reserved` | Present units in this pool held by active reservations for checkout or paid-but-not-shipped orders. | Yes | Yes (included in `on_hand`) | No |
| `available` | Sellable-by-stock units in this pool: `on_hand - reserved` when `readiness_class IN ('ready_for_sale','ready_for_shipping')`, else 0. **Computed, never stored.** Only `ready_for_sale` pools are offered in cart. | Yes | Part of the total | Yes for `ready_for_sale`; fulfilment-only for `ready_for_shipping` |
| Quarantined | Sum of `on_hand` of pools with `readiness_class = 'in_quarantine'` (units in `state = 'quarantined'`). | Yes | Yes | No |
| Temporarily unavailable | Sum of `on_hand` of pools with `readiness_class IN ('acclimating','temporarily_unavailable')` (units in `state IN ('acclimating','unavailable')`). | Yes | Yes | No |
| `damaged` | Sum of `on_hand` of pools with `readiness_class = 'damaged'` (units in `state = 'damaged'`). Present but not saleable. | Yes | Yes | No |
| Sold | Units that left the facility through a verified sale. Cumulative, derived from `sale` movements; units in `state = 'sold'`. | No | No | No |
| `lost_total` | **Cumulative historical counter** of animals that left `on_hand` through death, loss, or a confirmed reconciliation shortage. Derived from movements; never a current stock bucket and never part of `on_hand`. | No | No | No |

Rules:

- **Physical stock** = sum of `on_hand` across all pools + count of units whose state is present (`quarantined`, `acclimating`, `unavailable`, `damaged`, `available`, `reserved`).
- **Saleable stock (cart)** = sum of `available` over pools with `readiness_class = 'ready_for_sale'` + count of units with `state = 'available'` (for the product).
- **Disjoint invariant (per pool):** `available = on_hand - reserved` for saleable pools, 0 otherwise. Because `on_hand` excludes lost stock and each animal belongs to exactly one pool class, no animal is counted in two buckets.
- **Sold and lost are not in `on_hand`.** A sale reduces `on_hand` and `reserved` by q and does not increase `lost_total`. Mortality/loss reduces `on_hand` by q and increases `lost_total` by q.
- **Damaged animal that later dies:** damaging q animals is a `reclassify` from the saleable (or other) pool to a `damaged` pool (no `on_hand` change overall, no `lost_total` change). When the damaged animal dies, a `mortality` (or `loss`) movement on the damaged pool reduces its `on_hand` by q and increases `lost_total` by q. The animal is counted once as physical while damaged, then once as lost; it is never counted in both at the same time and never double-counted in losses.
- **Sold animal returned by a customer:** a `customer_return` movement adds q to a new pool (normally `in_quarantine` or `temporarily_unavailable`) with the same `batch_ref`/product; the sale movement is not edited or reversed. The returned animal re-enters physical stock after inspection; if it is resellable it is reclassified to `ready_for_sale`. Accounting handles the refund/return as a separate financial event.
- **Supplier return:** a `supplier_return` movement removes q from a present pool (reduce `on_hand`, cancel reservation if any is released first) and does **not** increment `lost_total`; it is a separate disposition category visible in movement reports.
- **Mortality caused by damage:** recorded only through the `mortality`/`loss` movement on the damaged pool, as above.

### 3. Inventory ledger mathematics (formal)

`StockMovement` is append-only. Columns: `id`, `inventory_item_id`, `pool_id` (nullable FK `StockPool`), `unit_id` (nullable FK `StockUnit`), `kind`, `quantity` (> 0), `on_hand_delta` (signed integer), `reserved_delta` (signed integer), `from_pool_id` / `to_pool_id` (nullable, for `reclassify`), `from_state` / `to_state` (nullable, for unit state transitions), `reservation_id` (nullable FK `StockReservation`), `order_ref` (opaque UUID), `reason`, `reference_type`, `reference_id`, `actor_id`, `idempotency_key` (UNIQUE), `unit_cost_rial` (nullable, for intake/sale cost records), `cost_total_rial` (nullable), `created_at`.
Constraints: `CHECK (on_hand_delta IS NOT NULL)`, `CHECK (reserved_delta IS NOT NULL)`, `CHECK (quantity > 0)`, exactly one of `(pool_id, unit_id)` is not null (or both null for a group-level? no — every movement targets one item; keep exactly one). For pool rows, `from_pool_id`/`to_pool_id` are only set on `reclassify`.

**Equations (per `inventory_item_id`, enforced by the ledger service and checked by a daily reconciliation job):**

1. `on_hand(pool) = SUM(on_hand_delta)` over movements where `pool_id = pool.id`. For units, state changes are represented by `from_state`/`to_state` and presence is derived from the current state.
2. `reserved(pool) = SUM(reserved_delta)` over movements where `pool_id = pool.id`.
3. `available(pool) = CASE WHEN readiness_class IN ('ready_for_sale','ready_for_shipping') THEN on_hand(pool) - reserved(pool) ELSE 0 END`.
4. `lost_total(item) = SUM(quantity)` over movements of `kind IN ('mortality', 'loss', 'reconciliation_loss')`. **`lost_total` is a historical cumulative counter, not an inventory bucket.** It is never subtracted from or added to `on_hand`; the matching `on_hand_delta` of those movements already removed the animal from physical stock.
5. `sold_total(item) = SUM(quantity)` over movements of `kind = 'sale'` (historical counter, not a bucket).
6. `physical_total(product) = SUM(on_hand over all pools) + COUNT(units with present state)`.
7. `saleable_total(product) = SUM(available over ready_for_sale pools) + COUNT(units with state = 'available')`.
8. Database CHECKs remain the final guard on current values (`on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`, `reserved = 0` for non-saleable classes).

A `reclassify` movement writes two movement rows (one `-q` on the source pool, one `+q` on the destination pool) with shared `reference_id` = transfer UUID and one shared `idempotency_key` pair; the pair sums to zero for the item, and each pool equation stays exact.

**Movement type table (bucket deltas):**

| Kind | `on_hand_delta` | `reserved_delta` | Pool / unit change | `lost_total` effect | Notes |
| --- | --- | --- | --- | --- | --- |
| `intake` | +q | 0 | Adds q to a target pool class (usually `in_quarantine` or `ready_for_sale`) | 0 | Idempotent by `idempotency_key`; records `unit_cost_rial`/`cost_total_rial` if known |
| `reservation` | 0 | +q | Pool stays; unit `available -> reserved` | 0 | Requires `ready_for_sale`; q <= available under lock |
| `reservation_release` | 0 | −q | Unit `reserved -> available` | 0 | Explicit cancel/failure before payment; never on expired/committed row |
| `reservation_expire` | 0 | −q | Unit `reserved -> available` | 0 | Expiry job; skips while an unresolved payment attempt holds the group within the grace window (section 5) |
| `sale` | −q | −q | Pool `on_hand -= q, reserved -= q`; unit `reserved -> sold` | 0 | Commit after verified capture; requires active reservation or explicit stock-resolution path |
| `mortality` | −q | 0 (reservation released first if any) | Any present pool class; unit `-> lost` | +q | Death; allowed from damaged/weekly quarantine classes; reason and actor required |
| `loss` | −q | 0 (release first if any) | Any present pool class or damaged pool; unit `-> lost` | +q | Disappearance, cull, or destruction of damaged animal |
| `reclassify` (damage or readiness change) | −q source, +q destination (net 0) | 0 | Source pool → target pool; unit state change (for example `available -> quarantined`) | 0 | Used for damage, readiness changes, observation, and moving to `ready_for_shipping` |
| `reconciliation_gain` | +q | 0 | Into the counted pool/class (or unit state) | 0 | Physical count found more animals than recorded |
| `reconciliation_loss` | −q | 0 | From the counted pool/class | +q | Physical count found fewer; treated as lost, not as an edit |
| `manual_adjustment` | +q or −q | 0 | Targeted pool/class | 0 | Requires `inventory.adjust` capability, reason, actor; corrections are new movements, never edits |
| `customer_return` | +q | 0 | Into a new pool (normally `in_quarantine`) or unit state `quarantined` | 0 | Sold animal re-enters after inspection; original sale movement unchanged |
| `supplier_return` | −q | 0 | From a present pool/unit | 0 | Not counted as loss; separate disposition report |

Rules: every bucket or state change writes at least one movement in the same transaction; no code updates `StockPool.on_hand` or `reserved` without a movement; movements are never updated or deleted. A physical reconciliation creates a `StockReconciliation` record and one `reconciliation_gain` or `reconciliation_loss` movement per difference, with actor and reason.

### 4. Reservation granularity, groups, and idempotency

- **`StockReservationGroup`**: `id` (UUID public identifier), `submission_key` (UUID, **UNIQUE**), `order_ref` (opaque order UUID, nullable until order creation in the same transaction), `status` in `{active, committed, released, expired}`, `expires_at`, `expiry_deferred_until` (nullable), `created_at`, `updated_at`. One group covers **the whole cart submission**.
- **`StockReservation`**: `id`, `group_id` (FK), `inventory_item_id`, `pool_id` or `unit_id` (exactly one; CHECK), `order_line_ref` (opaque order-line UUID), `quantity` (> 0 for pools; 1 for units), `status` in `{active, committed, released, expired}`, `expires_at` (copied from group), `created_at`, `updated_at`.
  - `UNIQUE (group_id, order_line_ref, pool_id)` and `UNIQUE (group_id, order_line_ref, unit_id)` — one allocation row per line per pool/unit within a group.
  - `CHECK (quantity > 0)`; for a unit reservation, `quantity = 1`.
  - Partial unique index: at most one `active` reservation row for a given `(order_line_ref, pool_id)`/`(order_line_ref, unit_id)` (prevents double-hold for a line).
- **Relationship:** one `OrderLine` (opaque UUID) ↔ zero or more `StockReservation` rows across one group; one `StockReservation` ↔ exactly one pool or unit (an allocation). A single order line can consume more than one pool: checkout splits the line quantity across pools in ascending `id` order (no `FEFO`/`best` wording; the deterministic rule is ascending pool ID, later FEFO only if expiry data is added) and creates one reservation row per allocation slice.
- **Multiple lines for the same product:** each line has its own `order_line_ref`; allocation is computed for the whole cart under the same locks, so two lines cannot both claim the same last unit.
- **Full-cart atomicity:** the whole group, all reservation rows, all reservation movements, the order, and the checkout session state commit in one `transaction.atomic()` block. If any line cannot be fully allocated, the transaction rolls back and no reservation survives. A pool allocation is always for the full quantity of its slice; no partial slice survives.
- **Idempotency (fixes the Mission A0.1 key problem):** the **submission key** is the idempotency key and it identifies the group, not the allocation plan. `StockReservationGroup.submission_key UNIQUE` makes a repeated checkout submission return the existing group and its committed allocations, not a new allocation. The allocation plan is a deterministic child of the group; a retry never re-plans. If the first attempt failed before commit, no group row exists and the retry plans fresh. If the first attempt committed, the retry returns the existing group and verifies that its order_ref and line set match the submission; a mismatched retry is rejected as a conflicting submission, not silently merged. The server-side `CheckoutSession.idempotency_key` is the same submission key, so checkout returns the existing order and reservations for a duplicate POST.
- **Identity and reference types:** `order_ref` and `order_line_ref` are **UUID** strings (public UUID identifiers of `Order` and `OrderLine`), stored as `UUIDField` with no foreign key and no import of `orders`. `inventory_item_id`, `pool_id`, `unit_id` are internal big integers. `submission_key` is a UUID generated by the checkout service. `idempotency_key` exists on `StockMovement` as a UUID unique key (per movement row); reservation group idempotency is `submission_key`.
- **Reservation expiry atomicity:** expiry of a group is one transaction that locks the group and all its active reservation rows in ID order, checks that all are still `active` and due, marks all rows and the group `expired`, decreases `reserved` per row, and writes one `reservation_expire` movement per row. Either the whole group expires or none of it does. Partial job failure rolls back; re-running is harmless because rows are already `expired` and skipped.
- **Cross-module ownership:** `inventory` never imports `orders` or `checkout` and stores no foreign key to them. `orders` and `checkout` call `inventory.services` and `inventory.queries.reservations_for_order(order_ref)`; they never read inventory tables directly. `StockMovement.reservation_id` is a nullable FK to `StockReservation`; reservations are the source of reserve/release/expire/commit movements; movements never create reservations.

### 5. Reservation expiry coordinated with unknown payment outcomes

An unknown payment may have succeeded at the provider. Release is never proof that the customer was not charged. The expiry job and payment reconciliation follow this coordinated policy:

- **Unresolved payment definition:** an order's payment intent is unresolved while any attempt is in `initiated`, `redirected`, `verification_pending`, or `unknown` (ADR-011). 
- **Default hold:** `expires_at = created_at + TTL` (default 20 minutes, configurable). While the intent is unresolved, the expiry job **does not expire** the group and sets `expiry_deferred_until = min(expires_at + grace_window, created_at + max_hold)`. Defaults: `grace_window = 30 minutes`, `max_hold = 60 minutes` from group creation, both configurable. The reservation stays `active` and stock stays blocked during this window. This is a bounded grace period, not indefinite blocking.
- **Priority reconciliation:** attempts in `unknown` or stuck `verification_pending` are picked up by the reconciliation worker every minute (ADR-011). The job uses the provider inquiry/verify path where documented. Operator escalation opens when an unknown attempt is older than 10 minutes or a verification claim is stuck (ADR-011).
- **Cases:**
  1. **Unknown provider outcome, within grace:** reservation stays active; no new payment attempt is allowed (ADR-011); the customer sees "payment status is being confirmed"; reconciliation runs.
  2. **Payment inquiry pending, within grace:** same hold; no release.
  3. **Callback received, verification pending, within grace:** same hold; the verification result applies when it arrives.
  4. **Reservation expiry approaching while unresolved:** expiry is deferred to `expiry_deferred_until`; an alert is recorded when a group enters the grace window.
  5. **Expiry time passes while verification is active:** the same deferral applies; the verification claim is not cancelled.
  6. **Provider unavailable beyond the TTL and grace deadline passes:** the group is released (reserved decreases, `reservation_expire` movement), the group and rows become `expired`, and an operator `PaymentReconciliationIssue` is opened with priority; the attempt stays `unknown` until provider investigation resolves it. The customer sees pending status and is not told the payment failed.
  7. **Payment confirmed after reservation release:** the capture is recorded (ADR-011 step 3a), the order moves to `NEEDS_STOCK_RESOLUTION` (no negative stock), the owner is alerted, and resolution is one of: refund through the payments refund lifecycle, or fulfilment from newly available stock after a fresh availability check (manual or retry action). Recovery of stock is never automatic oversell.
  8. **Inventory replenishment or shortfall:** if other pools have available stock, an operator may reallocate through `inventory.services.reserve_existing_order(order_ref)` with a new reservation group in the same order and `order_ref`; the shortfall record is closed. If none, refund/DOA policy applies (ODD-03).
- **No indefinite blocking:** every deferred group has a hard `max_hold`; the daily reconciliation and alerting list any group past `expiry_deferred_until` that is still `active`. There is no automatic extension beyond `max_hold`.
- **Release is not proof of non-payment:** any flow that releases a reservation for a group whose intent is unresolved also opens/keeps a reconciliation flag; if a later verified capture arrives, it is recorded and handled by case 7.

### 6. Concurrency protocol and lock order

- Reservation runs inside `transaction.atomic()` in `inventory`.
- Lock the involved `StockPool`/`StockUnit` rows with `SELECT ... FOR UPDATE` in deterministic ascending item ID order (pool and unit IDs are independent sequences; order by `(item_kind, id)` or globally by `inventory_item_id` then pool/unit id — choose `inventory_item_id` ascending, then `pool_id`/`unit_id` ascending).
- Recompute available stock under the lock. If the total across pools is less than the line quantity, raise a domain error and roll back the whole cart transaction.
- Insert the `StockReservationGroup`, all `StockReservation` rows, and their `reservation` movements (increase `reserved`; `on_hand` unchanged). Commit. CHECK constraints are the final safety net.
- `StockReservationGroup.submission_key UNIQUE` prevents duplicate reservations on retries.
- The global lock order across modules is defined in SYSTEM_ARCHITECTURE section 7.5 and ADR-011 section "Lock ordering". Inventory follows it: `PaymentIntent` (if any) → `PaymentAttempt` → `Order` → `OrderLine` → `Coupon` → `StockReservationGroup` → `StockReservation` (by id) → `StockPool`/`StockUnit` (by `inventory_item_id`, then pool/unit id).

### 7. Sale commit, expiry, release, re-arming, and shortfall

- **Sale commit:** after verified capture, ADR-011 step 3b runs a short transaction: lock `Order`, lock the group's `StockReservation` rows in ID order, then the pool/unit rows in item order. If the group is `active` and not past its expiry (or `expiry_deferred_until`), mark rows and group `committed`; decrease `on_hand` and `reserved` by the reserved quantity (or set unit `sold`); write a `sale` movement. Requires `readiness_class = 'ready_for_sale'` (or unit state `available`/`reserved`); if the pool was moved to another readiness class before sale commit, raise a shortfall and do not commit. If the group is not `active` or stock is gone, do not touch stock; record a shortfall (`InventoryShortfall`) and let the order go to `NEEDS_STOCK_RESOLUTION`.
- **Expiry:** per section 5. Expiry job every minute locks overdue active groups with `FOR UPDATE SKIP LOCKED` in ID order, checks `expires_at <= now()` and status still `active`, and expires the whole group as one transaction.
- **Release:** explicit cancellation or failure before payment marks active rows/groups `released`, decreases `reserved`, and writes `reservation_release` movements. Releasing an already expired or committed reservation is rejected.
- **Re-arming:** a released or expired reservation is never changed back to `active`. A retry creates a new group (new submission key) after re-checking availability under lock. If an order still has an active, unexpired group (for example a payment retry on the same order), that group is reused, not duplicated.
- **Shortfall recovery:** if verified payment arrives after the group expired or was released and stock is no longer available, the payment is still recorded (ADR-011 step 3a), the order moves to `NEEDS_STOCK_RESOLUTION`, stock is never decremented below zero, and the owner is alerted to refund or fulfil from new stock. Re-allocation to another pool requires a fresh availability check and a new group.

### 8. Ledger, reconciliation, and diagram correction

- Kinds: `intake`, `reservation`, `reservation_release`, `reservation_expire`, `sale`, `manual_adjustment`, `mortality`, `loss`, `reclassify`, `reconciliation_gain`, `reconciliation_loss`, `customer_return`, `supplier_return`. Every change to a bucket writes a movement in the same transaction. Corrections are new movements, never edits.
- **Reconciliation:** a physical count creates a `StockReconciliation` record; differences become `reconciliation_gain` or `reconciliation_loss` movements with reason and actor. A daily job checks the equations in section 3 and opens an issue on mismatch.
- **Diagram correction:** in the ER diagram (`04-data-relationships.mmd`), one `StockReservationGroup` belongs to one order submission and contains one or more `StockReservation` rows; one `StockReservation` allocates one `InventoryItem` (pool or unit); one `StockReservation` produces zero or more `StockMovement` rows (reserve, release, expire, commit); one `InventoryItem` has zero or more `StockPool`/`StockUnit` children; `OrderLine` is referenced logically by zero or more reservations through an opaque UUID.

## Alternatives considered

1. **Check-and-decrement without locks (`UPDATE ... WHERE available >= n`).** Acceptable as an optimization for a single item, but weaker for multi-item carts and ledger rows. Row locks in a single transaction are clearer and testable with Django and PostgreSQL.
2. **Reservation per order line instead of per allocation.** Rejected: it cannot represent a line split across two stock pools, and it hides which pool is actually held.
3. **Redis-based reservations or Redis locks.** Rejected: Redis is an accelerator only (ADR-006); losing reservations would corrupt orders. Concurrency uses PostgreSQL row locks.
4. **Storing a computed `available` column.** Rejected as a stored value: it can drift from the buckets. It is computed from the constrained buckets and can be a generated column or query expression.
5. **Overlapping buckets (for example `on_hand` excluding reserved but including quarantined).** Rejected: it made lost/damaged double counting easy. Disjoint states with one formula are checkable by a single `CHECK`.
6. **Option B quantified readiness sub-buckets.** Rejected (see section 1): multi-column overlap risk and a more complex availability formula; split pools make disjointness structural.
7. **Idempotency key per allocation (`submission + line + pool`).** Rejected: a retry with a changed allocation plan could create a second hold or return a stale row. The key now identifies the whole submission (`StockReservationGroup.submission_key`).

## Advantages

- Database-enforced no-oversell invariant.
- Mixed physical batches are represented correctly; an animal cannot be simultaneously quarantined and available.
- Unambiguous physical versus saleable stock; lost stock is a historical counter and cannot be double counted.
- Full audit trail of every quantity and state change.
- Handles batch and individual stock in one model; a line can span pools.
- Retries are safe even after partial process failure because the group key is the submission key.
- Reservation expiry cannot be exploited to block stock indefinitely, and a confirmed payment is never lost because stock expired.

## Disadvantages

- Hot products can cause lock contention. Acceptable at this scale; watch with load tests.
- More moving parts than a single `stock` column.
- Multi-pool allocation needs deterministic ordering and more reservation rows per order.
- Reclassification between readiness pools adds movement rows and one operational step.

## Consequences

- Frontend validation is user experience only and never trusted.
- `inventory` owns `InventoryItem`, `StockPool`, `StockUnit`, `StockMovement`, `StockReservationGroup`, `StockReservation`, `StockReconciliation`, `InventoryShortfall`. `catalog` reads availability via `inventory.queries.availability(product_ids)`; cart, checkout, shipping, and support use inventory queries/services only.
- The late-payment-after-expiry, grace-window, and mixed-batch reclassification cases must be verified by automated tests during implementation; they have not been tested yet.

## Security implications

- Manual adjustments and loss reports require inventory permission and write an audit record with actor and reason.
- Mortality and loss are distinct from sales so accounting can separate COGS from wastage (ADR-012).
- Every reservation carries an opaque owner reference, so one customer's reservation cannot be committed by another order's flow.

## Performance implications

- Deterministic lock order avoids deadlocks. Indexes on `(status, expires_at)` for expiry scans, `(order_ref)` for order queries, and `(readiness_class)` for availability queries.
- `SELECT ... FOR UPDATE SKIP LOCKED` makes the expiry job parallel-safe without Redis locks.

## Operational implications

- Expired reservation job and reconciliation check run on schedule. Alerts on reservation/payment mismatch cases, groups past `expiry_deferred_until`, and `needs_stock_resolution` orders.
- The expiry job reads payment state through `payments.queries.order_payment_state(order_ref)` (allowed read interface) before deciding to expire; it never trusts a missing row as "unpaid".

## Migration implications

- Ledger, pools, units, constraints, reservation groups, and unique keys are created together in the first inventory migration; no retrofit allowed.
- Movement cost columns (`unit_cost_rial`, `cost_total_rial`) are part of the initial schema so that ODD-24 valuation never needs a destructive redesign (ADR-012).

## Conditions that justify revisiting

- Measured contention on very hot products requires batched or partitioned pools.
- Weighted-average or FIFO stock valuation (ODD-24) requires cost layers per pool; add them without changing bucket semantics.
- Marketplace multi-seller stock requires separate ownership scopes.
````

### 2.4 ADR-011 — payment boundaries (complete final text)

````markdown
# ADR-011 — Payment integration boundaries, external calls, and idempotency

- **Status:** Proposed (revised in Mission A0.2: safe retry, NOK verification, capture/fulfilment separation, lock order, complete state machines)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15 (official Zarinpal documentation checked; no live provider call was made and no database or application was run)

## Context

Initial gateway candidates are Zarinpal and BalePay. Gateways must be enable/disable-able by configuration. Payment confirmation is a distinct financial event (not order creation). Duplicate callbacks must not duplicate effects. Provider capabilities must not be assumed.

Mission A0.1 established external calls outside database locks, timeouts as `unknown`, and Zarinpal amount semantics. Mission A0.2 closes four release-critical gaps:

1. An `unknown` attempt allowed a new attempt; that creates a double-charge risk. A new independent attempt must not be created while any earlier attempt is unresolved.
2. `Status=NOK` in the callback was allowed to mark an attempt failed without provider verification. Callback parameters are untrusted; `NOK` is now a trigger for verification/inquiry, not proof.
3. Verified capture and inventory commit were in one transaction; an inventory failure would have rolled back the record of a real external payment. Capture is now recorded as a durable payment fact in its own short transaction, and fulfilment is a separate step that can end in shortfall.
4. The authoritative lock order, timeout/reconciliation parameters, and complete state transition tables were missing.

## Sources checked (2026-12-15)

Official Zarinpal documentation pages:

| Topic | Source URL |
| --- | --- |
| Connection guide: request fields (`merchant_id`, `amount`, optional `currency` IRR/IRT, `description`, `callback_url`, `metadata` with `mobile`, `email`, `order_id`), `authority`, redirect `StartPay`, callback `Authority`/`Status`, verify codes 100/101, note that verify returns 100 once and 101 on later calls | https://www.zarinpal.com/docs/paymentGateway/connectToGateway |
| Currency: `currency` parameter IRR (Rial) or IRT (Toman) | https://www.zarinpal.com/docs/paymentGateway/moreFeatures/currency |
| Session validation / auto-verify and `metadata.auto_verify`; bank validation timing | https://www.zarinpal.com/docs/paymentGateway/moreFeatures/session-validation |
| Error list (for example -50 amount mismatch, -51 not paid, -53 merchant mismatch, -54 invalid authority, 101 already verified) | https://www.zarinpal.com/docs/paymentGateway/errorList |
| Status inquiry (`authority` input; status `VERIFIED`, `PAID`, `IN_BANK`, `FAILED`, `REVERSED`) | https://www.zarinpal.com/docs/paymentGateway/otherMethods/Inquiry |
| Refund (`method` `PAYA` or `CARD`, refund inquiry with `refund_status` `SUCCESS`/`PENDING`/`FAILED`) | https://www.zarinpal.com/docs/apiDocs/query/refund |
| Python SDK verify page (code 100 vs 101 handling, amount from database) | https://www.zarinpal.com/docs/sdk/python/method/verify |
| Python SDK request page (amount documented in Rial, default currency IRR, minimum 10,000 Rial) | https://www.zarinpal.com/docs/sdk/python/method/request |
| Node SDK request page (currency default IRR, other IRT) | https://www.zarinpal.com/docs/sdk/nodejs/method/request |

BalePay: no official merchant API documentation was confirmed. Third-party packages describe Bale wallet invoices and test tokens. No capability is assumed (ODD-18).

Official sources leave one point ambiguous: the request API accepts an optional `currency` of `IRR` or `IRT`, while the request and verify pages document `amount` as an integer **in Rial** and the verify parameter table has no `currency` field. Therefore the adapter must not assume that a Toman request amount is passed unchanged to verify. This is recorded as ODD-28 and handled by the Rial-only initial boundary below.

## Decision

Define a provider-neutral **`payments`** module with an adapter interface:

```
PaymentGateway(Protocol):
  create_payment(intent, attempt) -> PaymentInitiation  # provider reference, redirect URL or handoff data
  verify_payment(intent, attempt, provider_ref, expected_amount, expected_currency, payload) -> VerificationResult
  query_payment(intent, attempt, provider_ref) -> VerificationResult  # status inquiry; only where documented
  refund(payment, amount, reason) -> RefundResult  # only if provider documents it
  capabilities() -> GatewayCapabilities  # feature flags per provider
```

Core entities (owned by `payments`):

- `PaymentProvider` (config row: code, display name, enabled flag, environment sandbox/live, encrypted credentials reference, priority, currency support, documented capabilities, `auto_verify_expected`). Disabling a provider only stops new initiations. Existing intents, attempts, and callbacks remain valid.
- `PaymentIntent` (order_ref UUID opaque, amount_rial integer, currency_code `IRR`, status, idempotency_key UNIQUE, provider, expires_at, created_at, updated_at). A retry under the same intent creates a new attempt only when the retry rule below allows it; a retry never creates a new intent.
- `PaymentAttempt` (canonical model and table name; one row per provider attempt): intent FK, `attempt_no`, provider, `idempotency_key` UNIQUE, `provider_reference` (for Zarinpal the `authority`), `provider_amount` and `provider_currency` (exact values sent), `provider_order_id` (our UUID sent in `metadata.order_id` for operator correlation), `amount_rial`, `currency_code`, `status`, `verification_claimed_at`, `verification_claim_token`, `resolved_at`, `resolution_reason`, minimal raw request/response metadata (JSON, non-commercial payload only), created_at. `UNIQUE (provider, provider_reference)` where not null; `UNIQUE (intent, attempt_no)`.
- `Refund` (attempt FK, amount_rial, reason, status, provider_reference, idempotency_key, created_by). Refunds are separate rows; the attempt's capture fact is not edited.
- `PaymentReconciliationIssue` (intent/attempt references, kind, priority, opened_at, resolved_at, resolution, operator).
- `ProviderCallbackLog` (minimal receipt record: provider, received_at, correlated attempt, outcome category; no card data).

### Amount and currency boundary

- All stored amounts are **integer Rial (IRR)** with explicit `currency_code = 'IRR'` (SYSTEM_ARCHITECTURE section 8.1). Toman (IRT) is a display/denomination view only: Toman = Rial / 10, displayed without silent rounding.
- The adapter converts to the provider's documented unit at the boundary only. Under the safe initial boundary the adapter sends `currency: "IRR"` and `amount` in Rial, and sends the same integer Rial amount to verify. It stores the exact sent values in `provider_amount`/`provider_currency` and the expected values on the attempt.
- Enabling `IRT` requests requires a passing sandbox test that proves the verify amount unit (ODD-28). Until then, the adapter rejects configuration that would send `IRT`.
- No silent multiplication or division exists anywhere in the payment path.

### Rule: external calls never run inside a lock-holding transaction

A provider HTTP call must not run inside `transaction.atomic()` and must not hold an order, inventory, intent, or attempt row lock. `payments` uses explicit connect and read timeouts per provider and no unbounded retry in the request path.

**Timeout and retry parameters (initial defaults, configurable per provider):**

| Parameter | Initial default | Rule |
| --- | --- | --- |
| Connect timeout | 3 s (range 3–5 s) | Set at implementation; bounded |
| Read timeout | 8 s (range 5–10 s) | Set at implementation; bounded |
| Total request deadline | 15 s | Hard bound for request-path provider calls |
| Request-path retry | 0 for `create_payment`; 0 for `verify_payment` | No automatic retry that could create a second session or hide an unknown outcome |
| Worker retry | Bounded | `query_payment`/`verify_payment` in reconciliation: at most 2 attempts per run with 2 s backoff; runs are scheduled, not tight loops |
| Reconciliation schedule | Every 1 minute | Picks up attempts needing inquiry/verification |
| Unknown attempt escalation | 10 minutes | Open an operator `PaymentReconciliationIssue` with high priority |
| Stuck verification claim | Claim TTL 2 minutes | Another worker may reclaim; original holder's late result becomes a no-op |
| Attempt inquiry backoff | 1 m, 5 m, 15 m, 1 h, 6 h, then every 12 h | Continues until resolved; operator involved at escalation |
| Circuit breaker | 5 consecutive provider transport failures per provider opens for 60 s, then half-open probe | While open, new initiations return a clear "payment temporarily unavailable" message and do not create sessions; existing callbacks and reconciliation continue |
| Reservation grace window | 30 minutes after reservation expiry; max hold 60 minutes from group creation | ADR-010 section 5; configurable |

### Rule: unresolved payment blocks a new attempt (safe retry)

**No new independent payment attempt is created for an intent while any earlier attempt of that intent is unresolved, unless the provider supplies a documented idempotency or authoritative inquiry mechanism that makes the retry safe.** For Zarinpal no create-payment idempotency key is documented, so the default is blocking.

- **Unresolved attempt statuses:** `initiated`, `redirected`, `verification_pending`, `unknown`. A `redirected` attempt may still be paid by the customer at the provider, so it also blocks.
- **New attempt allowed only when:** every earlier attempt of the intent is terminal (`failed`, `expired`, `amount_mismatch` for a mismatched attempt resolved as failed-not-paid, or `verified`/`reversed` when a separate order-level retry is not needed) AND the payment intent is not already authorized. `verified` attempts of the same intent make the intent authorized; no second charge is allowed for an authorized intent.
- **User-visible state:** when an attempt is unresolved, the order page shows "payment status is being confirmed", the order remains payment-pending, and the retry button is disabled. The customer may return to an existing `redirected` provider session through the stored redirect URL if the session is still valid. No new session is created.
- **Server-side restriction:** `payments.services.initiate` checks under a lock on the intent and its attempts that no unresolved attempt exists and the intent is not authorized; otherwise it returns the existing attempt state and does not call the provider.
- **Reconciliation priority:** `unknown` attempts and attempts with a stuck `verification_pending` claim are processed by the reconciliation worker every minute; provider status inquiry (`query_payment`) is used where documented (Zarinpal `authority` inquiry returns `VERIFIED`, `PAID`, `IN_BANK`, `FAILED`, `REVERSED`).
- **Manual resolution:** an operator can resolve an attempt only with recorded evidence (provider panel transaction record or inquiry result) and a reason. The action is audited. Manual "mark failed" is allowed only when the provider evidence shows the authority is failed, invalid, or not present; it is never used to force a retry on an ambiguous attempt.
- **Maximum time before escalation:** 10 minutes for `unknown`/initiation-timeout attempts, 15 minutes for stuck `verification_pending`. The customer is never shown a false "failed" state; if the provider is unreachable beyond the reservation grace window, ADR-010 releases stock and the order awaits resolution.

### Uncertain payment initiation

The risky case is: the provider may have created a payment session, but the HTTP response timed out before the application received the authority.

1. The attempt row was committed in `initiated` state with our `provider_order_id` (UUID) before the call.
2. The call fails with timeout, connection reset, 5xx, or unreadable response: a short transaction sets status `unknown` with `provider_reference = NULL` and keeps `provider_order_id`. It is **not** `failed`.
3. Because no authority is stored, `verify` cannot be called. Reconciliation uses provider status inquiry only when an authority exists. For an authority-less `unknown`:
   - No new attempt is allowed for the intent.
   - The reconciliation worker records the attempt on the operator issue list (provider panel/merchant report check by `provider_order_id`/amount/time). If Zarinpal documents a merchant transaction list or report API usable for this correlation, the adapter may use it behind a capability flag; none is assumed now.
   - The operator checks the provider panel. If no session/charge exists, the operator resolves the attempt as `failed` with reason `provider confirmed no session` and a recorded operator identity; the intent then allows a new attempt. If a session exists and was paid, the operator can obtain the authority/ref and record it through the reconciliation path, which runs the normal verification rules before confirming.
4. The customer sees pending status; the reservation grace and max hold rules apply. The system never automatically creates a second session while the first is ambiguous.

### Callback handling, including `NOK`

Public endpoint `/payments/callback/<provider>/<intent_public_id>/`. It loads the intent by unguessable UUID; callback query parameters are untrusted input. `Status=OK` or `Status=NOK` is never treated as proof of payment success or failure.

**Callback step 1 — short claim transaction (no network):**

- Load the attempt by the stored `provider_reference` (authority) correlated with this intent. If the authority does not match any stored attempt for this intent, record a rejected `ProviderCallbackLog` and stop; do not create payment state from an unknown authority.
- Lock `PaymentIntent` then `PaymentAttempt` (global lock order).
- If the attempt is already `verified` and the intent is `authorized`: return the stored result (no new effects).
- If another verification is in flight with a fresh claim (`verification_claimed_at` within 2 minutes): do not start a second verification; return "processing" and let the result page read state.
- Otherwise set status `verification_pending`, set a unique `verification_claim_token` and `verification_claimed_at`, and commit.
- A `NOK` callback uses the same correlation and claim path. It does **not** mark the attempt failed in step 1.

**Callback step 2 — server verification outside any transaction (no locks):**

- Call `verify_payment(intent, attempt, authority, expected_amount, expected_currency, payload)` with the provider's verify endpoint and explicit connect/read timeouts.
- For a `NOK` callback, the same verification/inquiry is used: if verify returns a documented not-paid/invalid-session result (for example -51 not paid or -54 invalid authority) or inquiry returns status `FAILED`, the attempt can become `failed` (terminal) through the normal result path. If verify/inquiry returns success (`100`/`101` or `VERIFIED`/`PAID`) despite `NOK`, the late contradictory result is treated as a verified capture **only** if authority, amount, and recorded state correlate (same rules as below); the contradiction is logged and a reconciliation issue is opened for review. If verification itself times out or is unreadable, the attempt returns to `unknown`, not `failed`.

**Callback step 3a — short transaction: record the provider-confirmed payment fact (must not depend on stock):**

- Lock `PaymentIntent` then `PaymentAttempt` in global order; confirm the claim token is still current.
- Apply only the mapped result for this attempt. On verified success: require authority matches the stored attempt and amount + currency match the expected values stored at initiation; store `provider_reference`, `ref_id`, fee if present; set attempt `verified` and intent `authorized`; write outbox `payment.captured` (payload: payment_id, order_ref, amount_rial, currency `IRR`, provider, ref_id, captured_at; idempotency key = `payment.captured:<attempt_uuid>`). **Commit.**
- This transaction records the payment fact even if inventory later fails. Nothing in step 3b can roll it back.
- On explicit failure/not-paid: set attempt `failed` (terminal) with safe reason code; outbox `payment.failed`; intent stays open only when no unresolved attempt remains. Commit.
- On amount mismatch (`-50`): set attempt `amount_mismatch`, do not mark paid, open `PaymentReconciliationIssue` (high priority), outbox `payment.amount_mismatch`. Commit.
- On timeout, 5xx, or unreadable: set attempt back to `unknown` (clear claim), queue reconciliation. Commit.
- On `101` (already verified): accept only when (a) the authority matches the stored attempt; (b) stored expected amount/currency matches the intent and the amount sent; and (c) local state is either `verification_pending` for this attempt or already `verified`. If already `verified`, it is a duplicate no-op. If any correlation fails, do not mark paid; open a `PaymentReconciliationIssue`.

**Step 3b — short transaction: application fulfilment (runs after 3a commit):**

- Lock `Order` then `StockReservation*` (by id) then `StockPool`/`StockUnit` (by `inventory_item_id`/pool or unit id), per the global lock order.
- Call `orders.mark_paid(order_id, payment_ref)` (order financial status becomes paid) and `inventory.commit_reservation(order_ref)`.
- If the reservation group is active and stock available: commit clearance (sale movement, order fulfilment status ready/processing), write outbox `order.paid` in the same transaction. Commit.
- If the reservation is expired/released or stock is unavailable: the order is marked paid but stock commitment fails in the controlled way — order fulfilment/stock state becomes `NEEDS_STOCK_RESOLUTION`; an `InventoryShortfall` and a reconciliation issue are recorded; outbox `order.needs_stock_resolution`; no stock is decremented below zero; the owner is alerted. The payment remains `verified`/`authorized`; the refund or reallocation decision is an explicit operator action (ODD-03 policy for DOA/refund applies).
- If step 3b crashes or fails unexpectedly after 3a committed: an idempotent outbox handler (`payment.captured` / a `payment.fulfilment_pending` sweep) retries step 3b for any intent in `authorized` whose order is not yet paid/shortfall-resolved. The daily reconciliation reports any `authorized` intent not linked to a settled order state. Payment is never lost and stock is never double-decremented because step 3b locks and checks state and the sale movement has a unique idempotency key.
- Duplicate callbacks and concurrent callbacks cannot both pass the claim and row locks; unique constraints (`(provider, provider_reference)`, event idempotency keys, journal source keys) are the final guard.

**Customer-facing payment result page:** rendered by the `web` process from committed database state after the callback (or when the user returns later). A background worker never serves the page and never sends HTML. If verification timed out, the page states that the result is still being confirmed and shows the order status, not a false success or failure.

### Complete payment state machine

#### PaymentAttempt states

States: `initiated`, `redirected`, `verification_pending`, `verified`, `failed`, `expired`, `unknown`, `amount_mismatch`, `reversed`.
Terminal: `failed`, `expired`, `amount_mismatch` (needs reconciliation/refund decision; no further provider calls for confirmation), `verified` (may later become `reversed` by a full provider reversal; partial refunds live in `Refund` rows), `reversed`.
Unresolved (block new attempts while present): `initiated`, `redirected`, `verification_pending`, `unknown`.

| # | Current state | Trigger | Guard | New state | Database effects | Outbox events | Reservation effect | Customer-visible outcome | Recovery path |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | (none) | Checkout/retry initiates payment | Intent not authorized; no unresolved attempt; provider enabled; order `CREATED` | `initiated` | Insert attempt with `idempotency_key`, `provider_order_id`, `attempt_no`; intent `initiation_pending` | none (or `payment.initiated` audit) | Group remains active; not extended | Redirecting to payment | Provider call runs outside transaction |
| 2 | `initiated` | Provider accepts | Attempt still `initiated`, same call | `redirected` | Store `provider_reference` (authority), redirect data; intent `awaiting_payment` | `payment.initiated` | None | Redirect to provider | Customer pays; callback or expiry |
| 3 | `initiated` | Provider explicitly rejects | Documented rejection | `failed` | Store safe error code, resolved_at; intent may return to open only if no unresolved attempt | `payment.failed` | Reservation stays until normal expiry/release (customer may retry once attempt terminal) | Payment failed message; retry available | New attempt allowed |
| 4 | `initiated` | Timeout / connection loss / 5xx / unreadable / crash before persist | No usable provider result | `unknown` | Keep `provider_order_id`, no authority; intent reflects unresolved; open reconciliation queue entry | `payment.unknown` | Group held; expiry deferred per ADR-010 section 5 up to max hold | "Payment status is being confirmed"; retry disabled | Operator resolves with provider evidence; escalation after 10 min |
| 5 | `redirected` | Callback `OK` with matching authority | Authority matches stored attempt | `verification_pending` | Set claim token + timestamp; intent `verification_pending` | none | Held | "Confirming payment" | Verify call outside transaction |
| 6 | `redirected` | Callback `NOK` with matching authority | Authority matches | `verification_pending` | Same claim path (NOK is not terminal) | none | Held | "Confirming payment" | Verify/inquiry decides failure vs late success |
| 7 | `redirected` | Provider inquiry returns `FAILED`/not paid (reconciliation) | Authority matches, inquiry authoritative | `failed` | resolved_at, reason code; intent stays open if no unresolved attempt | `payment.failed` | Released only by explicit cancel or normal expiry; release not proof of non-payment | Payment failed | New attempt allowed after terminal |
| 8 | `redirected` | Provider session expiry documented and inquiry confirms not paid | Authority matches | `expired` | resolved_at | `payment.expired` | Reservation follows ADR-010 expiry/grace | Payment session expired; retry available | New attempt allowed |
| 9 | `verification_pending` | Verify returns 100 (or correlated 101) | Authority, amount, currency, local state match | `verified` (step 3a) | Store ref_id/fee; intent `authorized`; outbox `payment.captured`; commit. Then step 3b fulfils or opens shortfall | `payment.captured`; later `order.paid` or `order.needs_stock_resolution` | Step 3b commits sale if active; else shortfall, no negative stock | Payment successful; order paid or "being resolved" | Step 3b retry via outbox/sweep |
| 10 | `verification_pending` | Verify returns explicit not-paid/-51 or inquiry `FAILED` (incl. after NOK) | Authority/amount correlate or inquiry authoritative | `failed` | resolved_at, reason; clear claim | `payment.failed` | Normal release/expiry rules; no false failure shown for unresolved cases | Payment failed or cancelled | New attempt allowed if intent not authorized and no unresolved attempt |
| 11 | `verification_pending` | Verify returns -50 amount mismatch | Authority matches | `amount_mismatch` | Open `PaymentReconciliationIssue`; clear claim; no paid state | `payment.amount_mismatch` | Held/released per ADR-010 operator decision; release is not proof | "Payment needs review" (support contact) | Operator refunds or resolves with provider |
| 12 | `verification_pending` | Timeout/5xx/unreadable | No usable result | `unknown` | Clear claim; queue reconciliation | `payment.unknown` | Held with grace/max hold | "Still confirming" | Inquiry/verify in reconciliation; escalation |
| 13 | `verification_pending` | Another callback while claim fresh | Claim not expired | stays `verification_pending` | No second claim; return processing | none | Held | "Confirming" | Existing verification completes |
| 14 | `verification_pending` | Claim stale (older than 2 min) and worker reclaims | Conditional update of claim token/timestamp | stays `verification_pending` | New token; old holder's late result fails token check and is discarded | none | Held | "Confirming" | New verify call |
| 15 | `unknown` | Recovery: inquiry returns `VERIFIED`/`PAID` or verify 100/101 | Authority exists; amount/currency correlate; local state not authorized to another attempt | `verified` (step 3a) | Same as row 9 | `payment.captured` | Step 3b commits or shortfall | Payment successful | None |
| 16 | `unknown` | Recovery: inquiry returns `FAILED` or verify -51 | Authority exists; authoritative not-paid | `failed` | resolved_at; intent open if no unresolved attempt and not authorized | `payment.failed` | Normal expiry/release | Payment failed | New attempt allowed |
| 17 | `unknown` (authority-less) | Operator resolves with provider evidence | Recorded evidence + actor + reason | `failed` or `verified` (if authority/ref found and verified) | Resolution fields, audit record | `payment.failed` or `payment.captured` | Release only via operator/expiry rules | Resolved status | New attempt allowed only if failed and no unresolved attempt |
| 18 | `verified` | Duplicate verify returns 101 or duplicate callback | Already verified | `verified` (no-op) | Return stored result; no new effect | none | None | Payment successful | None |
| 19 | `verified` | Full provider reversal/refund confirmed | Refund row exists; provider confirms reversal | `reversed` | Record reversal ref/time; link Refund; audit; intent remains `authorized` with refunded amount tracked on Refund | `payment.reversed`, `refund.completed` | Returned stock handled separately by inventory return rules | Refund completed | None |
| 20 | `failed`/`expired`/`amount_mismatch` | No further state change on this attempt | — | terminal | Immutable resolution fields | — | — | — | A new attempt under the same intent follows row 1 when allowed |

#### PaymentIntent states

States: `created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `authorized`, `failed`, `expired`, `cancelled`.

| # | Current state | Trigger | Guard | New state | Database effects | Outbox events | Customer-visible outcome | Recovery path |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | (none) | Order created | Order payment-pending | `created` | Insert intent with order_ref, amount_rial, currency | none | Payment pending | Initiate attempt |
| 2 | `created` | Attempt initiated | No unresolved attempt | `initiation_pending` | Insert attempt | — | Redirecting | Provider result |
| 3 | `initiation_pending` | Provider accepted | Attempt stored authority | `awaiting_payment` | Attempt `redirected` | `payment.initiated` | Redirected to provider | Callback/inquiry/expiry |
| 4 | `initiation_pending` | Provider rejected | Attempt `failed` | `created` (retry allowed) or `failed` (no retry) | Attempt `failed` | `payment.failed` | Payment failed; retry possible | New attempt row 1 |
| 5 | `initiation_pending` | Timeout/unreadable | Attempt `unknown` | `initiation_pending` (unresolved flag derived from attempt) | Attempt `unknown`; reconciliation issue if escalation | `payment.unknown` | Confirming; retry disabled | Operator/reconciliation resolution |
| 6 | `awaiting_payment` | Callback/claim or reconciliation claim | Attempt authority valid | `verification_pending` | Attempt claim; intent status | none | Confirming | Verify/apply |
| 7 | `verification_pending` | Verified capture (100/correlated 101) | Step 3a correlation passes | `authorized` | Attempt `verified`; outbox `payment.captured` | `payment.captured` | Payment successful | Step 3b fulfilment/shortfall |
| 8 | `awaiting_payment`/`verification_pending`/`initiation_pending` | All attempts terminal `failed` | No unresolved attempts; no verified attempt | `failed` | Intent resolved_at | none (payment.failed already emitted) | Payment failed; retry possible via new attempt under same intent (intent remains `failed` only when order cancelled/expired; a new attempt may reopen `created`) | Retry creates attempt under the same intent; implementation uses `created` reopen with audit |
| 9 | `awaiting_payment`/`initiation_pending` | All attempts terminal `expired` or TTL elapsed with no unresolved attempt | No unresolved attempts | `expired` | Intent resolved_at | `payment.expired` | Session expired; retry possible while order not cancelled | New intent may be created only if order still allows payment; normally a new attempt under a new intent with new submission key |
| 10 | any non-authorized state | Customer/admin cancels order before payment | Order `CREATED` | `cancelled` | Release active reservations, cancel active attempts (no provider money movement), resolved_at | `payment.cancelled` | Order cancelled | None |
| 11 | `authorized` | Refund completes (full) | Refund row confirmed | `authorized` (capture fact retained; refund state is on `Refund`) | Attempt may become `reversed`; order refunded | `refund.completed` | Refund completed | None; capture fact is never deleted |
| 12 | any unresolved state | Max hold/grace passes | Still unresolved | state unchanged (unresolved) | Reservation released per ADR-010; reconciliation issue high priority | `inventory.reservation_expired` | Pending status; no false failure | Operator resolves; late capture leads to `NEEDS_STOCK_RESOLUTION` |

Notes:

- An `authorized` intent is never returned to `failed` or retried. A second charge for the same order requires an explicit new payment intent created only after an operator/refund decision, and the orders module allows a new intent only when the order is not already paid for the same amount.
- `amount_mismatch` never becomes `verified` automatically for the same attempt; an operator resolves it with evidence and may open a new intent or refund.

### Lock ordering (authoritative)

All multi-row lock-acquiring operations acquire locks in this global order (ascending, skip locks not needed):

1. `PaymentIntent` (ordered by id)
2. `PaymentAttempt` (ordered by id)
3. `Order` (ordered by id)
4. `OrderLine` (ordered by id; normally immutable, locked only if needed)
5. `Coupon` (ordered by id; checkout redemption)
6. `StockReservationGroup` (ordered by id)
7. `StockReservation` (ordered by id)
8. `StockPool` / `StockUnit` (ordered by `inventory_item_id`, then pool/unit id)

Accounting posting uses no row locks on existing rows: journal tables are INSERT/SELECT only, and the unique source-key index is the concurrency guard (a conflict rolls back the duplicate posting, which is a no-op for the idempotent handler).

Operation compliance:

| Operation | Locks acquired (in order) | External call inside locks? |
| --- | --- | --- |
| Checkout submit | Order (insert), Coupon, StockReservationGroup (insert), StockReservation, StockPool/StockUnit; intent/attempt inserted after order in same transaction (inserts acquire no conflicting locks on existing rows) | No |
| Payment initiation step 1 | PaymentIntent, PaymentAttempt, Order (read/validate), reads reservation state through inventory query (no lock) | No; provider call after commit |
| Callback claim | PaymentIntent, PaymentAttempt | No |
| Callback apply (step 3a) | PaymentIntent, PaymentAttempt | No |
| Fulfilment (step 3b) | Order, StockReservationGroup, StockReservation, StockPool/StockUnit | No |
| Reservation expiry | PaymentIntent (if linked), Order (if needed for state read), StockReservationGroup, StockReservation, StockPool/StockUnit | No |
| Cancellation | PaymentIntent, PaymentAttempt, Order, StockReservationGroup, StockReservation, StockPool/StockUnit | No |
| Reconciliation apply | PaymentIntent, PaymentAttempt; if capture confirms, then step 3b order/stock locks in a separate transaction | No |
| Operator replay/adjustment | single aggregate row lock | No |

External HTTP requests are always outside every lock-holding transaction: the provider call in initiation runs after step 1 commits; the verify call in callback runs between claim and apply; reconciliation calls run between its claim and apply transactions.

### Zarinpal provider contract (documented behavior, checked 2026-12-15)

| Feature | Documented behavior | Source | Verified | Implementation implication | Remaining uncertainty |
| --- | --- | --- | --- | --- | --- |
| Request endpoint and fields | `POST https://payment.zarinpal.com/pg/v4/payment/request.json`; `merchant_id`, `amount` (integer), optional `currency` (`IRR` default or `IRT`), `description`, `callback_url`, optional metadata (`mobile`, `email`, `order_id`); success returns `code: 100` and `authority`; redirect to `https://payment.zarinpal.com/pg/StartPay/{authority}` | connectToGateway; currency page; SDK request page | 2026-12-15 | Store `authority` as `provider_reference`; send our UUID in `metadata.order_id`; send `currency: "IRR"` and integer Rial | Sandbox host current endpoints (ODD-28) |
| Minimum amount | Minimum payment 10,000 Rial | SDK request page | 2026-12-15 | Validate order/payment amount against provider minimum before initiation; error shown to customer | None for IRR |
| Currency / denomination | Request accepts `currency` IRR (Rial) or IRT (Toman); SDK request page states amount is in Rial with default IRR; verify page documents `amount` required and "must match the original transaction amount", obtained from the database, with no `currency` field | currency page; SDK request/verify pages | 2026-12-15 | Rial-only initial boundary: `currency: "IRR"`, amount in Rial for request and verify; store exact `provider_amount`/`provider_currency`; enabling IRT requires sandbox proof (ODD-28) | Whether an IRT request amount is verified in Toman or in Rial (ODD-28) |
| Verify endpoint | `POST https://payment.zarinpal.com/pg/v4/payment/verify.json` with `merchant_id`, `amount`, `authority`; response includes `code`, `ref_id`, `card_pan`, `card_hash`, `fee`, `fee_type` | connectToGateway; SDK verify page | 2026-12-15 | Server-side verify with stored expected amount; correlate `ref_id`; store fee if present | Card fields are masked; store only minimal fields |
| Code 100 | Successful verification; returned once for a successful transaction | connectToGateway; SDK verify page | 2026-12-15 | Accept only with authority + amount/currency + state correlation | None |
| Code 101 | Transaction successful and already verified previously; repeated verify returns 101 | connectToGateway; SDK verify page | 2026-12-15 | Accept only when authority matches stored attempt, expected amount/currency match, and local state is `verification_pending` or already `verified`; otherwise reconciliation issue, never mark paid | None documented |
| Negative errors | -50 amount mismatch; -51 not paid/inactive session; -53 merchant mismatch; -54 invalid authority; full list in error list | errorList; connectToGateway | 2026-12-15 | Map -50 to `amount_mismatch`; -51/-54 with authoritative context to `failed`; -53 and unknown negatives to reconciliation/operator (never paid); store safe code only | Max length and safe subset of message text |
| Callback parameters | Redirect to `callback_url` with `Authority` and `Status` (`OK` or `NOK`) | connectToGateway | 2026-12-15 | Callback is a trigger only; correlate authority; `NOK` leads to verify/inquiry, never direct paid or failed state from query alone | Exact guarantees of callback authenticity (assume untrusted) |
| Auto-verify / `metadata.auto_verify` | Merchant panel can enable automatic bank validation, or require merchant verify; `metadata.auto_verify` can override per payment; without verification in time the amount may return to the payer | session-validation page | 2026-12-15 | Record panel expectation on `PaymentProvider.auto_verify_expected`; always verify (unless no authority) including after NOK; treat 101 by correlation rule; reconciliation flags mismatch with expectation | Actual panel state confirmation in sandbox (ODD-28); exact timeout before auto-reversal |
| Inquiry | `POST` with `merchant_id`, `authority`; returns status `VERIFIED`, `PAID` (paid not yet verified), `IN_BANK`, `FAILED`, `REVERSED` and code | Inquiry page | 2026-12-15 | Use in reconciliation for `unknown`/stale attempts; map `PAID` to "needs verify", `VERIFIED` to capture confirmation via correlated verify, `FAILED` to terminal failed; never assume `IN_BANK` as success | Exact endpoint URL and code meanings beyond status values |
| Refund | Refund service with method `PAYA` (normal cycle) or `CARD` (instant); refund inquiry by transaction/session id and terminal id returns `refund_status` `SUCCESS`/`PENDING`/`FAILED` | refund docs page | 2026-12-15 | Implement only behind `capabilities().supports_refund` after confirming merchant contract; refund request uses idempotency key; refund result recorded on `Refund`; no automatic refund policy invented (ODD-03/ODD-04) | Merchant account eligibility and exact API schema; settlement timing |
| Duplicate callbacks / verify | Not a documented special case; repeated verify returns 101 (docs) | connectToGateway | 2026-12-15 | Idempotent claim/apply and unique constraints; duplicate callback no-op | Provider retry timing |

**Sandbox contract scenarios (no real credentials, no real money; not executed in this mission):**

- Automated tests use a deterministic local mock adapter implementing the same interface; they never call Zarinpal.
- Sandbox/staging manual scenarios (ODD-15) where available: (1) successful payment, verify returns 100, ref_id stored; (2) repeat verify returns 101 and produces no new effects; (3) duplicate/concurrent callback on a verified attempt is a no-op; (4) cancelled/failed payment returns NOK and verify/inquiry confirms not paid; (5) amount mismatch returns -50 and opens a reconciliation issue, order not paid; (6) invalid authority is rejected; (7) auto-verify enabled and disabled, including `metadata.auto_verify`, with 100/101 observed and recorded; (8) simulated timeout in the mock adapter yields `unknown`, then inquiry/reconciliation recovers without duplicate effects; (9) 101 with mismatched amount/authority in mock tests is rejected and flagged; (10) uncertain initiation timeout leaves attempt `unknown` and blocks a new attempt until operator resolution; (11) capture confirmed in step 3a while reservation expired leads to `NEEDS_STOCK_RESOLUTION` with payment preserved; (12) inquiry status mapping for all documented values. Refund is tested only if the provider documents refund capability (capabilities flag).

### Provider enable/disable

- Admin-only, requires payment permission, and is audited.
- Disabling only stops new initiations. Existing intents, attempts, callbacks, reconciliation, and historical records remain valid (INV-14).

## Alternatives considered

1. **Direct gateway code inside the order view, including the provider call inside the checkout transaction.** Rejected: a slow provider holds stock/order locks, causes checkout timeouts and lock queues, and makes a provider outage look like a payment failure.
2. **Allow a new attempt after any timeout.** Rejected in Mission A0.2: a timeout is not proof of failure and the provider may have created a payable session; a second session can be paid too (double charge). Unresolved attempts now block retries.
3. **Trust `Status=NOK` as failure without verification.** Rejected: query parameters are untrusted and a late contradictory success is possible; `NOK` now triggers verify/inquiry.
4. **One transaction for capture and inventory commit.** Rejected: a stock problem would roll back the record of a real payment. Capture is recorded first (step 3a); fulfilment is separate (step 3b) and may end in `NEEDS_STOCK_RESOLUTION`.
5. **One gateway only initially with no abstraction.** Rejected: the brief requires two candidates and enable/disable.
6. **Webhook-only confirmation without server verify.** Rejected: callback parameters are untrusted; Zarinpal documents verify as the authoritative check.
7. **Accepting code 101 blindly as success.** Rejected: 101 must be correlated with the stored authority, expected amount/currency, and local state.
8. **Storing gateway credentials in `.env` only.** Rejected for owner-configurable providers; see ADR-014 for encrypted secret storage.

## Advantages

- Slow provider responses never hold database locks or block other checkouts.
- Duplicate callbacks and retries are harmless.
- A timeout cannot cause a second charge; the user is guided to resolution.
- A confirmed payment is never lost because stock expired or a transaction failed.
- Provider-specific quirks live in adapters with documented sources and contract tests.
- A disabled provider leaves history intact.

## Disadvantages

- Three short transactions plus claim tokens and a fulfilment retry path add code.
- Blocking retries during resolution can slow a customer's recovery; this is the safe trade-off.
- Reconciliation depends on provider APIs; where absent, manual review is required.
- The `IRT` request/verify unit needs sandbox confirmation (ODD-28).

## Consequences

- An order is `paid` only after verified capture; step 3b decides fulfilment vs shortfall.
- Accounting and revenue recognition react to events after capture, and revenue recognition itself is a separate policy decision (ADR-012, ODD-23).
- The customer result page is always served by the web process from committed state.
- Worker/scheduler do not need private ledger credentials (ADR-013); they do need business DB credentials and may call payment provider inquiry/verify endpoints.

## Security implications

- Callbacks are only triggers; verification is server-to-server.
- Callback endpoint is rate-limited and does not leak order details to unauthenticated callers.
- Never log full provider payloads containing card or personal data beyond required fields; store only necessary fields (masked PAN is already masked by the provider).
- Secrets and provider error bodies are redacted.
- Callback endpoint is CSRF-exempt but has no session authority and only writes payment state through services for the referenced intent.

## Performance implications

- Explicit connect/read timeouts and total deadline bound web request duration; provider calls do not hold database transactions or row locks. Next-page latency is independent of provider latency.
- Timeouts, retry limits, and circuit-breaker thresholds are configured per provider.

## Operational implications

- Pending/unknown payment reconciliation job every minute; alerts for mismatch, stuck verification claims, attempts unknown over 10 minutes, old unresolved intents, and provider circuit open.
- Provider disable is a one-minute admin action and a documented incident step.
- Worker tasks never serve HTML result pages; they send notifications, call inquiry/verify, and reconcile.

## Migration implications

- Adding BalePay after ODD-18 confirmation is a new adapter plus capability config, no schema change.
- Storing `provider_amount`/`provider_currency`, `provider_order_id`, verification claim columns, `PaymentReconciliationIssue`, and outbox idempotency keys is part of the initial payments migration.

## Conditions that justify revisiting

- A provider adds or removes documented capabilities.
- A provider offers a documented idempotent create-payment key; the retry-block rule may then allow safe automatic retry.
- Multiple currencies or installments become in scope (ODD-17, ODD-26, ODD-01).
- ODD-28 sandbox verification produces a documented IRT verify rule; the adapter may then allow IRT requests.
````

### 2.5 ADR-012 — financial ledger (complete final text)

````markdown
# ADR-012 — Business financial ledger, immutability, and accounting semantics

- **Status:** Proposed (revised in Mission A0.2: implementable functional-currency enforcement, canonical monetary unit, reversal trigger, canonical event vocabulary, day-one cost capture)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15 (PostgreSQL behavior described from documentation; no database or application was run)

## Context

Business accounting must be deterministic, auditable, and traceable. It covers revenue, expenses, COGS, inventory valuation, mortality and wastage, breeding costs, gateway fees, settlements, AP/AR, cash flow, reports, batch profitability, and capital tied up in inventory. No tax or regulatory rules are invented (ODD-04, ODD-11).

Mission A0.1 fixed the mutable `reversed` status, separated capture from revenue recognition, and introduced deferred balance enforcement. Mission A0.2 closes these remaining defects:

1. "A CHECK against the configured functional currency is applied at posting" is not implementable: a PostgreSQL row CHECK cannot read another table. The mechanism is corrected to a trigger plus a posting-service check.
2. Monetary units ("minor units", Rial/Toman) were inconsistent across documents. One canonical representation is defined here and in SYSTEM_ARCHITECTURE section 8.1.
3. The accounting event list used `order.delivered`, which is not a canonical event. Canonical event names and payload identity are defined.
4. Reversal rules, concurrent posting, runtime privileges, and committed-entry status needed exact detail.
5. Data that must be captured from day one for ODD-24/ODD-25 was not listed.

## Decision

Use a **double-entry general ledger** inside the `accounting` module, with append-only journals.

### Journal model and immutability

- `Account` (code, name, type: asset, liability, equity, revenue, expense; parent hierarchy; currency; active flag). Initial chart of accounts is seeded as configurable data: payment gateway clearing, cash/bank, customer advances / unearned revenue (liability), accounts receivable, inventory (live animals, aquariums, equipment), accounts payable, owner's equity, sales revenue, sales returns/refunds (contra-revenue), cost of goods sold, gateway fees, mortality/wastage expense, breeding costs, operating expenses. Tax accounts may exist with zero activity until ODD-04 decides.
- `LedgerConfig` (single row, `id = 1`): `functional_currency` (ISO 4217 code, initially `IRR`), `updated_at`, `updated_by`. The row is immutable once any `JournalEntry` exists (trigger rejects change while entries exist; service exposes no edit path after first posting).
- `JournalEntry`: `id`, `entry_no` (sequence, unique), `accounting_date`, `posted_at`, `memo`, `source_type`, `source_id` (UUID string), `external_key`, `entry_type` in `{original, reversal}`, `reverses_entry_id` (nullable FK `JournalEntry`), `currency_code` (ISO 4217, initially `IRR`), `created_by`. There is **no mutable `status` field and no `reversed` status**.
  - `UNIQUE (source_type, source_id, external_key)` for idempotent posting.
  - `CHECK ((entry_type = 'original' AND reverses_entry_id IS NULL) OR (entry_type = 'reversal' AND reverses_entry_id IS NOT NULL))`.
  - Partial unique index on `reverses_entry_id WHERE reverses_entry_id IS NOT NULL`: at most one reversal per original entry.
  - **Committed means posted:** a row in `JournalEntry` exists only as a complete posted entry. There is no draft state in ledger tables. If drafts are ever needed, they live in a separate non-ledger table (`JournalDraft`, not part of the ledger, never visible in reports) and are converted into a complete entry by the posting service. No incomplete entry can be visible as posted.
- `JournalLine`: `id`, `entry_id` FK, `line_no`, `account_id` FK, `debit_amount` (bigint), `credit_amount` (bigint), `currency_code`, `batch_ref` (opaque UUID, nullable), `product_ref` (opaque UUID, nullable), `memo`.
  - Amounts are **non-negative integer Rial (IRR)** under the initial functional currency (section "Currency and denomination"; no "minor unit" wording for IRR).
  - `CHECK (debit_amount >= 0 AND credit_amount >= 0 AND ((debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)))`.
  - `UNIQUE (entry_id, line_no)`.
  - `CHECK (currency_code = 'IRR')` is **not** used as the functional-currency mechanism (that would hardcode the currency). Currency consistency is enforced by the trigger below, which reads `LedgerConfig`.
- **Immutability rules (database-enforced):**
  - The runtime database role has `INSERT` and `SELECT` on `JournalEntry` and `JournalLine`, `USAGE` on their sequences, and **no `UPDATE` or `DELETE`**. `UPDATE`/`DELETE` triggers on both tables raise an exception as defense in depth (installed by migration). Schema changes use the migration role.
  - A posted journal entry and its lines are never updated or deleted.
  - A correction is a **new reversal entry** that references the original entry with swapped debit/credit lines and the same accounts and total; the original row is left unchanged.
  - A corrected re-post is another new `original` entry with a new source key or memo; the original and its reversal remain in history.

### Double-entry integrity (exact mechanism)

PostgreSQL row-level `CHECK` constraints cannot compare the sum of multiple rows or read another table. The design uses:

1. **Controlled posting service.** Only `accounting.services.post_entry(...)` and `post_reversal(...)` insert entries and lines. It builds the full balanced entry and all lines in memory, validates accounts, amounts, and `LedgerConfig.functional_currency`, and inserts entry + all lines in **one transaction**. No other module has write access. Entry and lines are never inserted in separate transactions.
2. **Deferred constraint trigger on `JournalLine`:** `CREATE CONSTRAINT TRIGGER accounting_journalline_balanced AFTER INSERT OR UPDATE OR DELETE ON accounting_journalline DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION accounting_assert_entry_balanced()`. At COMMIT, for the affected `entry_id` (and for the entry referenced by `OLD` on delete/update; updates/deletes are blocked anyway) it asserts:
   - the entry has at least two lines;
   - `SUM(debit_amount) = SUM(credit_amount)`;
   - `SUM(debit_amount) > 0`;
   - every line has exactly one positive side (also a row-local CHECK);
   - every line has `currency_code = entry.currency_code`;
   - `entry.currency_code` equals `LedgerConfig.functional_currency`.
3. **Deferred constraint trigger on `JournalEntry`:** `CREATE CONSTRAINT TRIGGER accounting_journalentry_has_lines AFTER INSERT OR UPDATE ON accounting_journalentry DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION accounting_assert_entry_has_lines()`. At COMMIT it asserts the entry has lines. (An entry inserted without lines fails the commit.)
4. **Immediate BEFORE INSERT trigger for functional currency:** `accounting_assert_functional_currency` on `JournalEntry` and `JournalLine` reads `SELECT functional_currency FROM accounting_ledgerconfig WHERE id = 1` in the same transaction and raises `check_violation` when `NEW.currency_code` differs. This is implementable; there is no cross-table CHECK. The posting service also validates the configured currency in memory so the user gets a clear domain error before insert.
5. **Reversal triggers:** `BEFORE INSERT` on `JournalEntry` for `entry_type = 'reversal'` asserts the target exists, is `entry_type = 'original'`, and is not itself reversed (the partial unique index also guarantees one reversal). A deferred trigger on the reversal entry asserts its line multiset equals the original's lines with debit and credit swapped (same accounts, amounts, currency, line count). Reversal of a reversal is rejected by the trigger and the CHECK/FK.
6. **Concurrency:** because inserts are INSERT-only for the runtime role and every entry is inserted with all its lines in one transaction, a concurrent writer cannot append lines to an existing committed entry. Two postings for the same source key race on the unique index; one fails and is treated as an idempotent duplicate (no-op) by the handler. A reversal racing another reversal of the same original races on the partial unique index; one fails.

**Runtime privileges and migration-role limitations:** the migration role owns the tables and triggers and must not be used by the application runtime. A superuser or table owner can disable triggers or bypass grants; this is an accepted administrative boundary, documented in the threat model. The trigger + restricted role combination is the intended control; a trigger-only design was rejected as the only guard, and role-only without triggers was rejected because a bug could commit an unbalanced entry by a role that has write access.

### Canonical monetary representation and functional currency

This resolves the contradiction between ODD-17 (store currency unit/display) and ODD-26 (functional/multi-currency) without closing either business decision:

- **ISO currency code:** the only accounting/ISO code in initial scope is `IRR` (Iranian Rial). `IRT` (Toman) is a **denomination/display unit**, not an ISO currency code: `1 Toman = 10 Rial`.
- **Stored integer amount:** every monetary column stores a non-negative integer count of **Rial** with an explicit `currency_code` column fixed to `IRR`. There is no decimal money, no float, and no hidden division.
- **Toman display:** a display formatter converts integer Rial to Toman by exact division by 10. If an amount is not divisible by 10, the display shows the exact Toman value with one decimal digit (for example 12,345 Rial shows as 1,234.5 Toman or as Rial, per configured display), never a silently rounded value. Entry validation for prices and cart-affecting amounts requires whole-Toman multiples (amount divisible by 10 Rial) so that customer-facing Toman prices are exact integers; accounting entries may hold any integer Rial that arises from exact postings (for example fees).
- **Boundary chain (one direction of conversion, no silent factors):**

  | Layer | Stored representation | Currency/unit field | Conversion rule |
  | --- | --- | --- | --- |
  | Product price / sale price | integer Rial | `currency_code = IRR` | Must be multiple of 10 Rial (whole Toman) |
  | Cart line / cart totals | integer Rial | `currency_code = IRR` | Computed from product price; rounding once at line/total definition points |
  | Order line snapshot / order total | integer Rial | `currency_code = IRR` | Copied from cart; immutable |
  | Payment intent / attempt amounts | integer Rial | `currency_code = IRR` | Copied from order total; `provider_amount` stored separately in provider units |
  | Provider request (Zarinpal, initial boundary) | integer Rial | `currency = IRR` | No conversion; same integer |
  | Provider verify | integer Rial | no currency field in API | Same integer as stored expected/provider amount |
  | Refund | integer Rial | `currency_code = IRR` | Same unit; refund amount ≤ captured amount |
  | Journal entry/line | integer Rial | `currency_code = IRR` (functional) | Same unit; multi-currency columns added only after ODD-26 |
  | Reports/exports | integer Rial | `currency_code = IRR` | Display formatter may show Toman with explicit label; export states unit |

- **ODD-17** remains open for the owner to confirm storage/display preference. The safe initial boundary above is the **only enabled configuration** until ODD-17 is confirmed: store Rial, display per configured setting (Rial or Toman with exact conversion). **ODD-26** remains open; the ledger accepts only one functional currency (`IRR` initially) and rejects foreign-currency postings. If ODD-26 selects multi-currency, the design adds `transaction_currency`, `transaction_amount`, `functional_amount`, `exchange_rate`, `rate_date`, and gain/loss accounts before any foreign-currency posting is accepted.
- **ODD-17 vs ODD-26 conflict resolved at the interface:** ODD-17 is about the store's storage/display unit; ODD-26 is about whether the accounting ledger needs foreign currencies. Both share the canonical integer-Rial representation above; neither is silently decided.
- No silently converted amounts: conversion uses an explicit stored rate and date, and single-currency entries must have transaction amount = functional amount. Provider conversion (if IRT is ever enabled) is explicit at the adapter boundary and stored in `provider_amount`/`provider_currency`.

### Canonical accounting events

The architecture uses the event catalogue in SYSTEM_ARCHITECTURE. **`order.delivered` is not a canonical event and is removed.** The canonical delivery/recognition facts are:

- `shipment.delivered` — emitted by `shipping` when a shipment (which may be one of several partial shipments) is delivered. Payload identity: `event_id` (UUID), `shipment_id` (UUID), `order_ref` (UUID), `delivered_at`, and `lines`: list of `{order_line_ref, product_ref, quantity}`. Idempotency source key for accounting: `shipment.delivered:<shipment_id>`.
- `order.completed` — emitted by `orders` when all non-cancelled lines of the order are delivered (or otherwise completed per ODD-23 policy). Payload identity: `order_ref`, `completed_at`, `lines` summary. Idempotency source key: `order.completed:<order_ref>`.
- `payment.captured` — payload identity `payment.captured:<attempt_uuid>` (intent, order_ref, amount_rial, currency, provider, ref_id).
- `refund.completed` — `refund.completed:<refund_uuid>` (attempt/intent, order_ref, amount_rial).
- `payment.fee_recorded` — `payment.fee_recorded:<attempt_uuid>:<fee_ref>`; `settlement.recorded` — `settlement.recorded:<settlement_uuid>`; `inventory.mortality_recorded` — `inventory.mortality_recorded:<movement_uuid>`; `breeding.cost_recorded` — `breeding.cost_recorded:<cost_uuid>`.

Why `shipment.delivered` (not `order.completed` alone): ODD-23 may recognize revenue on delivery, and deliveries can be partial. A per-shipment event with delivered line quantities supports per-shipment/line recognition, while `order.completed` supports an order-completion policy. The posting handler selects the event according to the ODD-23 policy; both are canonical and both carry idempotency keys. `order_line.delivered` is not a separate event; line detail is inside `shipment.delivered`.

### Accounting event map (capture is not revenue recognition)

Exact recognition policy is **not invented**; ODD-23 records the decision for the owner and accounting reviewer.

| Accounting event | Trigger (business fact) | Ledger effect (initial default, before ODD-23 policy) | Source event / key |
| --- | --- | --- | --- |
| Payment authorization | Provider authorizes, not captured | No journal entry; attempt/intent state only | — |
| Payment capture or confirmed receipt | Verified provider capture | Dr payment gateway clearing (asset), Cr customer advances / unearned revenue (liability) | `payment.captured:<attempt_uuid>` |
| Customer advance / liability | Same as capture, or manual advance | Recognized as a liability, not revenue | capture key or `manual.advance:<uuid>` |
| Revenue recognition | Policy trigger decided in ODD-23 (`shipment.delivered`, `order.completed`, or `payment.captured`) | Dr customer advances / unearned revenue or accounts receivable, Cr sales revenue | `shipment.delivered:<shipment_uuid>` or `order.completed:<order_uuid>` per policy |
| Cost of goods sold | When revenue is recognized or goods are delivered, per ODD-23 and valuation method ODD-24 | Dr COGS, Cr inventory at recorded cost | Same delivery/completion key with a distinct `external_key` suffix `cogs` |
| Refund | Verified refund completion | Dr sales returns/refunds (contra-revenue) or customer advances as applicable, Cr cash/clearing; reverse related COGS/inventory when goods return | `refund.completed:<refund_uuid>` |
| Gateway fee | Fee known from verify response or settlement record | Dr gateway fee expense, Cr gateway clearing or cash | `payment.fee_recorded:<attempt_uuid>:<fee_ref>` |
| Settlement | Provider transfers funds to the business bank | Dr cash/bank, Cr payment gateway clearing | `settlement.recorded:<settlement_uuid>` |
| Mortality / wastage | Recorded mortality/loss movement with cost (if ODD-24/25 policy says expense) | Dr mortality/wastage expense, Cr inventory (or no value movement until cost policy exists) | `inventory.mortality_recorded:<movement_uuid>` |
| Breeding cost | Recorded breeding cost with approved allocation (ODD-25) | Dr breeding cost / inventory per policy; not computed before ODD-25 | `breeding.cost_recorded:<cost_uuid>` |
| Reversal or correction | Accounting correction | New reversal entry referencing the original; optional new original entry | `reversal:<original_entry_uuid>:<uuid>` |

- If the owner chooses revenue recognition at capture in ODD-23, the posting rule for `payment.captured` changes to recognize revenue and COGS directly; the schema and immutable journal do not change.
- **Posting is eventually consistent** with business events, bounded by outbox lag, monitored, and checked by a daily integrity job. Reports do not include unposted events.

### Day-one data capture for ODD-24 (valuation) and ODD-25 (breeding cost allocation)

ODD-24 and ODD-25 remain **open** until owner and accounting reviewer approve them. No valuation method (FIFO, weighted average, specific identification) and no cost allocation is computed or invented. The schema captures the facts from day one so the decisions do not require a destructive redesign:

| Data | Required fields (captured from day one) | Owner | Notes |
| --- | --- | --- | --- |
| Purchase/intake cost | `StockMovement.unit_cost_rial`, `cost_total_rial`, `cost_source` (`purchase`, `breeding_intake`, `donation`, `return`, `unknown`), `supplier_ref` (opaque, private), `invoice_ref`, `intake_at`, `actor_id`; `StockReconciliation`/intake document | `inventory` | `cost_source = unknown` is allowed and blocks valuation reports; never defaulted to zero |
| Breeding cost | `BreedingCost`: `id` (UUID), `breeding_cycle_id`, `breeding_batch_id` (nullable for shared cycle cost), `cost_date`, `category` (food, water, electricity, equipment, labor, quarantine, substrate, medication, other), `amount_rial`, `direct_or_shared` (`direct`, `shared`), `allocation_basis` (nullable: `per_animal`, `per_tank_day`, `per_batch`, `none`), `batch_allocations` placeholder (only after ODD-25), `evidence_attachment` (media UUID), `supplier_ref`, `actor_id`, `created_at` | `breeding` | No allocation is computed before ODD-25; direct costs are tagged `direct`, shared costs carry `allocation_basis = NULL` |
| Batch association | `batch_ref` (UUID) on `StockPool`, `StockMovement`, `BreedingCost`, `BreedingBatch`; opaque across modules | `breeding` / `inventory` | Links movement/cost evidence to batch without cross-module FK |
| Mortality quantity and cost evidence | `StockMovement` kind `mortality`/`loss` with `quantity`, `unit_cost_rial` (latest known cost reference copied at the time of the movement, nullable), `cost_total_rial` (nullable), `cost_source`; `MortalityRecord` in breeding linked by opaque batch ref | `inventory` / `breeding` | Quantity is recorded even when cost is unknown; no cost is guessed |
| Direct vs shared cost | `BreedingCost.direct_or_shared` and `allocation_basis` | `breeding` | Distinguishes cost that belongs to one batch from cost that needs a policy |
| Cost allocation basis | `BreedingCost.allocation_basis`; `BreedingBatch.population_estimate` and `PopulationEstimate` timeline for population-based bases; `WaterParameterLog`/tank-days metadata if needed | `breeding` | Basis is recorded as data, not applied |
| Historical price/cost snapshots | `OrderLine` price snapshot; `StockMovement.unit_cost_rial` on intake and sale movements; no recomputation from current catalog cost | `orders` / `inventory` | Historical reports use recorded values |
| Reconciliation | `StockReconciliation` and `StockMovement` cost fields; daily valuation/cost reconciliation report is blocked until ODD-24 selects a method | `inventory` / `accounting` | No invented method |
| Cost provenance | `cost_source`, `supplier_ref`, `invoice_ref`, `evidence_attachment`, `actor_id`, `created_at`, and movement id reference on every cost value | all | Every cost fact can be traced to its origin |

No profitability, valuation, or allocation report is enabled before ODD-24/ODD-25 are decided. A missing cost produces a review flag, never a guessed number.

### Accounting event reliability (deterministic and auditable)

| Situation | Handling |
| --- | --- |
| Payment capture event delivered twice | Consumer idempotency `(event_id, handler_name)` in `ProcessedEvent`; posting `UNIQUE (source_type, source_id, external_key)` also rejects a second journal entry; second delivery is a no-op |
| Capture recorded but outbox dispatch delayed | Payment fact is committed in `payments` (step 3a); posting lag is monitored; daily integrity job lists captured-but-unposted payments; no report pretends it was posted; reprocessing is idempotent |
| Revenue recognition event delivered twice | Same dedupe and unique source key (`shipment.delivered:<shipment_id>` or `order.completed:<order_ref>` with `cogs` suffix for COGS); one journal per source key |
| Refund and reversal | `refund.completed:<refund_uuid>` posts contra-revenue/advance vs cash/clearing; accounting correction uses `reverse_entry` (new linked reversal); original entries never change; full and partial refunds create separate `Refund` rows and keys |
| Partial refund | One refund row and one posting per partial refund with its own key; cumulative refunds cannot exceed captured amount (payments service check plus reconciliation) |
| Missing inventory cost | COGS posting is not created with a guessed cost; `AccountingReconciliationIssue` (kind `missing_cost`) and alert; report flags affected lines; posting completes only after cost evidence exists or owner policy decides |
| Missing accounting mapping (account or event rule missing) | Posting service fails before insert; outbox handler retries, then dead-letters with alert; no partial or one-sided journal entry can commit; operator fixes mapping and replays |
| Failed journal posting | Entry + lines are one transaction; failure rolls back everything; outbox retries with backoff; after max attempts dead-letter + alert; replay is idempotent |
| Reconciliation mismatch | Daily job compares posted debits/credits, verified payment totals with cash/advance postings net of reversals, stock movement value totals with inventory balances, and revenue recognition state with ODD-23 rule; mismatch opens `AccountingReconciliationIssue` and alerts; no automatic journal mutation |

Determinism: all numbers come from SQL and Python calculations on stored data. AI may narrate a report but never computes source values.

### Posting, reversing, and correcting (service contract)

- **Posting:** `accounting.services.post_entry(source_type, source_id, external_key, accounting_date, memo, lines, actor)` validates ≥2 lines, at least one debit and credit, balanced totals, active accounts, `LedgerConfig.functional_currency`, and idempotent source key; inserts entry + lines in one transaction; emits `accounting.entry_posted` after commit via outbox.
- **Reversing:** `accounting.services.reverse_entry(entry_id, reason, actor, date)` creates a new `JournalEntry` with `entry_type = reversal`, `reverses_entry_id = entry_id`, and lines with debit/credit swapped; the database trigger enforces the swap, the unique partial index prevents double reversal, and the target must be an original. The original entry and lines are untouched.
- **Correcting:** reverse the wrong entry (if not already reversed), then post a new `original` entry with the correct lines and a distinct source key or memo. No line of a posted entry is edited.
- **Deleting:** no delete path exists at any layer.

### Determinism, projections, and checks

- All numbers come from SQL and Python calculations on stored data. AI may narrate a report but never computes source values.
- `reporting` builds read models from accounting and other modules; exports in Excel and PDF are generated by deterministic serializers from the same queries.
- Daily integrity jobs as listed in the reliability table.
- Unusual activity alerts use owner-configured deterministic thresholds.

## Alternatives considered

1. **Single-entry transaction lists.** Rejected: no balance guarantee and weak auditability for corrections.
2. **Mutable journal rows with a history table and a `reversed` status.** Rejected: rewriting the original weakens audit and makes "posted entry immutable" false.
3. **Service-only checking of balance.** Rejected as the only guard: a bug or a data load tool could commit an unbalanced entry. A deferred constraint trigger is implementable and catches it at commit.
4. **A row CHECK comparing `currency_code` to a configured currency.** Rejected: a PostgreSQL CHECK cannot read another table. A BEFORE INSERT trigger reading `LedgerConfig` plus the posting service check is implementable.
5. **Multi-currency columns from day one.** Rejected: ODD-26 is open; adding unused columns invites inconsistent use. Columns are added by migration when ODD-26 selects multi-currency.
6. **`order.delivered` as the accounting event.** Rejected: no such canonical event exists. `shipment.delivered` and `order.completed` cover partial and complete deliveries and support ODD-23.
7. **Full accounting package (ERP or external service).** Rejected for initial scope; adds external dependency and sensitive data sharing.
8. **AI-computed financial numbers.** Rejected: calculations are deterministic SQL/Python. AI may only narrate.

## Advantages

- Correctness is checkable with the double-entry invariant; an unbalanced or orphan entry cannot commit.
- Posted history is truly immutable; reversal and correction are explicit and auditable.
- Capture, receipt, revenue recognition, COGS, fees, and settlements are distinct postings.
- Functional-currency enforcement is implementable in PostgreSQL (trigger, not a cross-table CHECK).
- One canonical monetary representation (integer Rial + explicit currency code) is shared by store, payment, and ledger.
- Canonical event names and idempotency keys are unambiguous.
- Cost facts needed for ODD-24/ODD-25 are captured from day one without inventing a method.

## Disadvantages

- More design work than simple totals; needs a careful chart of accounts and posting rules.
- Eventual posting requires reconciliation monitoring and lag alerts.
- Multi-currency and valuation methods are deferred by explicit decisions (ODD-24, ODD-25, ODD-26).
- Rial storage with Toman display requires a single disciplined formatter; no module may divide by 10 on its own.

## Consequences

- `accounting` owns all journal tables; no other module writes them.
- The owner and accounting reviewer must resolve ODD-23 (recognition trigger), ODD-24 (valuation), ODD-25 (breeding cost allocation), ODD-26 (functional currency/multi-currency), and ODD-04 (tax) before the related Priority B finance features.
- Priority A payment capture can be recorded without revenue recognition; Phase A7 accounting implementation is gated by ODD-23/24/25/26.
- Owner decides tax treatment (ODD-04); tax accounts exist with zero activity until then.

## Security implications

- Accounting permission is separate from inventory/order roles.
- Runtime database role has INSERT/SELECT only on journal tables; UPDATE/DELETE denied and triggers reject them.
- Deferred triggers reject unbalanced/orphan commits; migration role is used only by the deployment procedure.
- Private ledger is never part of this database or module (ADR-013).

## Performance implications

- Indexes on `(account_id, accounting_date)`, `(source_type, source_id)`, and `(entry_id)` for lines. Monthly report snapshots avoid scanning the full ledger on every request.
- Deferred trigger checks are per entry at commit; entry sizes are small.

## Operational implications

- Daily reconciliation job and weekly backup restore test include accounting integrity checks.
- Monitoring alerts on posting lag, unbalanced-commit failures, missing costs, pending recognition, and missing mapping dead-letters.

## Migration implications

- Chart of accounts and `LedgerConfig` are seeded by a management command, not by migration constants, so the owner can adjust them; `LedgerConfig.functional_currency` defaults to `IRR`.
- The journal tables, restricted grants, deferred constraint triggers, functional-currency trigger, reversal triggers, and `LedgerConfig` are created in the first accounting migration; the triggers and grants are part of schema, not an afterthought.

## Conditions that justify revisiting

- The owner adopts external accounting software and needs export-first mode.
- ODD-23/24/25/26 are decided and require additional accounts, cost layers, or FX columns.
- Tax reporting rules are defined (ODD-04) and require additional accounts or documents.
````

### 2.6 ADR-013 — owner private ledger isolation (complete final text)

````markdown
# ADR-013 — Owner private ledger isolation

- **Status:** Proposed (revised in Mission A0.2: least-privilege process credentials, explicit Stage 1 and Stage 2 privilege matrix)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15 (design verification only; no deployment or test was run)

## Context

The owner private ledger holds personal investments, withdrawals, transactions, accounts, assets, liabilities, and private reports. Only the owner may access it. It must never be exposed through public APIs, customer interfaces, staff permissions, AI retrieval, public documentation, or demo data. Personal finances must not mix with business accounting.

Mission A0 described a separate database and database role, and the Mission A0.1 text stated that the primary web and worker processes held credentials for both databases. Mission A0.1 stated that threat boundary honestly and defined two stages. Mission A0.2 applies least privilege to each process: **the private-ledger credential must not be granted to every process automatically.** Only the `web` process that serves the owner route holds it; `worker` and `scheduler` do not.

## Decision

Use this design at both stages:

1. **Separate database.** The `private_ledger` app uses a second PostgreSQL database `aip_private` on the same PostgreSQL server (separate database, separate owner role, separate connection alias in Django `DATABASES["private_ledger"]`). A database router sends all `private_ledger` models only to this alias. No foreign keys cross between databases. The normal application database role has no privileges on `aip_private`; a dedicated role is used only by the private ledger connection.
2. **Separate code module.** `apps/private_ledger` is a self-contained Django app with its own models, admin, views, migrations path, and services. It has no dependency on any other app except `identity` for the owner user ID check (by UUID comparison, not a cross-database FK). No other module may import it.
3. **Authorization gate.** Access requires: authenticated owner flag + `private_ledger.access` permission assigned only to the owner role + TOTP MFA on the owner session + recent re-authentication (password confirmation within the session; re-auth valid for 15 minutes). URLs live under a separate path (`/owner/ledger/`) protected by middleware that denies all non-owner accounts. No customer-facing endpoint, no JSON API, no AI tool registration, no search indexing, no reporting join.
4. **Data hygiene.** Private ledger data is excluded from demo data seeds, fixtures, serialized backups that leave the server (its dump is encrypted separately with a different key), logs, analytics, search indexes, reporting, exports, and AI retrieval. Its media (if any) goes to a private prefix with signed access. Audit events for access and changes are written to the business audit log but contain no amounts.

### Process credential matrix (least privilege)

**Stage 1 (actual design now: one application process family on one VPS):**

| Process / role | Business DB `aip` role | Private DB `aip_private` role | Reason |
| --- | --- | --- | --- |
| `web` (gunicorn/Django) | `aip_app` (read/write on business tables only) | `aip_private_app` (SELECT/INSERT/UPDATE on private tables only) | Serves `/owner/ledger/` for the owner; no other process needs private data |
| `worker` (Celery) | `aip_worker` (domain reads/writes needed by tasks; outbox updates; payment reconciliation) | **No credential, no connection alias access** | No worker task reads or writes private ledger. Cross-database events are forbidden; private ledger has no async jobs |
| `scheduler` (Celery Beat) | `aip_scheduler` (read task schedule state, dispatch marks) | **No credential** | Periodic jobs are business expiry, reconciliation, indexing, reporting; none touch private ledger |
| backup job (host cron/script) | `aip_backup` (pg_dump read-only on `aip`) | `aip_private_backup` (pg_dump read-only on `aip_private`) | Runs as a separate script with separate credentials and separate encryption keys; not part of the `web` runtime |
| migration step (deploy) | `aip_migrate` (DDL on `aip`) | `aip_private_migrate` (DDL on `aip_private`) | Runs during deploy only; credentials not available to runtime containers |
| PostgreSQL superuser | not used by application | not used by application | Administrative boundary, documented in threat model |

- The `worker` and `scheduler` containers do **not** receive `PRIVATE_DATABASE_URL` or the private role password. The private connection alias is configured only in the `web` container (and the private migrate/backup steps). This reduces the credential exposure surface: a compromised worker or scheduler cannot connect to `aip_private` with its own environment.
- If a future feature needs a private-ledger background job, it must run in the `web`-owned private process context or move to Stage 2; the worker must not be given the credential silently. Such a change updates this ADR and the threat model.
- The `web` process still holds both credentials. That is the Stage 1 residual risk (see below).

**Stage 2 (not built now):**

| Process / role | Business DB | Private DB | Reason |
| --- | --- | --- | --- |
| `web` / `worker` / `scheduler` | `aip_app` / `aip_worker` / `aip_scheduler` | **No credential** | Private ledger is served by an isolated process |
| `owner_ledger` (separate process/container, optionally separate host) | none (or read-only identity check through a tightly scoped API/DB role) | `aip_private_app` only | Owns `/owner/ledger/` route, its own credentials, and a restrictive network policy |
| backup job | separate business backup role | separate private backup role and key | Independent custody |

### Threat boundary: what the separate database actually protects

The separate database and role **do**:

- prevent an ordinary business-database query, ORM model, report, join, or migration from touching private tables;
- prevent SQL injection or an SQL error that only uses the business database role from reading `aip_private`;
- prevent a business-database credential leak or a leaked business-only dump from exposing private data;
- keep backups, restore, grants, and encryption keys independent;
- make accidental cross-module reads fail loudly;
- in Stage 1 with the credential matrix above, keep the private credential out of the worker and scheduler processes.

The separate database and role **do not**:

- protect the private ledger if the **web process is fully compromised or remote code execution (RCE)** occurs, because that process legitimately holds both connection credentials and serves `/owner/ledger/`;
- protect against a malicious or compromised **deployment shell, host, root/owner account, or `.env` reader**, because that party can read all database credentials and both dumps;
- protect against an authenticated **owner session compromise** that also passes MFA and re-authentication; MFA, session hardening, and re-authentication reduce but do not eliminate this;
- protect against a privileged database superuser or someone with the migration role.

An unauthorized **employee or staff account** without the owner flag/capability cannot enter through the application; that is an application authorization control with separate database support.

### Stage 1 — Initial deployment (accepted residual risk)

- One application process family (`web`, `worker`, `scheduler`) connects to `aip` with per-component narrow roles. **Only `web` connects to `aip_private`**, with a dedicated narrow role used only for owner-ledger routes. The private connection is opened lazily and only inside the owner route/service; no startup query, no model import outside `private_ledger`, no reporting join.
- Credentials are separate per role (separate env vars/secrets), least privilege, rotated on a defined schedule, and never logged. The `web` container's environment holds the private credential; `worker` and `scheduler` do not.
- **Accepted residual risk:** a full `web`-process compromise (RCE) or host/deployment-shell compromise can reach both databases. The owner accepts this residual risk for the initial stage in **ODD-27**. Mitigations in Stage 1: minimal exposed services, container least privilege and read-only filesystem where possible, dependency patching, no debug in production, restricted SSH, separate backup keys, audit of private access, monitoring, and the worker/scheduler credential exclusion above.
- This stage is the **actual** design. The stronger stage is not implemented now.

### Stage 2 — Stronger future isolation (not built now)

- A separate owner-ledger process or service with its own deployment/container (and optionally its own host), its own credentials and database (or same server with a network policy that only that process can reach), and a separate entry route authenticated at the edge, holding only the private connection.
- The business web/worker/scheduler processes then have **no** private-database credentials. Compromise of the business process no longer exposes the private ledger; compromise of the owner-ledger process is the new boundary.
- Trigger to design and build it: ODD-27 selects stronger isolation; more than one person needs access; a regulatory or personal risk assessment requires physical separation; or a security review finds the Stage 1 residual risk unacceptable.
- Until then, no document may claim that the private ledger is isolated from a compromised web process or host.

Separation level: **separate database in the same PostgreSQL cluster** is justified over a schema-only split because database privileges, dumps, and encryption keys are simpler to reason about, and the cost is one connection alias and route config. A separate server is not justified for the initial stage; it is the Stage 2 path.

Migrations for `private_ledger` run with the `--database=private_ledger` flag in the deployment procedure. Tests use a dedicated test database alias and assert that the default connection role cannot query private tables. Tests also assert that staff roles, AI tools, reporting, search, exports, and demo fixtures do not include private data, and that worker/scheduler configuration contains no private credential.

## Alternatives considered

1. **Logical separation only (permission checks in one schema).** Weakest: a permission bug or a careless ORM query could expose data. Rejected.
2. **Separate schema in the same database.** Good improvement, but shares database role, connection, and backup path by default. Rejected in favor of a separate database.
3. **Separate database with both credentials injected into every container.** Rejected in Mission A0.2: least privilege removes the private credential from worker and scheduler; only the web process that serves the owner route needs it.
4. **Separate server or managed instance.** Strongest, but adds hosting cost and operations for a single user. Rejected for the initial stage; this is the Stage 2 option.
5. **External spreadsheet or password manager only.** Not part of this system; rejected if owner wants integrated reports.
6. **Two separate processes from day one (Stage 2 immediately).** Rejected for initial cost. The path exists and is recorded as ODD-27.

## Advantages

- Simple, testable isolation with real database privilege boundaries for ordinary access and business-role leaks.
- Least-privilege process credentials: worker and scheduler cannot reach private data.
- Backup and restore are separate with different encryption keys.
- Residual risk is stated, not hidden.

## Disadvantages

- Two databases to migrate and back up; slightly more deployment steps.
- Stage 1 does not isolate a fully compromised web process or host.
- Two role sets (`aip_app`, `aip_worker`, `aip_scheduler`, `aip_private_app`, backup/migrate roles) to manage.
- No ORM relationship between business and private data; any cross-reference is by stored external ID or manual entry.

## Consequences

- CI tests include negative tests: staff users, AI tools, reporting, search, fixtures, the default DB role, and a configured worker environment cannot read private tables or obtain the private credential.
- The accepted Stage 1 residual risk is recorded in ODD-27 and must be confirmed by the owner before production.
- Stage 2 is a deployment/architecture change, not a rewrite; it moves the connection and route to an isolated process and removes the credential from the web process.

## Security implications

- Multiple independent controls (database role, router, module boundary, middleware, MFA + re-auth, audit, per-process credential matrix) reduce ordinary exposure.
- They do not substitute for process isolation; see the threat boundary table above.
- Re-authentication: password confirmation within the session is valid for 15 minutes; after that the owner must re-enter the password. MFA is required on the owner session before `/owner/ledger/` is reachable; a session without MFA is redirected to the MFA step.
- Backups of `aip_private` use a separate encryption key stored separately from the business backup key.

## Performance implications

- Minimal; separate connection pool only inside the web process for owner routes. Owner-route queries are low volume.

## Operational implications

- Deployment script migrates both databases with separate migration roles; the runtime containers do not hold migration credentials.
- Restore procedure covers both databases with separate verification.
- Incident response must treat web-process or host compromise as potential private ledger exposure (THREAT_MODEL T-02, T-24, T-26, T-27, T-28). Worker/scheduler compromise does not by itself expose `aip_private` in Stage 1.

## Migration implications

- Moving to Stage 2 later requires changing the connection alias, moving the private dump, and deploying the isolated owner-ledger process and route; the private credential is removed from the business `web` container.

## Conditions that justify revisiting

- ODD-27 selects the stronger stage.
- More than one person needs access to personal finance data.
- A background job for the private ledger is requested (must not be added to the worker without updating this ADR).
- Regulatory or personal risk assessment demands physical separation.
- Backup encryption key management becomes centralized.
````

---

## Part 3 — Final module and data-ownership architecture

### 3.1 Layers and allowed direction

- **Direction (authoritative):** higher layer → lower layer only, **L5 → L0**. L0 is the lowest layer (shared foundation); L5 is the highest. A module in Ln may import only lower layers plus same-layer modules explicitly listed in the dependency table (SYSTEM_ARCHITECTURE section 5.1). Upward imports and unlisted same-layer imports are forbidden by import-linter contracts in CI. Cycles are contract violations.
- **Full 31 modules by layer:**
  - L0 (5): `core` (shared kernel), `audit`, `jobs`, `observability`, `media`.
  - L1 (2): `identity`, `customers`.
  - L2 (10): `catalog`, `inventory`, `livestock`, `breeding`, `orders`, `payments`, `shipping`, `promotions`, `species`, `knowledge`.
  - L3 (10): `cart`, `checkout`, `compatibility`, `aquariums`, `assistant`, `seo`, `cms`, `notifications`, `support`, `reviews`.
  - L4 (3): `accounting`, `reporting`, `private_ledger`.
  - L5 (1): `admin_console`.
- **Same-layer exceptions (all, each justified in SYSTEM_ARCHITECTURE section 5.1):** L0 `media → audit`; L2 `inventory → catalog`, `shipping → catalog`, `shipping → orders`, `payments → orders`, `livestock → inventory`, `livestock → catalog`, `livestock → species`, `breeding → inventory`, `breeding → species`, `knowledge → species`, `orders → catalog`, `promotions → catalog`; L3 `aquariums → compatibility`. No reverse edge exists for any exception, so no same-layer cycle results. `private_ledger` imports only `core`, `audit`, `identity`; only its own code and owner-only `admin_console` presentation views may import it.

### 3.2 Ownership map (data owner and public interface)

| Module | Owns (primary tables) | Allowed cross-module interfaces (read/write) |
| --- | --- | --- |
| core | PlatformSetting, FeatureFlag | `core.services`, `core.flags` to all layers |
| audit | AuditEvent (insert-only) | `audit.services.record` |
| jobs | OutboxEvent (`jobs_outbox_event`), ProcessedEvent, JobRun, DeadLetter, WorkerHeartbeat | `jobs.outbox.publish`, `@jobs.handler` |
| observability | none (health/metrics) | middleware/health views |
| media | MediaAsset, MediaVariant, MediaUsage | `media.services.store_upload/attach_usage`, `media.queries.url` |
| identity | User, Role, UserRole, MFADevice, RecoveryCode, LoginAttempt | `identity.services/ queries` (capability, owner UUID) |
| customers | CustomerProfile, Address | `customers.queries/services` (own/customer scope) |
| catalog | Category, Product, ProductType, AttributeDefinition/Option/Value/Choice, ProductImage, RelatedProduct, translations | `catalog.queries` (product UUID, price snapshot), `catalog.services` |
| inventory | InventoryItem, StockPool, StockUnit, StockMovement, StockReservationGroup, StockReservation, StockReconciliation, InventoryShortfall | `inventory.services` (intake, reserve, commit, release, reclassify, adjust, mortality), `inventory.queries` (availability, reservations, payment state read from payments) |
| orders | Order, OrderLine, OrderStatusHistory, OrderNote | `orders.services` (`create_order`, `mark_paid`, cancellation, fulfilment), `orders.queries` |
| payments | PaymentProvider, PaymentIntent, PaymentAttempt, Refund, PaymentReconciliationIssue, ProviderCallbackLog | `payments.services` (initiate, callback, reconcile, refund), `payments.queries` (status, payment state) |
| shipping | ProductShippingClass, ProductShippingAssignment, methods/zones/rules/matrix, PackagePlan, Shipment, ShipmentItem | `shipping.services.quote/plan_packages/create_shipments`, `shipping.queries` |
| promotions | DiscountRule, Coupon, CouponRedemption, Campaign | `promotions.services.quote/redeem/release` |
| livestock | LivestockBatch, IndividualAnimal, HealthObservation, HoldingParameterLog, PassportPublication | `livestock.services`, `livestock.queries.public_passport` |
| breeding | Colony, BreedingCycle, BreedingBatch, SourceRecord, PopulationEstimate, BreedingCost, WaterParameterLog, MortalityRecord | `breeding.services` (cycles, costs, mark_sale_ready) |
| species | SpeciesProfile, ranges, references, warnings | `species.queries` (UUID) |
| knowledge | KnowledgeDomain, KnowledgeArticle, translations, revisions, sources, ReviewRecord | `knowledge.queries/services` |
| cart | Cart, CartLine | `cart.services`, `cart.queries` |
| checkout | CheckoutSession | `checkout.services.prepare/submit` |
| reviews | Review, ReviewModerationLog, Wishlist, WishlistItem | `reviews.queries/services` |
| cms | Page, translations, blocks, configs, Menu/Items | `cms.queries.render_page`, `cms.services` |
| seo | SeoMetadata, SeoRedirect, SitemapSnapshot, SeoAuditFinding, LinkCheckResult, SearchConsole*, SeoSuggestion, SeoIssue | `seo.queries/services` |
| notifications | NotificationTemplate, NotificationLog, SubscriptionPreference | `notifications.services.send` |
| support | SupportTicket, TicketMessage, DoaClaim, DoaEvidence, ClaimDecision | `support.services` |
| compatibility | RuleSet, CompatibilityRule, RuleSource, CompatibilityEvaluation | `compatibility.services.evaluate`, `publish_rule_set` |
| aquariums | AquariumProfile, items, parameter logs, plans | `aquariums.services`, scoped queries |
| assistant | AIProviderConfig, Conversation, Message, GuestConversation, UsageRecord, KnowledgeChunk, AssistantFeedback, CircuitBreakerState | `assistant.services/retrieval` (no write services to commerce/finance) |
| accounting | Account, LedgerConfig, JournalEntry, JournalLine, Expense, SupplierInvoice, PaymentSettlement, AccountingReconciliationIssue, PeriodSnapshot, AlertRule, Alert | `accounting.services` (post_entry, post_event, reverse_entry), `accounting.queries` |
| reporting | ReportSnapshot, SavedReport, DashboardWidgetConfig | `reporting.queries/services` (read-only on source modules) |
| private_ledger | PersonalAccount, PersonalTransaction, Holding, Liability, Valuation, PrivateReportSnapshot, PrivateAttachment (separate DB `aip_private`) | owner-only internal services/views; no cross-module import |
| admin_console | AdminPreference | presentation only; calls owner module services/queries |

### 3.3 Cross-module identifier types and reference rules

| Relationship | Reference type | Owner | Validation / behavior |
| --- | --- | --- | --- |
| Catalog ↔ Shipping | product **UUID** (`public_id`); `ProductShippingAssignment(product_id UUID, shipping_class_id)` | shipping owns assignment; catalog has no field/import | missing assignment blocks quote with clear error; archived product detection |
| Catalog ↔ Species | `Product.primary_species_ref` **UUID**, no FK | catalog stores; species owns profile | presentation composes; missing/unpublished → safe fallback |
| Catalog ↔ Inventory | `InventoryItem.product_id` **UUID**, no FK | inventory stores; catalog validates existence by query | product archive checked against active stock |
| Orders ↔ Inventory | `StockReservationGroup.order_ref` **UUID**, `StockReservation.order_line_ref` **UUID**, no FK | orders owns; inventory stores opaque | checkout/orders call inventory services/queries only |
| Orders ↔ Payments | `PaymentIntent.order_ref` **UUID**, optional FK inside payments? stored as UUID opaque | orders owns | payments reads order total via query and calls `orders.services.mark_paid` |
| Payments ↔ Accounting | event `payment.captured` with `payment_id`, `order_ref` UUID, integer Rial | payments produces; accounting consumes via outbox | idempotent source key; no direct table reads |
| Shipping ↔ Orders/Customers | order UUID, address snapshot values | shipping reads queries, snapshots at order creation | address changes after order do not alter snapshot |
| Breeding ↔ Inventory | `batch_ref` **UUID** opaque | breeding owns batch; inventory stores | idempotent intake; one logical batch may have multiple readiness pools sharing `batch_ref` |
| Livestock ↔ Species | species **UUID**; readiness requests via inventory service | livestock reads; species owns | no copied biology |
| AI ↔ private/restricted data | assistant reads only public content + requesting user's own orders/aquariums; **no** accounting or private_ledger import | assistant owns conversations | SQL scope filter before ranking; negative tests |
| SEO ↔ localized content | object **UUID** + language code; `SeoMetadata` keyed by (object_type, object UUID, language) | seo owns metadata; content modules own slugs/translations | seo reads queries; slug change through owner service creates redirect |
| Customers ↔ AI conversations | `Conversation.user_ref` **UUID**; assistant reads customer language preference only | assistant owns conversation; customers owns profile | customer deletion/anonymization policy separate (ODD-10/ODD-22) |
| All opaque refs | deletion behavior: owners archive/deactivate instead of delete; consumer shows safe fallback or blocks; orphan sweep reports missing owner rows; nothing auto-deleted | — | documented in section 5.3 |

### 3.4 Outbox ownership and event catalogue

- Canonical outbox: **`OutboxEvent`**, table **`jobs_outbox_event`**, owner `jobs`, producer write only via `jobs.outbox.publish` in the same transaction, consumer dedupe on `(event_id, handler_name)` in `jobs_processed_event`. Delivery at-least-once; no global ordering; schema versioning; dead-letter after max attempts; operator replay safe; processed retention default 30 days; no secrets or unnecessary personal data.
- Canonical event catalogue and payload identities are in SYSTEM_ARCHITECTURE section 5.4 (embedded in Part 4). Key canonical facts: `payment.captured:<attempt_uuid>`, `shipment.delivered:<shipment_uuid>`, `order.completed:<order_uuid>`, `refund.completed:<refund_uuid>`, `payment.fee_recorded:<attempt_uuid>:<fee_ref>`, `settlement.recorded:<settlement_uuid>`, `inventory.mortality_recorded:<movement_uuid>`, `breeding.cost_recorded:<cost_uuid>`. `order.delivered` is removed and must not be produced or consumed.
- **Remaining coupling risks:** same-layer `inventory → catalog`, `shipping → orders`, `payments → orders`, `livestock/breeding → inventory` are justified but must be protected by import-linter and interface tests; `support` and `assistant` read several modules and need scope tests; `reporting` imports many modules read-only and must never gain write access; `admin_console` is thin but broad (all modules) and relies on per-route capability checks; `accounting` has read-only references into commerce and must consume only outbox snapshots, not direct joins.

---

## Part 4 — Final System Architecture (verbatim)

The complete final content of `docs/architecture/SYSTEM_ARCHITECTURE.md` (version 1.2) follows, in exact source order.

````markdown
# System Architecture

- **Product:** Aquatic Intelligence Platform (working name)
- **Document status:** Architecture proposal for Mission A0.2 (final architecture closure and implementation readiness). Not implemented.
- **Version:** 1.2 (Mission A0.2); Mission A0 version 1.0 and Mission A0.1 version 1.1 preserved in history
- **Date:** 2026-12-15
- **Correction report:** [MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md](../reports/MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md)
- **Related documents:** [Product Baseline](../product/PRODUCT_BASELINE.md), [ADR Index](ADR_INDEX.md), [Open Decisions](OPEN_DECISIONS.md), [Threat Model](THREAT_MODEL.md), [Test Strategy](TEST_STRATEGY.md), [Traceability Matrix](TRACEABILITY_MATRIX.md)
- **Diagram sources:** [docs/architecture/diagrams/](diagrams/)

This document describes the **proposed** architecture. Nothing in it is implemented or tested in production. Requirement IDs refer to [PRODUCT_BASELINE.md](../product/PRODUCT_BASELINE.md). Decision IDs in square brackets refer to ADRs.

---

## 1. Executive architecture summary

The platform is a **Django-centered modular monolith** deployed on a single VPS with Docker Compose. It has one primary relational database (PostgreSQL 18) and one separate database for the owner private ledger. Shared state is externalized to the database and Redis so the application can later run on more than one server.

Key architectural choices:

| Area | Choice | ADR |
| --- | --- | --- |
| Application shape | Modular monolith; ~31 Django apps grouped in layers L0–L5 with enforced dependency direction L5 → L0 | [ADR-001](ADRs/ADR-001-modular-monolith.md), [ADR-004](ADRs/ADR-004-module-communication.md) |
| Runtime | Python 3.14.x, Django 6.1.x, upgrade to Django 6.2 LTS (planned April 2027) | [ADR-000](ADRs/ADR-000-version-selection.md) |
| Database | PostgreSQL 18; JSON only for non-commercial metadata; typed attribute discriminator with database constraints | [ADR-003](ADRs/ADR-003-postgresql-data-ownership.md), [ADR-009](ADRs/ADR-009-dynamic-product-attributes.md) |
| UI | Django Templates + HTMX + Alpine.js + Tailwind CSS; HTML-first, progressive enhancement; mobile is a first-class surface | [ADR-002](ADRs/ADR-002-django-frontend.md) |
| Async work | Transactional outbox in PostgreSQL + Celery worker and Beat scheduler with Redis broker; sessions in PostgreSQL; no Redis locks | [ADR-004](ADRs/ADR-004-module-communication.md), [ADR-005](ADRs/ADR-005-background-jobs.md), [ADR-006](ADRs/ADR-006-redis-cache-state.md) |
| Inventory | Append-only stock ledger with disjoint stock buckets, per-allocation reservations, row locks, and database constraints | [ADR-010](ADRs/ADR-010-live-inventory-concurrency.md) |
| Payments | Provider-neutral adapter; external calls outside database locks; server-to-server verification; idempotent callbacks; timeouts are unknown, not failed | [ADR-011](ADRs/ADR-011-payment-boundaries.md) |
| Finance | Append-only double-entry business ledger; posted entries immutable; correction only by new linked reversal entries; receipt and revenue recognition separate; personal ledger in a separate database and role; Stage 1 private credential only in `web` | [ADR-012](ADRs/ADR-012-financial-ledger.md), [ADR-013](ADRs/ADR-013-owner-private-ledger-isolation.md) |
| AI | One OpenAI-compatible gateway, four read-only workflows, permission-filtered retrieval, encrypted secrets, hard safety boundary | [ADR-014](ADRs/ADR-014-ai-provider-secrets.md), [ADR-015](ADRs/ADR-015-rag-permission-retrieval.md) |
| Bilingual | `/fa/...` and `/en/...`, explicit translation tables, disable/enable English without data loss | [ADR-008](ADRs/ADR-008-bilingual-url-content.md) |
| Deployment | Single VPS, Docker Compose, defined growth triggers; private ledger isolated by database role with worker/scheduler credential exclusion now, separate process later | [ADR-017](ADRs/ADR-017-deployment-topology.md) |

Critical invariants **that must be enforced and verified by automated tests during implementation** (see [TEST_STRATEGY.md](TEST_STRATEGY.md)). No application test has been created or executed in Mission A0 or A0.1; these are obligations, not test results:
1. No oversell under concurrent checkout.
2. Duplicate payment callbacks have no duplicate financial effect.
3. An order is not "paid" because a payment was requested.
4. AI cannot modify inventory, payments, orders, or accounting.
5. Users cannot access other users' private data.
6. Staff cannot access the owner private ledger through the application; the Stage 1 process/host boundary is an accepted residual risk (ADR-013). Only the `web` process holds the private-ledger credential in Stage 1; `worker` and `scheduler` do not.
7. Disabling English never deletes translations.
8. AI provider failure never blocks ordinary store operation.
9. Reservations expire and release; a line can span pools; released reservations are never reactivated.
10. Failed background jobs never silently corrupt state.
11. Every posted journal entry is balanced and immutable; reversal creates a new entry and leaves the original unchanged.
12. No external payment provider call runs inside a database transaction or while holding a stock/order lock. A new payment attempt cannot be created while an earlier attempt of the intent is unresolved; a verified capture is recorded as a payment fact even when inventory fulfilment fails.
13. Stock pools are homogeneous by readiness class; per pool `available = on_hand - reserved` for saleable classes; lost stock is a historical counter derived from movements and is never a bucket or double counted.
14. A product attribute value cannot contradict its definition's data type, use a definition or option of another definition or product type, or link a multi-choice option to a non-multi-choice parent.
15. Reservation groups are idempotent by submission key; a retried submission returns the existing group and never re-plans allocations.
16. Reservation expiry is coordinated with unresolved payments: a bounded grace window defers expiry, and a late verified capture is recorded as a payment fact with `NEEDS_STOCK_RESOLUTION` (never negative stock).
17. Journal entries cannot commit unbalanced; posted entries are immutable; reversal is a new linked entry; functional currency is enforced by a database trigger, not a cross-table CHECK.
18. All monetary values are integer Rial with an explicit currency code; Toman is a display denomination (1 Toman = 10 Rial) with no silent conversion anywhere.
19. Outbox events use one canonical name (`OutboxEvent`, table `jobs_outbox_event`), at-least-once delivery, and idempotent consumers.

**Readiness verdict:** READY WITH CONDITIONS. See [section 24](#24-architecture-readiness-verdict).

---

## 2. Architectural principles

1. **One owner per fact.** Every entity has exactly one owning module. Other modules read through public query services or events.
2. **Correctness at the database.** Stock and money invariants are enforced by constraints and locks, not frontend checks.
3. **Explicit boundaries.** Dependency direction is **higher layer → lower layer only, L5 → L0**. L0 is the shared foundation (shared kernel: `core`). No module imports a higher layer. Within a layer, imports are allowed only where section 5.1 explicitly lists them. Cycles are rejected by import-linter contracts in CI.
4. **Monolith with extraction paths.** No microservices now. Shared state is externalized so scaling or extraction later is practical.
5. **Simple operations.** One artifact, one Compose project, one database backup path. Complexity must be justified by a measured need.
6. **AI assists; it does not act.** AI is read-only, grounded, and optional. Deterministic code computes compatibility and financial truth.
7. **Privacy by scope.** Personal data and the owner private ledger are scoped in code and in database privileges; the limits of database separation against a compromised process are stated in ADR-013, not overstated.
8. **Progressive enhancement.** Core purchase flows work without JavaScript. JavaScript is small and under CSP.
9. **Decisions are recorded.** Then-unknown business rules stay open; they are not invented in code.
10. **Economics matter.** Use the simplest design that satisfies requirements and budgets.
11. **Mobile is first-class.** The mobile experience is purpose-designed (PRD-UX-04), with its own navigation, interactions, acceptance tests, and separate performance budgets; it is not a reduced desktop layout.

---

## 3. System context

Actors:

| Actor | Access | Main needs |
| --- | --- | --- |
| Guest | Public pages, public AI limited to 3 messages | Browse catalog, read knowledge, ask limited questions |
| Registered customer | Own profile, cart, orders, aquarium profiles, full AI quotas | Buy, track orders, plan aquariums, keep conversation history |
| Staff (role-scoped) | Only modules granted by role | Manage inventory, orders, content, support, SEO, or accounting |
| Owner | All modules plus private ledger and platform settings | Operate business, see reports, configure providers and AI |
| System jobs | Internal | Expire reservations, verify payments, post ledger, index content, backups |
| External systems | Outbound calls; payment callback inbound | Payment providers, LLM provider, email/SMS, Search Console, storage/CDN |

External interfaces:
- **Inbound:** HTTPS browser traffic; payment callbacks (`/payments/callback/<provider>/...`); optional Google Search Console API outbound fetch (OAuth-backed).
- **Outbound:** payment provider APIs (request, verify, inquiry, refund where documented); LLM API (OpenAI-compatible); email/SMS providers; object storage; Search Console API.

Trust boundaries: (1) Internet to reverse proxy; (2) reverse proxy to web container; (3) web/worker to external providers; (4) business database to private ledger database (database role boundary for normal access; in Stage 1 the same web process holds both credentials, so this is not a full process boundary — ADR-013, threat model T-02/T-24/T-26/T-27/T-28); (5) public content vs. owner-only data within the app (enforced by services and queries, not by network).

Diagram: [01-system-context.mmd](diagrams/01-system-context.mmd).

---

## 4. Runtime architecture

Components (Docker Compose, one VPS) [ADR-017]:

| Component | Responsibility | Scale unit |
| --- | --- | --- |
| `caddy` | TLS termination, HTTP routing, static files, request limits | 1 per host |
| `web` | Django (gunicorn) serving storefront, dashboard, Django Admin, HTMX partials, payment callbacks, and customer payment result pages | N processes, later N hosts |
| `worker` | Celery workers for queues `default`, `outbox`, `notifications`, `media`, `ai`, `reports` | N processes |
| `scheduler` | Celery Beat periodic dispatch | 1 instance |
| `postgres` | Business DB `aip` and private DB `aip_private` | 1 per host |
| `redis` | Cache, rate-limit counters, Celery broker. No sessions (database sessions in PostgreSQL), no distributed locks | 1 per host |

Request path: Browser → Caddy → gunicorn → Django view (module service/query) → PostgreSQL/Redis. Long work is written to the outbox in the same transaction and executed by the worker later.

Diagram: [02-container-runtime.mmd](diagrams/02-container-runtime.mmd). Deployment diagram: [06-deployment-topology.mmd](diagrams/06-deployment-topology.mmd).

---

## 5. Module map and dependencies

Project layout:

```text
config/                  Django project settings and urls
apps/
  l0: core, audit, jobs, observability, media
  l1: identity, customers
  l2: catalog, inventory, livestock, breeding, orders, payments,
      shipping, promotions, species, knowledge
  l3: cart, checkout, compatibility, aquariums, assistant, seo,
      cms, notifications, support, reviews
  l4: accounting, reporting, private_ledger
  l5: admin_console
templates/               storefront and dashboard templates
static_src/              Tailwind input and small JS modules
```

**Layer rule (authoritative direction: L5 → L0):** L0 is the lowest layer (shared foundation) and L5 the highest. A module in layer Ln may import only modules in **lower** layers (Ln-1 ... L0) plus modules in its own layer where the dependency table in section 5.1 explicitly lists the edge. It must never import a module in a higher layer. L0 is the shared kernel: `core` is the shared kernel module, and `audit`, `jobs`, `observability`, and `media` are L0 infrastructure modules that any higher layer may import; within L0 a module imports only `core` unless the table lists another edge (for example `media` imports `core` and `audit`). Same-layer edges are denied by default. Cycles are rejected by import-linter: the layered contract plus per-module forbidden-import contracts and a cycle check run in CI; a same-layer cycle or any back edge fails the build. The module diagram [03-module-architecture.mmd](diagrams/03-module-architecture.mmd) uses the same direction: arrows point from a higher layer to a lower layer.

### 5.1 Dependency table (allowed imports)

| Module | Layer | Allowed module dependencies | Priority |
| --- | --- | --- | --- |
<!-- Same-layer edges are explicit exceptions; every other edge, including every upward edge, is forbidden by import-linter. See the same-layer exception table below this table. -->
| core | L0 | — | A |
| audit | L0 | core | A |
| jobs | L0 | core | A |
| observability | L0 | core | A |
| media | L0 | core, audit | A |
| identity | L1 | core, audit, jobs | A |
| customers | L1 | core, audit, identity, media | A |
| catalog | L2 | core, audit, jobs, media, identity (never shipping or species; see 5.3) | A |
| inventory | L2 | core, audit, jobs, catalog (product id refs only), identity | A |
| promotions | L2 | core, audit, catalog | A |
| shipping | L2 | core, audit, jobs, media, catalog (product refs), orders (status refs only), customers (address read) | A |
| payments | L2 | core, audit, jobs, identity, orders (status update via service) | A |
| orders | L2 | core, audit, jobs, catalog (read), identity | A |
| livestock | L2 | core, audit, media, inventory (service), catalog (refs), species (read, optional) | B |
| breeding | L2 | core, audit, inventory (intake service), species (read) | B |
| species | L2 | core, audit, media | B |
| knowledge | L2 | core, audit, media, species (read) | B |
| cart | L3 | core, catalog (read), inventory (availability query) | A |
| checkout | L3 | cart, catalog, inventory, promotions, shipping, orders, payments, customers, core, audit | A |
| reviews | L3 | core, audit, catalog (read), orders (purchase check), media, identity | A |
| cms | L3 | core, audit, media, catalog (read for product blocks), knowledge (read) | A |
| seo | L3 | core, audit, media, jobs, catalog/knowledge/cms/species (read via queries) | A |
| notifications | L3 | core, jobs, identity (contact data via customers query) | A |
| support | L3 | core, audit, orders (read), shipping (read), inventory (loss service), media, customers | B |
| compatibility | L3 | core, species (read) | B |
| aquariums | L3 | core, audit, species (read), compatibility (service), customers, catalog (read) | B |
| assistant | L3 | core, audit, jobs, media, catalog/species/knowledge/seo (read), orders (own read), aquariums (own read), customers (language preference) | B |
| reporting | L4 | read services of orders, inventory, payments, accounting, shipping, breeding, catalog | B |
| accounting | L4 | core, audit, jobs, catalog (cost refs), orders/payments/inventory/shipping/breeding (via events and read refs) | B |
| private_ledger | L4 | core, audit, identity (owner check only; separate DB) | B |
| admin_console | L5 | all modules via their service/query interfaces | A |

Same-layer edges in this table are explicit, individually listed exceptions. Any edge not listed (including every upward edge to a higher layer) is forbidden by the import-linter contract. A module with no row entry for another module must not import it; for example `catalog` does not list `shipping` or `species`, so it may not import them.

**Same-layer exception table (all same-layer edges, each justified):**

| Layer | Source → Target | Justification | Acyclic check |
| --- | --- | --- | --- |
| L0 | `media` → `audit` | Media writes audit records for upload/usage changes | `audit` imports only `core` |
| L2 | `inventory` → `catalog` | Validate product existence by UUID at service boundary; no catalog model import | `catalog` does not import `inventory` |
| L2 | `shipping` → `catalog` | Read product references and published state for classification/quotes | `catalog` has no shipping field or import |
| L2 | `shipping` → `orders` | Read order status through `orders.queries`; shipping does not write orders | `orders` does not import `shipping` |
| L2 | `payments` → `orders` | Read order total and call `orders.services.mark_paid` | `orders` does not import `payments` |
| L2 | `livestock` → `inventory` | Call inventory intake/readiness services; inventory never imports livestock | `inventory` does not import `livestock` |
| L2 | `livestock` → `catalog` | Read product references for intake/passport; catalog never imports livestock | `catalog` does not import `livestock` |
| L2 | `livestock` → `species` | Read species profile by query; species never imports livestock | `species` imports no L2 module |
| L2 | `breeding` → `inventory` | Call inventory intake service; inventory never imports breeding | `inventory` does not import `breeding` |
| L2 | `breeding` → `species` | Read species profile; species never imports breeding | `species` imports no L2 module |
| L2 | `knowledge` → `species` | Reference species profile; species never imports knowledge | `species` imports no L2 module |
| L3 | `aquariums` → `compatibility` | Call `compatibility.evaluate(input)` with plain values | `compatibility` imports only `core`, `audit`, `species` |
| L2 | `orders` → `catalog` | Read product snapshot data at order creation; catalog does not import orders | `catalog` does not import `orders` |
| L2 | `orders` → `identity` (L1) and `orders` → `catalog` (L2) are listed in the table; no other same-layer edges exist | — | — |

The following edges are same-layer only in the table above and have no reverse edge: `promotions` → `catalog` (`catalog` never imports `promotions`); `shipping` → `orders`/`customers` (neither imports `shipping`); `payments` → `orders` (`orders` never imports `payments`); `catalog` → `identity` (L2→L1, downward). `support` → `shipping` is L3→L2 (downward). `seo` reads `catalog`, `knowledge`, `cms`, `species` through queries; none of them imports `seo`. `assistant` reads `orders` and `aquariums` through scoped queries; neither imports `assistant`. `reporting` and `accounting` import only lower-layer modules; none of those modules imports `accounting` or `reporting`. `private_ledger` imports only `core`, `audit`, `identity`; no module imports `private_ledger` except its own code and owner-only `admin_console` presentation views. No dependency cycle exists in the allowed-edge graph; import-linter enforces the layered contract and a cycle check in CI.

No module imports `private_ledger` except `admin_console` presentation views and its own URLs. `reporting`, `accounting`, `assistant`, `seo`, and customer-facing code never import it.

### 5.2 Cycle analysis

- `checkout` sits above `cart`, `orders`, `payments`, `inventory`, `shipping`, `promotions` and depends on them downward. Those modules never import `checkout`.
- `orders` does not import `payments`, `shipping`, or `inventory`. It exposes `mark_paid`, `mark_shipped_summary`, and status transition services called by `checkout`, `payments`, and `shipping`.
- `inventory` does not import `orders`. Reservations store `order_ref` as an opaque string set by `checkout`.
- `shipping` reads order status through `orders.queries` only; `orders` stores no shipping rule logic. `shipping` owns product shipping classification (`ProductShippingClass`, `ProductShippingAssignment`) and reads catalog product references; `catalog` never imports `shipping` and has no shipping field.
- `catalog` stores `primary_species_ref` as an opaque UUID (no FK, no import of `species`). The L5 presentation layer composes product and species data from `catalog.queries` and `species.queries`; `species` never imports `catalog`.
- `livestock` calls `inventory` services downward; `inventory` never imports `livestock`. `livestock` and `knowledge` may read `species` (listed same-layer exception).
- `inventory` stores opaque `order_ref` and `order_line_ref` strings and never imports `orders` or `checkout`; `orders` and `checkout` call inventory services/queries and never read inventory tables directly.
- `media` never imports content modules; usage registration is done by the calling module into `media.services.attach_usage`.
- `seo` reads content through low-level module queries and never writes content; content modules do not import `seo` (their templates receive SEO data via `seo.queries` from views).
- `aquariums` calls `compatibility.evaluate(input)` and passes plain values; `compatibility` never imports `aquariums`. The dependency table row for `compatibility` is: `core`, `audit`, `species` only.
- `accounting` receives business facts through outbox events and read-only references; no commerce module imports `accounting` and `accounting` does not import `private_ledger`.
- No module imports `private_ledger` except its own code and the owner-only admin views in `admin_console`.

### 5.3 Cross-module reference rules

Where a module needs data from another owner, the reference mechanism is one of:
- **Service call** (synchronous, through the owner's `services.py`), for a write or an authoritative decision.
- **Query call** (read-only, through the owner's `queries.py`), for display or validation.
- **Opaque identifier** with an explicit type (see the identifier table below; no foreign key, no import), when the owner is in a higher or same non-allowed layer, or across a transactional boundary. The owner validates on write and the consumer never joins.
- **Event snapshot** (immutable value copied into an order line, audit record, or outbox payload), for historical facts that must not change.

**Identifier types (explicit; no vague "UUID string or integer"):**

| Concept | Identifier type | Owner | Notes |
| --- | --- | --- | --- |
| `Product` | UUID `public_id` (unique, exposed); internal bigint `id` never crosses a module boundary | `catalog` | `inventory`, `shipping`, `cart`, `orders`, `reviews`, `seo`, `assistant` use the product UUID |
| `Order` | UUID `public_id` (unique) | `orders` | `order_ref` in `inventory`, `payments`, `shipping` is this UUID |
| `OrderLine` | UUID `public_id` (unique) | `orders` | `order_line_ref` in `inventory` is this UUID |
| `PaymentIntent`, `PaymentAttempt`, `Refund` | UUID `public_id` (unique); internal bigint `id` | `payments` | Public payment result/callback route uses intent UUID |
| `Shipment`, `ShipmentItem` | UUID `public_id` (unique) | `shipping` | Events use shipment UUID |
| `SpeciesProfile` | UUID `public_id` (unique) | `species` | `Product.primary_species_ref` is this UUID; breeding/knowledge/aquariums/compatibility use it |
| `BreedingBatch`, `BreedingCycle`, `BreedingCost` | UUID `public_id` (unique) | `breeding` | `batch_ref`, `breeding_cost_ref` opaque UUIDs in `inventory`/`accounting` |
| `LivestockBatch`, `IndividualAnimal`, `PassportPublication` | UUID `public_id` (unique) | `livestock` | Public passport URL uses the publication UUID |
| `InventoryItem`, `StockPool`, `StockUnit`, `StockReservation*` | Internal bigint `id`; `StockReservationGroup.public_id` UUID | `inventory` | Internal IDs never leave `inventory`; other modules use product/order UUIDs through services |
| `MediaAsset` | UUID `public_id` (unique) | `media` | Content modules store asset UUID |
| `Category`, `Page`, `KnowledgeArticle`, `Conversation` | UUID `public_id` (unique) | owning module | Public URLs use slugs; cross-module refs use UUID |
| `User` | UUID `public_id` (unique), internal bigint `id` | `identity` | `actor_id` in audit and ownership checks use user UUID |
| `AuditEvent` | bigint `id` (internal) | `audit` | Not referenced across modules except admin display |

Deletion behavior for every opaque reference: the owner soft-archives/deactivates rather than deletes (products, species, batches, media used by content); a consumer with a dangling opaque reference renders a safe fallback (for example missing species profile → care section fallback) or blocks the operation with a clear error (for example archived product cannot be ordered). Orphan detection jobs list opaque references with no owner row (for example `inventory` product UUIDs missing from `catalog`, `shipping` assignments whose product was permanently removed); nothing is auto-deleted. Eventual consistency: query-based references are fresh; snapshot references are immutable by design; references validated at write time are checked again at the consuming operation.

Every cross-module reference in the design:

| Source owner | Target owner | Reference | Mechanism | Permitted read | Forbidden write | Direction | Consistency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| catalog | shipping | Product shipping classification | `shipping` owns `ProductShippingAssignment(product_id, shipping_class_id)` keyed by catalog product ID; `catalog` has no field | shipping reads catalog product; checkout/orders receive classification via shipping quote/snapshot | shipping never edits product data; catalog never writes assignment | shipping (L2) → catalog (L2, listed) | On product publish, shipping assignment validated; missing class blocks shipping quote with a clear error |
| catalog | species | `Product.primary_species_ref` | Opaque UUID, no FK, no import | presentation composes `catalog` + `species.queries`; species owns biological data | catalog never copies ranges; species never edits product | none (composed at L5) | If species ref is missing or unpublished, care section shows a safe fallback; product remains viewable |
| inventory | catalog | `InventoryItem.product_id` | Opaque product ID, no FK/import | inventory queries product existence through catalog read at service boundary (allowed edge) | inventory never edits catalog | inventory (L2) → catalog (L2, listed) | Product archive checked against active stock via query before completion |
| inventory | orders/checkout | `StockReservation.order_ref`, `order_line_ref` | Opaque UUID strings, no FK/import | inventory returns reservations for an order ref to the owning caller; no order field reads | inventory never marks orders; orders never edits reservations | checkout/orders (L3/L2) → inventory (L2) | Reservation creation and order creation share one transaction; release/expiry events via outbox |
| orders | catalog, customers | Order line product/price snapshot, address snapshot | Snapshot values copied at order creation (product UUID, price integer Rial with `currency_code = IRR`); `customers` address snapshot passed as a value object | orders reads catalog/customer queries at creation only | orders never edits catalog/customer data; later catalog changes never alter orders | orders (L2) → catalog (L2 listed), customers (L1) | Strong at creation; immutable afterwards |
| orders | shipping / payments | status and total references | Service/query calls through `orders.services` / `orders.queries` | payments reads order total and calls `mark_paid`; shipping reads status and calls fulfilment service | payments/shipping never write order tables directly | payments/shipping (L2) → orders (L2, listed) | Payment confirmation and order paid state commit in one short transaction; shipment updates via service and audit |
| payments | orders, inventory | capture confirmation and fulfilment | Step 3a short transaction records verified capture and emits `payment.captured`; step 3b calls `orders.mark_paid` and `inventory.commit_reservation` in a separate short transaction; shortfall moves the order to `NEEDS_STOCK_RESOLUTION` | payments reads order status; no direct table reads | payments never edits order lines or stock tables directly | payments (L2) → orders/inventory (L2 listed) | Payment fact committed in 3a; fulfilment in 3b may end in shortfall; outbox events in the same transaction as their step |
| shipping | orders, customers | order status, delivery address | Queries and snapshots | shipping reads status/address for quote and shipment | no write to orders/customers | shipping (L2) → orders/customers (listed) | Quote uses current data; order totals snapshot at checkout |
| breeding | inventory | saleable batch intake | `breeding.services.mark_sale_ready` calls `inventory.services.intake` with idempotency key; inventory stores `breeding_batch_ref` opaque | breeding stores returned pool ID; inventory does not read breeding tables | breeding never writes stock; inventory never edits breeding | breeding (L2) → inventory (L2, listed) | One pool per batch via idempotency key; retry returns existing pool |
| livestock | inventory, species | readiness request, biological reference | Service call for readiness/intake; species profile read via query | livestock reads stock queries; species read-only | livestock never writes stock movements directly; species never writes livestock | livestock (L2) → inventory/species (listed) | Readiness changes through inventory service with audit; species by query (no copies) |
| support | inventory | DOA loss | `inventory.services.record_loss` with claim reference | support reads inventory status; order/shipment reads through queries | support never writes ledger or orders directly | support (L3) → inventory/orders/shipping (lower) | Loss movement and claim decision commit together; accounting reacts by outbox |
| accounting | orders, payments, inventory, shipping, breeding | postings | Outbox events with canonical names and source keys (`payment.captured`, `shipment.delivered`, `order.completed`, `refund.completed`, `payment.fee_recorded`, `settlement.recorded`, `inventory.mortality_recorded`, `breeding.cost_recorded`); read-only references use UUIDs | accounting consumes event payloads and read refs; no direct table joins into owner tables | accounting never edits commerce/inventory; commerce never imports accounting | events from lower/same modules to accounting (L4) → read refs | Eventual, bounded by outbox lag, monitored and reconciled |
| seo | catalog, knowledge, cms, species | published slugs/titles/URLs | Read queries only; suggestions applied through owner's own service | seo reads published content | seo never writes content directly | seo (L3) → L2/L3 listed | Eventual index refresh via events; slug change through owner service creates redirect |
| assistant | catalog, species, knowledge, seo, orders, aquariums, customers | retrieval context | Read queries with actor scope; own orders/aquariums fetched at query time | assistant reads only public content plus requesting user's own records | assistant has no write services into commerce, finance, settings | assistant (L3) → lower/listed | Direct read for own data (always fresh); public chunks refreshed by events and orphan sweep |
| admin_console | all modules | presentation actions | Owner module services/queries only | presentation reads; writes only through owner service | admin_console owns no domain data except `AdminPreference` | admin_console (L5) → all lower layers | Same transaction as owner service; no direct ORM writes |
| private_ledger | identity | owner check | Owner user UUID comparison only, separate database | reads owner flag/UUID via identity query at route gate | no cross-database FK or query | private_ledger (L4) → identity (L1, listed) | n/a (separate database) |

### 5.4 Outbox ownership and canonical event catalogue

- **Outbox table owner:** `jobs`. Model `OutboxEvent`, table `jobs_outbox_event`. Producers write only via `jobs.outbox.publish(...)` in their own transaction; consumers dedupe through `jobs.ProcessedEvent` on `(event_id, handler_name)`. Delivery is **at-least-once**; there is no global ordering guarantee and no claim of exactly-once delivery (ADR-004).
- Every event has `event_id` (UUID), `event_type`, `schema_version`, `aggregate_type`, `aggregate_id` (UUID), `payload`, `occurred_at`. Consumers validate the payload; breaking changes use a new event type or incremented version.
- Canonical business events (producer → consumers):

| Event type | Producer | Main consumers | Payload identity / idempotency note |
| --- | --- | --- | --- |
| `catalog.product.published` / `.unpublished` / `.updated` | catalog | seo, assistant (index), media (orphan sweep) | product UUID, version |
| `catalog.price.changed` | catalog | audit/reporting cache invalidation | product UUID + version |
| `identity.user.registered` | identity | customers, notifications | user UUID |
| `order.created` | orders | notifications, reporting | order UUID |
| `order.paid` | orders (step 3b) | notifications, reporting, audit | order UUID; written in the same transaction as the sale commitment when stock is available |
| `order.completed` | orders | accounting (if ODD-23 selects completion), reporting | `order.completed:<order_uuid>` accounting source key |
| `order.needs_stock_resolution` | orders/inventory | notifications, admin alert, reporting | order UUID + shortfall UUID |
| `order.cancelled`, `order.fulfilment_updated`, `order.refunded_partial`, `order.refunded_full` | orders | notifications, reporting, promotions (coupon release) | order UUID + version |
| `payment.initiated` | payments | audit | attempt UUID |
| `payment.captured` | payments (step 3a) | accounting (receipt/advance posting), notifications, reporting | `payment.captured:<attempt_uuid>`; never emitted twice for one attempt |
| `payment.failed`, `payment.unknown`, `payment.amount_mismatch`, `payment.reversed` | payments | audit, admin alert, reconciliation | attempt UUID + resolution |
| `payment.fee_recorded` | payments | accounting | `payment.fee_recorded:<attempt_uuid>:<fee_ref>` |
| `refund.completed` | payments | accounting, orders, notifications | `refund.completed:<refund_uuid>` |
| `settlement.recorded` | accounting (or payments settlement import) | accounting posting, reporting | `settlement.recorded:<settlement_uuid>` |
| `inventory.reservation_group_created` | inventory | reporting/audit | group UUID |
| `inventory.reservation_expired` | inventory | checkout (close stale session), reporting | group UUID; one per group expiry |
| `inventory.sale_committed` | inventory (step 3b) | accounting/reporting (cost/revenue basis), audit | reservation group UUID + movement id |
| `inventory.movement_posted` | inventory | reporting | movement UUID |
| `inventory.mortality_recorded` | inventory | breeding (link loss), accounting | `inventory.mortality_recorded:<movement_uuid>` |
| `inventory.stock_low` | inventory | notifications, admin | product UUID |
| `shipment.created`, `shipment.status_changed` | shipping | orders (fulfilment status), notifications | shipment UUID + version |
| `shipment.delivered` | shipping | accounting (delivery-triggered recognition if ODD-23 selects it), orders (`order.completed` when all lines delivered), notifications, support (DOA window) | `shipment.delivered:<shipment_uuid>`; includes delivered `order_line_ref`s and quantities |
| `shipping.cost_recorded` | shipping | accounting | shipment UUID + cost reference |
| `breeding.cost_recorded` | breeding | accounting (after ODD-25 allocation policy; facts stored from day one) | `breeding.cost_recorded:<cost_uuid>` |
| `breeding.batch.sale_ready` | breeding | reporting/audit | batch UUID |
| `accounting.entry_posted` | accounting | reporting | entry UUID |
| `accounting.reconciliation_issue`, `accounting.alert_raised` | accounting | admin alert, notifications | issue/alert UUID |
| `media.asset.ready`, `media.asset.rejected` | media | content modules | asset UUID |
| `knowledge.article.*`, `species.profile.*`, `cms.page.*` | knowledge/species/cms | seo, assistant | object UUID + version |

- `order.delivered` is **not** a canonical event and must not be produced or consumed. The canonical delivery facts are `shipment.delivered` (per shipment) and `order.completed` (all lines delivered).
- Events never carry secrets, card data, or unnecessary personal data; `accounting` receives value snapshots needed for a journal entry and identifiers for follow-up reads.

---

## 6. Module responsibilities

Each entry gives the module contract. **Owns** means the only writer of those tables. **Reads** lists public interfaces it may call. **Never modifies** lists data outside its ownership. Events are facts in past tense (see [ADR-004](ADRs/ADR-004-module-communication.md)). Cross-module writes happen only through the owner's services.

### 6.1 Foundation modules (L0)

**core — Platform Configuration** (Priority A)
- Responsibility: platform settings (store name, contact info, currency display, active languages, refund and discount limits), feature flags, draft/published workflow helper, translation base pattern, shared pricing helpers.
- Owns: `PlatformSetting`, `FeatureFlag`. Reads: identity (audit actor id only). Never modifies: any domain data.
- Interface: `core.services.get_setting(key)`, `core.flags.is_enabled(code)`, `core.workflow` transition helper, `core.i18n.active_languages()`.
- Events: produces `setting.changed`, `language.toggled`. Consumes: none. Dependencies: none.
- Security: owner-only writes for sensitive settings; every change audited. Priority: A.

**audit — Audit Logging** (Priority A)
- Responsibility: durable append-only record of security and business-sensitive actions.
- Owns: `AuditEvent`. Reads: never business data; takes plain values from callers. Never modifies: any other table.
- Interface: `audit.services.record(actor, action, object_type, object_id, reason=None, metadata=None)`. Events: none. Dependencies: core.
- Security: insert-only; no update or delete paths; reading restricted to owner and administrator; values must not include secrets or private ledger amounts. Priority: A.

**jobs — Background Jobs and Outbox** (Priority A)
- Responsibility: transactional outbox table `jobs_outbox_event` (model `OutboxEvent`), event dispatch to Celery tasks, idempotent handler registry, retry and dead-letter records, worker heartbeat, periodic task definitions.
- Owns: `OutboxEvent`, `ProcessedEvent`, `JobRun`, `DeadLetter`, `WorkerHeartbeat`. Reads: none from business modules (handlers are registered by consuming modules). Never modifies: business data directly.
- Interface: `jobs.outbox.publish(event_type, aggregate, payload, schema_version=1)` (same transaction), `@jobs.handler("event.type")` registration. Events: internal. Dependencies: core.
- Outbox contract: at-least-once delivery; consumers dedupe on `(event_id, handler_name)`; `schema_version` for breaking payload changes; dead-letter after max attempts with alert; operator replay is safe; retention default 30 days for processed rows; payloads contain no secrets or unnecessary personal data (ADR-004).
- Security: dead-letter and job operations visible to owner only; payloads must not contain secrets. Priority: A.

**observability — Observability** (Priority A)
- Responsibility: request ID middleware, structured JSON logging with redaction, Django checks for required settings, `/healthz` and `/readyz` endpoints, slow-query logging, error reporting hook.
- Owns: no business tables. Reads: database and Redis health only. Never modifies: business data.
- Interface: middleware, health views, `observability.metrics` counters. Events: none. Dependencies: core.
- Security: health endpoints return no configuration details; logs redact secrets. Priority: A.

**media — Media Library** (Priority A)
- Responsibility: asset records, variant generation, alt text per language, rights and licensing, usage references, storage backend abstraction, upload validation.
- Owns: `MediaAsset`, `MediaVariant`, `MediaUsage`. Reads: identity (uploader), audit target. Never modifies: content modules using the asset (usage rows are written by the media service on behalf of the caller).
- Interface: `media.services.store_upload(file, owner_module, rights)`, `media.queries.url(asset, variant, signed=False)`, `media.services.attach_usage(asset_id, module, object_type, object_id, field)`, `media.services.detach_usage(...)`.
- Events: produces `media.asset.ready`, `media.asset.rejected`. Consumes: `*` content delete events for orphan cleanup only. Dependencies: core, audit.
- Security: private assets served only by signed URL; MIME validation; SVG restricted; deletion blocked when usage exists. Priority: A.

### 6.2 Identity and customer modules (L1)

**identity — Identity and Accounts** (Priority A)
- Responsibility: custom user model, authentication, password policy, sessions, TOTP MFA for staff and owner, role and capability model, login throttling.
- Owns: `User`, `Role`, `UserRole`, `MFADevice`, `RecoveryCode`, `LoginAttempt`. Reads: audit. Never modifies: customer or business data.
- Interface: `identity.services.has_capability(user, capability)`, `identity.services.require_mfa(user)`, `identity.services.reauthenticate(request, password)`, `identity.queries.owner_user_id()`.
- Events: produces `identity.user.registered`, `identity.user.deactivated`, `identity.role.changed`. Consumes: none. Dependencies: core, audit, jobs.
- Security: passwords validated; MFA enforced for `/admin/` and `/dashboard/`; sessions invalidated on password change; role changes audited. Priority: A.

**customers — Customer Profiles** (Priority A)
- Responsibility: customer profile, contact fields, addresses, language preference, default address; owner review of customer data for support.
- Owns: `CustomerProfile`, `Address`. Reads: identity, media (avatar if added). Never modifies: identity, orders, aquariums.
- Interface: `customers.queries.profile(user)`, `customers.queries.addresses(user)`, `customers.services.upsert_profile(...)`. Events: produces `customer.profile.updated`. Consumes: `identity.user.registered` (creates profile). Dependencies: core, audit, identity, media.
- Security: profile queries always filter by the requesting user; staff access requires support or order capability and is audited. Priority: A.

### 6.3 Commerce domain modules (L2)

**catalog — Catalog and Product Attributes** (Priority A)
- Responsibility: categories (parent/child, ordering, activation, localization), products, product types, typed attributes and options, product images, related products, care summary text, catalog filtering and search. It does not own shipping classification (owned by `shipping`, section 5.3) and stores species reference as an opaque UUID (no FK, no import of `species`).
- Owns: `Category`, `CategoryTranslation`, `Product`, `ProductTranslation`, `ProductType`, `AttributeDefinition`, `AttributeDefinitionTranslation`, `AttributeOption`, `AttributeOptionTranslation`, `ProductAttributeValue`, `ProductAttributeChoice`, `ProductImage`, `RelatedProduct`.
- Reads: media (assets), identity (who changed). Never modifies: inventory quantities, prices history of orders, media assets, SEO metadata, shipping classification, species profiles.
- Interface: `catalog.queries.product(slug, language)`, `catalog.queries.list_products(filters, language)`, `catalog.queries.price_snapshot(product)` (used by cart/orders to freeze price), `catalog.services.publish/unpublish`, `catalog.services.set_price` (audited).
- Events: produces `catalog.product.published`, `catalog.product.updated`, `catalog.product.unpublished`, `catalog.price.changed`. Consumes: `media.asset.ready` (image status), `inventory.stock_changed` (optional availability cache invalidation). Dependencies: core, audit, jobs, media, identity.
- Security: price changes audited with old and new value; only catalog permission can edit. Priority: A.

**inventory — Inventory and Live-Animal Ledger** (Priority A)
- Responsibility: homogeneous readiness-class stock pools (batch) and stock units (individual), physical `on_hand` and `reserved` per pool, computed availability, one exclusive unit state, append-only stock movements with formal bucket equations, reservation groups per checkout submission and reservation rows per order-line allocation, expiry coordinated with unresolved payments, goods intake, reclassification between readiness pools, manual adjustments, mortality, loss, returns, reconciliation. Single source of truth for sellability. Does not own or read shipping classes or shipping rules.
- Owns: `InventoryItem`, `StockPool`, `StockUnit`, `StockMovement`, `StockReservationGroup`, `StockReservation`, `StockReconciliation`, `InventoryShortfall`. Readiness is `StockPool.readiness_class` and `StockUnit.state`, with movement history.
- Reads: catalog (product existence by UUID), payments (payment state for expiry decision via `payments.queries.order_payment_state`), audit, identity. Never modifies: catalog products, orders, livestock biology records, ledger accounting. Stores `order_ref`/`order_line_ref` as opaque UUIDs and `batch_ref` as an opaque UUID, not foreign keys.
- Interface: `inventory.services.intake(...)`, `reserve(lines, submission_key, order_ref, ttl)`, `commit_reservation(order_ref)`, `release_reservation(order_ref, reason)`, `expire_due_reservations()`, `reclassify(from_pool, to_pool, quantity, reason, actor)`, `adjust(item_id, delta, reason, actor)`, `record_mortality(...)`, `queries.availability(product_ids)`, `queries.reservations_for_order(order_ref)`.
- Events: produces `inventory.reservation_group_created`, `inventory.reservation_expired`, `inventory.sale_committed`, `inventory.movement_posted`, `inventory.mortality_recorded`, `inventory.stock_low`. Consumes: none (scheduled expiry job calls the service). Dependencies: core, audit, jobs, catalog, identity.
- Security: every adjustment requires inventory capability plus reason; audited; constraints prevent negative stock. Priority: A.

**orders — Orders** (Priority A)
- Responsibility: order aggregate and status lifecycle, order lines with frozen price and product snapshot, totals snapshot, status history, cancellation, notes, tracking references, customer-facing order queries.
- Owns: `Order`, `OrderLine`, `OrderStatusHistory`, `OrderNote`. Reads: catalog (snapshot at creation), customers (address snapshot passed in), identity. Never modifies: inventory, payments, shipping, accounting.
- Interface: `orders.services.create_order(checkout_payload)` (atomic, called by checkout), `mark_paid(order_id, payment_ref)`, `mark_fulfilment_status(...)`, `cancel(order_id, actor, reason)`, `queries.order_for_customer(order_id, user_id)`.
- Events: produces `order.created`, `order.paid`, `order.cancelled`, `order.refunded_partial`, `order.refunded_full`, `order.fulfilment_updated`. Consumes: `payment.captured` handled via service call in the same transaction by payments; `shipment.status_changed` updates fulfilment status. Dependencies: core, audit, jobs, catalog, identity.
- Security: customer queries filter by user ID; manual status changes audited. Money on order lines is frozen and never recalculated from catalog. Priority: A.

**payments — Payments** (Priority A)
- Responsibility: gateway adapters, provider configuration (enable/disable), payment intents, attempts, callbacks, server-to-server verification, safe retry blocking while an attempt is unresolved, referral verification for `NOK`, reconciliation issues, refunds, provider fee records.
- Owns: `PaymentProvider`, `PaymentIntent`, `PaymentAttempt`, `Refund`, `PaymentReconciliationIssue`, `ProviderCallbackLog`. Reads: orders (service calls), jobs (outbox). Never modifies: inventory, accounting directly, order prices (uses order total).
- Interface: `payments.services.initiate(order, amount_rial, provider_code)`, `handle_callback(provider, intent_public_id, payload)`, `reconcile_pending()`, `refund(transaction_id, amount_rial, reason, actor)`, `queries.status_for_order(order_id)`, `queries.order_payment_state(order_ref)`.
- Events: produces `payment.initiated`, `payment.captured`, `payment.failed`, `payment.unknown`, `payment.amount_mismatch`, `payment.reversed`, `refund.completed`, `payments.provider.toggled`. Consumes: none. Dependencies: core, audit, jobs, identity, orders.
- Security: secrets encrypted; callback verified server-to-server; amount match required; idempotency keys; no new attempt while unresolved; capture recorded before fulfilment; provider toggle audited. See [ADR-011](ADRs/ADR-011-payment-boundaries.md). Priority: A.

**promotions — Discounts and Promotions** (Priority A)
- Responsibility: discount rules (percentage, fixed, free shipping), coupons with usage limits and expiry, campaigns with translations and scheduling, redemption tracking tied to orders.
- Owns: `DiscountRule`, `Coupon`, `CouponRedemption`, `Campaign`, `CampaignTranslation`. Reads: catalog (eligibility), identity. Never modifies: orders or prices; it returns computed discounts to checkout.
- Interface: `promotions.services.quote(cart_lines, customer, code)`, `redeem(code, order_id)` (idempotent), `release(code, order_id)` on cancel.
- Events: produces `promotion.redeemed`. Consumes: `order.cancelled` (releases redemption). Dependencies: core, audit, catalog.
- Security: coupon guessing prevented by rate limits and length; redemption limit enforced under row lock. Priority: A.

**shipping — Shipping and Fulfilment** (Priority A)
- Responsibility: product shipping classification (the class list and each product's assignment), shipping methods, zones, eligibility rules (shipping class, category, weight, dimensions, readiness), delivery days and times, seasonal restrictions, priority, free-shipping thresholds, packaging requirements, Shipping Compatibility Matrix, package splitting, shipment records and tracking, pickup and courier methods.
- Owns: `ProductShippingClass`, `ProductShippingAssignment`, `ShippingMethod`, `ShippingZone`, `ShippingRule`, `ShippingMatrixEntry`, `PackagePlan` (computed), `Shipment`, `ShipmentItem`, `ShipmentStatusHistory`. Reads: catalog (product references and published state), orders (status and address snapshot), customers (address), inventory (readiness at packing). Never modifies: catalog products, orders totals (quotes are returned to checkout), inventory (packing requires readiness check only).
- Interface: `shipping.services.quote(lines, address, language)`, `plan_packages(lines, address)` (compatibility matrix), `create_shipments(order, chosen_methods)` (idempotent, called after payment), `update_tracking(shipment_id, ...)`, `queries.methods_for(address)`.
- Events: produces `shipment.created`, `shipment.status_changed`, `shipment.delivered`, `shipping.cost_recorded`. Consumes: `order.paid` (via checkout call and outbox idempotency). Dependencies: core, audit, catalog, orders, customers.
- Security: tracking updates require shipping or order capability; addresses read per role. Priority: A.

### 6.4 Livestock, breeding, and content domain modules (L2)

**livestock — Livestock and Product Passport** (Priority B)
- Responsibility: livestock batches (origin record, entry date, species, variety, color, grade, supplier reference stored privately), health observations, holding water parameters, individual animal identity and photo links, readiness requests to inventory, Product Passport assembly for public display.
- Owns: `LivestockBatch`, `IndividualAnimal`, `HealthObservation`, `HoldingParameterLog`, `PassportPublication`. Reads: species (profile), inventory (stock queries and service calls), media, catalog (product refs). Never modifies: inventory quantities or movements; it requests readiness changes through `inventory.services.set_readiness`.
- Interface: `livestock.services.create_batch(...)` (then calls inventory intake), `request_readiness(item, state)`, `public_passport(batch_or_unit_id, language)`.
- Events: produces `livestock.batch.created`, `livestock.readiness.requested`. Consumes: `inventory.mortality_recorded` (links death to batch loss). Dependencies: core, audit, media, inventory, catalog, species.
- Security: supplier and breeder identity are internal fields and never included in passport queries; passport uses an explicit public projection. Priority: B.

**breeding — Breeding Management** (Priority B)
- Responsibility: colonies, parent identification, breeding cycles, breeding batches, source records, entry dates, color and grade, population estimates, mortality tracking per cycle, raising costs, water parameters, sales readiness.
- Owns: `Colony`, `ParentLink`, `BreedingCycle`, `BreedingBatch`, `SourceRecord`, `PopulationEstimate`, `BreedingCost`, `WaterParameterLog`, `MortalityRecord`. Reads: species, inventory (intake service), identity. Never modifies: inventory stock records directly; a saleable batch creates one `StockPool` through the inventory intake service and stores the returned ID.
- Interface: `breeding.services.create_cycle`, `record_estimate`, `record_cost`, `mark_sale_ready(batch_id, quantity)`.
- Events: produces `breeding.batch.created`, `breeding.cost_recorded`, `breeding.batch.sale_ready`. Consumes: none. Dependencies: core, audit, inventory, species.
- Security: breeding data is business-internal; never public unless surfaced via passport projection. Priority: B.

**species — Species Profiles** (Priority B)
- Responsibility: single reusable source of biological facts: scientific name, common names, taxonomy, temperature and water parameter ranges (pH, GH, KH, TDS), diet, behavior traits, care requirements, breeding requirements, compatibility traits, warnings, references. Localized.
- Owns: `SpeciesProfile`, `SpeciesProfileTranslation`, `SpeciesParameterRange`, `SpeciesReference`, `SpeciesWarning`. Reads: media. Never modifies: catalog attributes, rules, articles.
- Interface: `species.queries.get_profile(species_id)`, `species.queries.list_profiles(language)`, `species.queries.parameters(species_id)`.
- Events: produces `species.profile.published`, `species.profile.updated`. Consumes: none. Dependencies: core, audit, media.
- Security: only scientific-review-capable roles can publish; references shown to public. Priority: B.

**knowledge — Knowledge Center** (Priority B)
- Responsibility: structured articles by domain (Betta, Caridina, Neocaridina, water parameters, nutrition, diseases, breeding, substrates, plants, compatibility, setup, mistakes), sources, review metadata, revisions, localized content, publication workflow.
- Owns: `KnowledgeDomain`, `KnowledgeArticle`, `KnowledgeArticleTranslation`, `ArticleRevision`, `ArticleSource`, `ReviewRecord`. Reads: species (links), media. Never modifies: species profile facts (article references them by link and ID).
- Interface: `knowledge.queries.published_articles(language)`, `knowledge.queries.article(slug, language)`, `knowledge.services.submit_for_review`, `approve`, `publish`, `unpublish`.
- Events: produces `knowledge.article.published`, `knowledge.article.unpublished`, `knowledge.article.updated`. Consumes: none. Dependencies: core, audit, media, species.
- Security: publication requires content permission; approval recorded; unpublished content never publicly visible or indexed. Priority: B.

### 6.5 Experience and orchestration modules (L3)

**cart — Cart** (Priority A)
- Responsibility: persistent cart for guests (session-keyed) and customers, cart lines with product reference and quantity, merge of guest cart on login, availability display, price revalidation at view and checkout time.
- Owns: `Cart`, `CartLine`. Reads: catalog (product and price query), inventory (availability query). Never modifies: inventory reservations, orders, prices.
- Interface: `cart.services.add_line`, `update_line`, `remove_line`, `merge_on_login(session_key, user)`, `queries.get_cart(request)`.
- Events: produces `cart.updated`. Consumes: none. Dependencies: core, catalog, inventory.
- Security: guest carts are keyed by a random session key; customer carts only by user ID; no cart data by guessable ID. Priority: A.

**checkout — Checkout Orchestration** (Priority A)
- Responsibility: coordinates order submission: validates authenticated user, validates address, re-prices lines, reserves inventory, quotes shipping and packages, applies promotions, creates order and payment intent, starts payment. No business rules of its own; all rules live in owning modules.
- Owns: `CheckoutSession` (address snapshot, selected method per package, coupon code, totals snapshot, idempotency key, status). Reads: cart, catalog, customers, inventory, shipping, promotions, orders, payments. Never modifies: other modules directly; it calls their services inside one transaction.
- Interface: `checkout.services.prepare(user, cart)`, `submit(user, session_id, idempotency_key)`, `handle_payment_result(...)`.
- Events: produces `checkout.completed` (after order and intent exist), `checkout.failed`. Consumes: `inventory.reservation_expired` (closes stale checkout session). Dependencies: cart, catalog, inventory, promotions, shipping, orders, payments, customers, core, audit.
- Security: idempotency key unique per session; only authenticated users; CSRF required; totals computed server-side only. Priority: A.

**reviews — Reviews and Wishlist** (Priority A)
- Responsibility: product reviews with moderation, optional purchase verification, wishlist (per customer or guest session).
- Owns: `Review`, `ReviewModerationLog`, `Wishlist`, `WishlistItem`. Reads: catalog, orders (purchase check query), identity, media. Never modifies: catalog ratings cache is updated via signal by catalog reading review aggregate query.
- Interface: `reviews.services.submit`, `moderate`, `queries.approved_for_product(product_id)`, `wishlist.toggle`.
- Events: produces `review.submitted`, `review.approved`, `review.rejected`. Consumes: `order.paid` (enables verified-purchase badge, optional). Dependencies: core, audit, catalog, orders, media, identity.
- Security: moderation required before public display; moderation audited; one review per customer per product constraint. Priority: A.

**cms — CMS and Structured Page Builder** (Priority A)
- Responsibility: static/content pages with translations, structured page composition using typed blocks (hero, categories, featured products, new products, banners, species sections, seller introduction, reviews, knowledge articles, newsletter, contact), block order, visibility, and per-block validated configuration. No arbitrary HTML, JS, or CSS.
- Owns: `Page`, `PageTranslation`, `PageBlock`, `BlockTypeConfig`, `Menu`, `MenuItem`, `MenuItemTranslation`. Reads: catalog, knowledge, species, reviews, media through their query services when rendering blocks. Never modifies: referenced content.
- Interface: `cms.queries.render_page(slug, language)` returns a resolved block list; `cms.services.save_layout`. Block renderers are templates registered by block type. Each block config is validated by a schema (typed fields, allowlisted references).
- Events: produces `cms.page.published`, `cms.page.unpublished`. Consumes: `media.asset.ready`. Dependencies: core, audit, media, catalog, knowledge.
- Security: block config is data, never executed; links validated (`http`, `https`, internal relative only); raw HTML block does not exist by design. Priority: A.

**seo — SEO Core, Organic Growth Intelligence, SEO Assistant** (Priority A core; growth Priority B)
- Responsibility: SEO metadata per entity and language, sitemaps by language and segment, robots rules, canonical calculation, redirect rules and slug redirect history, structured data (JSON-LD), breadcrumbs, internal link graph, duplicate URL detection, indexability checks, broken link checks, 404/410 monitoring, technical SEO audit, Google Search Console connection and metrics (optional), deterministic opportunity detection, AI-generated SEO suggestions with approval workflow.
- Owns: `SeoMetadata`, `SeoRedirect`, `SitemapSnapshot`, `SeoAuditFinding`, `LinkCheckResult`, `SearchConsoleConnection`, `SearchConsoleMetric`, `SeoSuggestion`, `SeoIssue`. Reads: catalog, knowledge, cms, species (published content, slugs, titles). Never modifies: content modules; applying an approved suggestion calls the content module's own service and records the approval.
- Interface: `seo.queries.metadata(object_type, object_id, language)`, `seo.services.set_metadata`, `add_redirect`, `run_audit()`, `gsc.sync()`, `suggestions.generate(...)`, `suggestions.accept(id, approver)`.
- Events: produces `seo.metadata.changed`, `seo.redirect.created`, `seo.issue.detected`. Consumes: `catalog.product.published/unpublished`, `knowledge.article.*`, `cms.page.*`, `species.profile.*` (invalidate sitemap and link graph). Dependencies: core, audit, media, jobs, catalog, knowledge, cms, species.
- Security: slug and canonical changes require approval and create redirects; GSC credentials encrypted; AI suggestions never write directly. Priority: A (core), B (growth and assistant).

**notifications — Notifications** (Priority A)
- Responsibility: message templates per language and channel (email, SMS, in-app), delivery through provider adapters, delivery log, opt-out handling for non-transactional messages.
- Owns: `NotificationTemplate`, `NotificationLog`, `SubscriptionPreference`. Reads: customers (contact query), identity. Never modifies: orders or payments (messages contain snapshots passed in event payloads).
- Interface: `notifications.services.send(template_code, recipient, context, channel)`, provider adapter interface. Events: produces `notification.sent`, `notification.failed`. Consumes: `order.created`, `order.paid`, `payment.captured`, `shipment.status_changed`, `shipment.delivered`, `refund.completed`, `inventory.stock_low`, `identity.user.registered`. Dependencies: core, jobs, customers.
- Security: no secrets in templates; provider credentials in environment or encrypted; sensitive order data minimized in messages. Priority: A.

**support — Customer Support and DOA Claims** (Priority B)
- Responsibility: support tickets and messages, DOA claim intake with evidence uploads, claim states, linkage to shipment items, claim approval triggering inventory loss and accounting events per owner policy (ODD-03).
- Owns: `SupportTicket`, `TicketMessage`, `DoaClaim`, `DoaEvidence`, `ClaimDecision`. Reads: orders, shipping, customers, media, inventory (read; loss through inventory service). Never modifies: orders or ledger directly.
- Interface: `support.services.open_ticket`, `add_message`, `open_doa_claim(shipment_item, evidence)`, `decide_claim(claim_id, decision, actor)`.
- Events: produces `doa.claim.opened`, `doa.claim.decided`, `support.ticket.updated`. Consumes: `shipment.delivered` (claim window start, if configured). Dependencies: core, audit, orders, shipping, inventory, media, customers.
- Security: evidence is private media; customer sees only own tickets and claims. Priority: B.

**compatibility — Compatibility Engine** (Priority B)
- Responsibility: deterministic rules-based compatibility evaluation with versioned rule sets and evidence.
- Owns: `RuleSet`, `CompatibilityRule`, `RuleSource`, `CompatibilityEvaluation` (stored results). Reads: species (profile parameters). Never modifies: species data, plans.
- Interface: `compatibility.services.evaluate(input) -> CompatibilityResult`, `publish_rule_set(version)`. Events: produces `compatibility.ruleset.published`. Consumes: none. Dependencies: core, audit, species.
- Security: rule conditions are declarative and validated; no code execution; publishing requires review capability (ADR-019). Priority: B.

**aquariums — Customer Aquarium Profiles and Aquarium Planner** (Priority B)
- Responsibility: customer-saved aquarium profiles and planner: dimensions, volume, substrate, plants, species and counts, equipment, water parameters; saved plans and snapshots; recommendation calls to compatibility and species queries; care task suggestions.
- Owns: `AquariumProfile`, `AquariumSpeciesItem`, `AquariumEquipmentItem`, `AquariumParameterLog`, `AquariumPlanSnapshot`. Reads: species, compatibility (service call with plain values), customers, catalog (product links), media. Never modifies: compatibility rules or other customers' data.
- Interface: `aquariums.services.create_profile`, `update`, `evaluate(profile_id)` (calls compatibility), `queries.profiles_for_user(user_id)`, `profile_for_user(profile_id, user_id)`.
- Events: produces `aquarium.profile.updated`, `aquarium.plan.created`. Consumes: none. Dependencies: core, audit, species, compatibility, customers, catalog, media.
- Security: every query filters by user ID; staff do not browse customer aquariums by default (support needs explicit access and audit). Priority: B.

**assistant — AI Gateway, Conversations, RAG** (Priority B)
- Responsibility: one AI gateway (OpenAI-compatible), four permission-controlled workflows (Aquatic Expert, Shopping Assistant, Aquarium Advisor, Order Assistant), conversation persistence, guest allowance and handoff to account, provider configuration with encrypted secrets, rate limits and quotas, retrieval-augmented context with citations, safety and audit metadata.
- Owns: `AIProviderConfig`, `Conversation`, `Message`, `GuestConversation`, `UsageRecord`, `KnowledgeChunk`, `AssistantFeedback`, `CircuitBreakerState`. Reads: catalog, species, knowledge, seo (public URLs), orders (own user), aquariums (own user). Never modifies: any commerce, accounting, or settings data; AI has no write services into other modules.
- Interface: `assistant.services.chat(actor, workflow, message, conversation_id)`, `guest_chat(...)`, `claim_guest_conversation(token, user)`, `admin config services`, `retrieval.search(query, actor_scope)`. Events: produces `assistant.conversation.started`, `assistant.message.recorded` (audit-safe metadata), `assistant.provider.failed`. Consumes: content publish/unpublish events (index update and removal). Dependencies: core, audit, jobs, media, catalog, species, knowledge, orders, aquariums, customers.
- Security: retrieval filters in SQL by visibility and owner; no secrets or private ledger in scope; encrypted API key; hard timeouts. See [ADR-014](ADRs/ADR-014-ai-provider-secrets.md), [ADR-015](ADRs/ADR-015-rag-permission-retrieval.md). Priority: B.

### 6.6 Finance and reporting modules (L4)

**accounting — Business Accounting** (Priority B)
- Responsibility: chart of accounts, journal entries, postings from business events, expenses, supplier invoices, settlements, gateway fees, AP/AR, COGS, inventory valuation, mortality and breeding cost postings, reconciliation checks, unusual activity alerts, period close snapshots.
- Owns: `Account`, `LedgerConfig`, `JournalEntry`, `JournalLine`, `Expense`, `SupplierInvoice`, `PaymentSettlement`, `AccountingReconciliationIssue`, `PeriodSnapshot`, `AlertRule`, `Alert`. Reads: events and read-only references; catalog cost refs via inventory events. Never modifies: orders, payments, inventory.
- Interface: `accounting.services.post_entry(...)`, `post_event(event)`, `reverse_entry(entry_id, reason, actor, date)`, `record_expense`, `record_settlement`, `queries.trial_balance`, `profit_and_loss`, `cash_flow`, `batch_profitability`.
- Events: produces `accounting.entry_posted`, `accounting.reconciliation_issue`, `accounting.alert_raised`. Consumes canonical events only: `payment.captured`, `payment.fee_recorded`, `refund.completed`, `settlement.recorded`, `shipment.delivered`, `order.completed`, `inventory.mortality_recorded`, `breeding.cost_recorded`, `doa.claim.decided`. (`order.delivered` is not a canonical event.) Dependencies: core, audit, jobs, catalog.
- Security: append-only journals; reversal only; runtime role has INSERT/SELECT on journal tables; deferred constraint triggers enforce balance, line count, currency consistency, and reversal equality; functional currency enforced by a BEFORE INSERT trigger reading `LedgerConfig`; accounting capability separate from order and inventory roles; no AI write access. Priority: B.

**reporting — Reporting and Business Intelligence** (Priority B)
- Responsibility: read models and aggregates for dashboards and reports: sales, margin, stock value, capital tied up, breeding cost, growth metrics; Excel and PDF export; saved custom reports; forecasting and scenario analysis on deterministic inputs.
- Owns: `ReportSnapshot`, `SavedReport`, `DashboardWidgetConfig`. Reads: read services from accounting, orders, payments, inventory, shipping, breeding, catalog. Never modifies: any source module.
- Interface: `reporting.queries.dashboard(role, filters)`, `reporting.services.build_report(definition)`, `export_xlsx`, `export_pdf`, `scenario(inputs)`.
- Events: produces `report.generated`. Consumes: `accounting.entry_posted`, `order.paid` (refresh materialized snapshots). Dependencies: core, audit, accounting, orders, payments, inventory, shipping, breeding, catalog.
- Security: dashboard data filtered by role capability; exports logged. Priority: B.

**private_ledger — Owner Private Ledger** (Priority B; isolation architecture is fixed now)
- Responsibility: personal accounts, transactions, investments, withdrawals, assets, liabilities, valuations, private reports. Owner only.
- Owns (separate database `aip_private`): `PersonalAccount`, `PersonalTransaction`, `Holding`, `Liability`, `Valuation`, `PrivateReportSnapshot`, `PrivateAttachment`. Reads: identity owner UUID only. Never modifies: business data, and no business module may read it.
- Interface: owner-only internal services and views under `/owner/ledger/`. Events: none across databases (internal audit only). Dependencies: core, audit, identity (owner check).
- Security: separate database, separate DB role, owner flag + `private_ledger.access` + TOTP MFA + re-authentication, excluded from AI, search, demo data, exports, and general staff permissions (ADR-013). In Stage 1 only the `web` process holds the private DB credential; `worker` and `scheduler` do not. Priority: B.

### 6.7 Presentation module (L5)

**admin_console — Custom Administration** (Priority A)
- Responsibility: the custom business dashboard: role-scoped navigation, list/detail/edit screens for products, categories, prices, inventory, orders, customers, reviews, media, pages, SEO, payments, shipping, campaigns, reports, AI configuration, knowledge content, accounting; capability checks on every view; confirmation and reason prompts for sensitive actions.
- Owns: `AdminPreference` only. Reads and writes through each module's services and queries; contains no domain logic of its own.
- Interface: Django views and URL namespace `/dashboard/`. Events: none of its own (services emit events). Dependencies: all modules through their public interfaces.
- Security: every view applies `identity.services.has_capability`; MFA required; owner-only routes for settings, AI config, roles, and private ledger link. Django Admin remains available for system-level operations under owner/administrator with MFA. Priority: A.

---

## 7. Data ownership, consistency, and transaction boundaries

### 7.1 Entity ownership table

| Entity group | Owner module | Writers | Readers |
| --- | --- | --- | --- |
| User, Role, MFA device | identity | identity | all modules (user id, capability check) |
| CustomerProfile, Address | customers | customers | checkout, orders (snapshot), support, assistant (language) |
| Category, Product, ProductTranslation, Attributes | catalog | catalog | cart, checkout, orders (snapshot), cms, seo, assistant, reviews, shipping (product refs), inventory (product refs) |
| InventoryItem, StockPool, StockUnit, StockMovement, StockReservation, Readiness | inventory | inventory only | catalog (availability), cart, checkout, shipping, livestock (service calls), support, accounting (events), reporting |
| LivestockBatch, IndividualAnimal, Passport | livestock | livestock | admin, reporting, support (read) |
| Colony, BreedingCycle, BreedingBatch, costs | breeding | breeding | reporting, accounting (events) |
| Order, OrderLine, OrderStatusHistory | orders | orders only (via services) | checkout, payments, shipping, support, reviews, reporting, assistant (own) |
| PaymentProvider, PaymentIntent, PaymentAttempt, Refund | payments | payments | orders (service), accounting (events), reporting, admin |
| ProductShippingClass, ProductShippingAssignment, ShippingMethod, Rule, Zone, Shipment, ShipmentItem | shipping | shipping | checkout (quote and class snapshot), orders (read status), support, reporting; catalog has no field |
| DiscountRule, Coupon, Redemption, Campaign | promotions | promotions | checkout |
| Cart, CartLine | cart | cart | checkout |
| CheckoutSession | checkout | checkout | none (internal) |
| Review, Wishlist | reviews | reviews | catalog, cms |
| Page, PageBlock, Menu | cms | cms | seo, rendering |
| MediaAsset, MediaVariant, MediaUsage | media | media | all content modules (read URL) |
| SpeciesProfile, ranges, references | species | species | catalog, livestock, compatibility, knowledge, assistant, aquariums |
| KnowledgeArticle, revisions, sources | knowledge | knowledge | seo, cms, assistant |
| CompatibilityRule, RuleSet, Evaluation | compatibility | compatibility | aquariums, assistant (read), admin |
| AquariumProfile, items, plans | aquariums | aquariums | assistant (own), none else |
| Conversation, Message, KnowledgeChunk, AIProviderConfig | assistant | assistant | owner admin only (config, no other module) |
| SeoMetadata, Redirect, AuditFinding, GSC data, Suggestion | seo | seo | render layer, admin |
| JournalEntry, JournalLine, Account, Expense | accounting | accounting only | reporting, admin |
| ReportSnapshot, SavedReport | reporting | reporting | admin |
| PersonalAccount, PersonalTransaction, Holding, Liability | private_ledger (separate DB) | private_ledger only | owner only |
| AuditEvent | audit | audit only (append) | owner, administrator |
| OutboxEvent, ProcessedEvent, DeadLetter | jobs | jobs (append by any producer through `publish`) | worker, admin |
| PlatformSetting, FeatureFlag | core | core | all modules |

Rule: if a module needs to change data it does not own, it calls the owner's application service. Direct ORM writes to another module's tables are a defect caught in review and by an import check.

### 7.2 When consistency is strong and when it is eventual

**Mandatory strong consistency (one short database transaction):**
- Stock reservation and order creation (checkout): the reservation group, all reservation rows for the cart, order rows, and checkout session state commit together or not at all. No provider HTTP call runs in this transaction. The submission key is the idempotency key for the whole group.
- Payment capture fact (step 3a): after the provider verify call returns outside any transaction, verified capture, attempt `verified`, intent `authorized`, and the `payment.captured` outbox row commit together in a short transaction. This transaction has no dependency on stock and cannot be rolled back by inventory failure.
- Payment fulfilment (step 3b): a separate short transaction calls `orders.mark_paid` and `inventory.commit_reservation`. If the reservation is expired/released or stock is unavailable, the order becomes `NEEDS_STOCK_RESOLUTION` (no negative stock) and the payment fact from step 3a remains. Revenue recognition is a separate accounting event per ODD-23.
- Refund recording and its order/ledger reversal references.
- Coupon redemption limits (row lock on coupon plus unique redemption per order).
- Inventory movements and bucket quantities always change together; bucket sums stay within `on_hand`.
- Journal posting: entry and all lines commit together; a deferred constraint trigger rejects any unbalanced or orphan entry at commit; posted entries are never updated or deleted (corrections are new reversal entries).
- Role and permission changes and their audit rows.

**Acceptable eventual consistency (outbox-driven, monitored lag):**
- Notifications.
- Accounting journal postings from business events (bounded by outbox lag; reconciliation job checks for gaps).
- Search and AI retrieval index updates and removals.
- Sitemap regeneration, internal link graph, SEO audits.
- Reporting snapshots.
- Media variant generation.

Nothing customer-visible on the payment path is eventual: the payment result page reads committed state.

### 7.3 Concurrency mechanisms used

| Mechanism | Where used |
| --- | --- |
| `transaction.atomic()` | Checkout submit, short claim/3a/3b persist transactions around payment provider calls, inventory reserve/commit/release/reclassify, refund, coupon redemption, ledger posting |
| `SELECT ... FOR UPDATE` | Global lock order in section 7.5: PaymentIntent → PaymentAttempt → Order → OrderLine → Coupon → StockReservationGroup → StockReservation → StockPool/StockUnit |
| `FOR UPDATE SKIP LOCKED` | Expiry and reconciliation workers scanning due rows |
| Deferred constraint trigger | `accounting_journalline` balance and at-least-two-lines check at COMMIT; journal table UPDATE/DELETE blocked by role and trigger |
| No lock during external I/O | Payment provider request and verify calls run outside any transaction and hold no row locks; explicit connect/read timeouts; timeouts recorded as `unknown` |
| No Redis locks | PostgreSQL row locks and constraints are the concurrency mechanism; Redis is not a safety control |
| Unique constraints | SKU, slug per language, per-entity translation, `StockMovement.idempotency_key`, `StockReservationGroup.submission_key`, `StockReservation (group_id, order_line_ref, pool_id/unit_id)`, `(provider, provider_reference)`, `(source_type, source_id, external_key)` on journal entries, `(event_id, handler_name)` in `ProcessedEvent`, `(user, product)` review, `ProductAttributeValue (id, definition_id)`, `(product_id, definition_id)` |
| CHECK constraints | Non-negative stock quantities, `reserved <= on_hand`, `reserved = 0` for non-saleable readiness classes, debit/credit non-negative, one side zero per journal line, typed attribute value |
| Conditional unique indexes | At most one active reservation per `(order_line_ref, pool_id/unit_id)`; at most one reversal per original journal entry; one active payment intent per order |
| Optimistic version field | Editable content records (prevent silent lost updates on concurrent edits) |
| Database-backed outbox | All asynchronous business events |

### 7.4 Background execution guarantees

- Each worker task is idempotent and checks a processing record (`ProcessedEvent` or unique business key).
- Celery `acks_late` with task visibility timeout is configured so a crashed worker task is redelivered.
- Retry policy: exponential backoff with jitter, maximum attempts per task type; after the limit the record moves to `DeadLetter` and raises an alert. No task silently drops.
- Scheduler jobs are safe to run concurrently or twice (e.g., expiry job uses conditional updates and expires only rows with `status=active AND expires_at <= now()`).
- Outbox rows are locked with `FOR UPDATE SKIP LOCKED` by the consumer so parallel workers do not race.
- A stuck outbox monitor alerts when the oldest unprocessed row is older than 60 seconds.
- Workers send notifications and run payment reconciliation; they never serve the customer-facing payment result page. The `web` process serves that page from committed database state.

### 7.5 Authoritative lock order and external-call boundary

All multi-row lock-acquiring operations acquire locks in this global order (ascending, skipping locks not needed):

1. `PaymentIntent`
2. `PaymentAttempt`
3. `Order`
4. `OrderLine`
5. `Coupon`
6. `StockReservationGroup`
7. `StockReservation`
8. `StockPool` / `StockUnit` (ordered by `inventory_item_id`, then pool/unit id)

Accounting posting acquires no row locks on existing rows: journal tables are INSERT/SELECT only, and the unique source-key index is the concurrency guard.

- Checkout submit follows the order for Coupon → StockReservationGroup → StockReservation → StockPool/StockUnit; order, intent, and attempt rows are inserted in the same transaction and inserts do not conflict with existing row locks.
- Payment initiation step 1 locks PaymentIntent → PaymentAttempt (and reads Order); the provider call runs after commit. Callback claim and step 3a lock PaymentIntent → PaymentAttempt. Fulfilment step 3b locks Order → StockReservationGroup → StockReservation → StockPool/StockUnit. Expiry locks PaymentIntent (if linked) → Order (if needed) → StockReservationGroup → StockReservation → StockPool/StockUnit. Cancellation follows the full order. Reconciliation apply locks PaymentIntent → PaymentAttempt, and its capture-confirmed fulfilment runs step 3b in a separate transaction.
- **External HTTP calls (payment, LLM, SMS, email, storage) never run inside a lock-holding transaction or while holding a row lock.** They run after the claim transaction commits and before the apply transaction starts.
- Violating the lock order is a defect caught in review and by concurrency tests with two lock sets in opposite orders.

---

## 8. Database design overview

- **Engine:** PostgreSQL 18. Two databases: `aip` (business) and `aip_private` (owner private ledger, separate role).
- **Migrations:** standard Django migrations per app. Cross-app foreign keys are allowed only for stable identity references (user ID) and are avoided between domain modules where possible; domain references use UUIDs plus validation in services to reduce migration coupling. Decision: externally visible aggregates (orders, payments, products, pages, species, batches, media, users) have bigint primary keys internally and a unique UUID `public_id` used in URLs and all cross-module opaque references (section 5.3).
- **Time:** store `created_at` and `updated_at` in UTC (`TIMESTAMPTZ`). Display converts to the configured timezone (Iran time default). Business day boundaries for reports use the configured timezone.
- **Money:** see section 8.1. All monetary columns store non-negative integer **Rial** with an explicit `currency_code = 'IRR'` column. No floats, no decimal money, no "minor unit" wording for IRR. Toman is a display denomination only (1 Toman = 10 Rial) applied by one shared formatter; no module divides by 10 on its own.

### 8.1 Money and currency representation (system-wide)

ODD-17 (store currency unit and display) and ODD-26 (functional/multi-currency) remain open business decisions. The architecture fixes one canonical representation and a safe initial boundary so modules cannot conflict while the decisions are open:

| Aspect | Canonical rule |
| --- | --- |
| ISO currency code | `IRR` (Iranian Rial) is the only ISO code in initial scope. `IRT` (Toman) is a denomination, not an ISO code: 1 Toman = 10 Rial |
| Stored amount | Non-negative integer count of Rial in every amount-bearing column; column names end in `_rial` (for example `price_amount_rial`, `sale_price_amount_rial`, `amount_rial`, `debit_amount`, `credit_amount`) |
| Explicit currency | Every amount-bearing table has `currency_code` (`CHAR(3)`, value `IRR` initially). A CHECK refuses null; the domain value is validated against the allowed set |
| Precision | Integer only. No float, no `Decimal` stored as money, no rounding in storage |
| Rounding | Rounding happens at most once at defined calculation points (line total, discount allocation, tax field) and is documented per formula. Prices and customer-facing amounts must be whole Toman (multiple of 10 Rial); validation rejects a non-multiple price at entry |
| Toman display | One formatter converts Rial → Toman by exact division by 10. If an accounting amount is not a multiple of 10, the formatter shows the exact value (one decimal Toman) or Rial with an explicit unit label; it never rounds silently. Display setting is owner-configurable (ODD-17) |
| Provider boundary | Adapter sends `currency: "IRR"` and integer Rial for request and verify under the initial boundary; the exact sent values are stored as `provider_amount`/`provider_currency`. Enabling `IRT` requires ODD-28 sandbox proof |
| Functional accounting | One functional currency for the ledger, stored on `LedgerConfig` and copied to every `JournalEntry`/`JournalLine` as `currency_code`; foreign-currency postings are rejected until ODD-26 decides multi-currency |
| Reporting/exports | Read the stored Rial integer and the explicit currency code; export headers state the unit; display formatter may show Toman with an explicit label |
| AI narration | AI never computes or converts amounts; it reads already-formatted strings or narrates deterministic query results with their explicit unit |

- **ODD-17 vs ODD-26 interface:** ODD-17 decides the owner's preferred display/storage unit confirmation; ODD-26 decides whether the ledger needs foreign currencies. Both use the canonical Rial representation above; neither is silently decided by the architecture.
- **No silent conversion anywhere:** product price → cart total → order snapshot → payment intent → provider request/verify → refund → journal entry all carry the same integer Rial amount and `IRR` code. Any conversion is explicit (stored rate/date for future FX; explicit factor 10 only in the display formatter or the gated provider boundary).
- **Soft delete:** not used as a default. Products and pages are archived with status; stock and financial records are never deleted. Customer personal data deletion is an open privacy policy question (related to ODD-10 and ODD-22) and would use anonymization, not deletion of financial records.
- **Full-text search:** PostgreSQL full-text search with language configuration plus `pg_trgm` for typo tolerance (ODD-21).
- **Indexing rules:** every FK is indexed; admin list filters have composite indexes; hot storefront queries have covered lookups; partial indexes for active rows (e.g., `WHERE status='active'`).
- **Data integrity:** constraints are added in the same migration as the column. No invariant depends only on application code. Composite foreign keys and deferred constraint triggers that Django does not model natively (attribute discriminator/option ownership, journal balancing) are added in the owning app's migration with `RunSQL`/`SeparateDatabaseAndState`, together with restricted grants for journal tables. A normal `CHECK` constraint never reads another table.
- **Cross-module references:** domain references that cross ownership use opaque IDs or snapshots; database foreign keys are used only inside a module or to stable identity IDs. Section 5.3 lists each reference and its mechanism.
- **Diagram:** [04-data-relationships.mmd](diagrams/04-data-relationships.mmd) shows the main relationships. Logical cross-module references are labeled as opaque/no FK.

---

## 9. Core business architecture and workflows

### 9.1 Catalog and product model

- **Categories** are a tree (`parent_id`), with `sort_order`, `is_active`, localized name and description, optional image, and SEO metadata via `seo`. Activation is per category and inherited for visibility checks.
- **Product** carries first-class fields: `sku` (unique), `product_type`, `category`, `price_amount`, `price_currency`, `sale_price_amount`, `sale_status` (draft, active, archived), `created_at`, `updated_at`. Display name, description, short description, care summary, and localized slug live in `ProductTranslation`. Specifications are typed attribute values (ADR-009).
- **Structured attribute handling (ADR-009):** `ProductType` defines the allowed attributes. Each `AttributeDefinition` has a data type, unit, validation bounds, filterable flag, and required flag, with `UNIQUE (id, data_type)` and `UNIQUE (id, product_type_id)`. `ProductAttributeValue` copies `data_type` and `product_type_id` into the value row and has `UNIQUE (id, definition_id)`. Four composite FKs enforce integrity: `(definition_id, data_type) -> AttributeDefinition(id, data_type)` ties the type; `(definition_id, product_type_id) -> AttributeDefinition(id, product_type_id)` and `(product_id, product_type_id) -> Product(id, product_type_id)` guarantee product-type applicability; `(definition_id, option_id) -> AttributeOption(definition_id, id)` guarantees option ownership for single-choice values. A **row-local CHECK** requires exactly the value column matching the copied type and forbids scalar values on multi-choice rows (a `CHECK` never reads another table). Multi-choice rows live in `ProductAttributeChoice` with composite FKs `(value_id, definition_id) -> ProductAttributeValue(id, definition_id)` and `(definition_id, option_id) -> AttributeOption(definition_id, id)`; one trigger (`catalog_assert_multi_choice_parent`) is the authoritative guard that a choice's parent value has `data_type = 'multi_choice'`. Choice options are rows with translations. Bounds (`min_value`/`max_value`), required-at-publish, and immutability of key/unit are validated by the catalog service on write because a row CHECK cannot read them; they are service rules, not database constraints. Filtering uses a query layer over indexed typed columns and option links; facet counts are cached per category and language. A definition's `data_type`, `product_type_id`, or a product's type cannot change while values exist; a type change is a new definition plus data migration.
- **Images:** ordered `ProductImage` rows referencing `media` assets with localized alt text in the media asset. A primary image is derived from sort order.
- **Related products:** explicit or rule-based (same category, same species) resolved at query time.
- **Care information:** summary text on the product translation plus an opaque `primary_species_ref` UUID (no FK, no import of `species`). Biological facts are never duplicated into product fields; the L5 product-page composition reads `species.queries` for the referenced profile and passes it to the template. If the profile is missing or unpublished, the care section shows a safe fallback.
- **Shipping classification:** owned by `shipping`, not `catalog`. `shipping` owns `ProductShippingClass` (for example live animal, aquarium, equipment, accessory, including whether live-animal shipping is required) and `ProductShippingAssignment(product_id, shipping_class_id)` keyed by catalog product ID. `catalog` has no shipping field and does not import `shipping`. Checkout copies the class code into the order-line snapshot as an opaque value; the shipping engine uses its own class data (section 9.6).
- **Price freezing:** cart and checkout always read current prices; at order creation, price and tax-relevant fields are copied to `OrderLine`. Later catalog price changes never alter existing orders.

### 9.2 Live-animal inventory

Models, bucket semantics, reservation granularity, and concurrency follow ADR-010. Operational summary:

- **Homogeneous readiness pools (Option A):** each `StockPool` has one `readiness_class` in `{ready_for_sale, ready_for_shipping, in_quarantine, acclimating, temporarily_unavailable, damaged}`. A mixed physical batch is several pools with the same opaque `batch_ref` (for example 100 animals = 60 ready, 25 acclimating, 10 quarantined, 5 damaged in four pools). Quarantined, temporarily unavailable, and damaged quantities are derived sums over pools, never stored columns. Moving animals between classes is a `reclassify` movement (source pool −q, destination pool +q, total `on_hand` unchanged). This prevents an animal from being both quarantined and available.
- **Stock buckets (formal, ADR-010 section 3):** per pool, stored `on_hand` and `reserved`; `available = on_hand - reserved` for `ready_for_sale`/`ready_for_shipping` pools and 0 otherwise. Checks: `on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`, and `reserved = 0` for non-saleable classes. `on_hand` is physical stock present; sold stock leaves `on_hand` through a `sale` movement. **`lost_total` is a cumulative historical counter** derived from movements `mortality`, `loss`, and `reconciliation_loss` — never a current bucket, never part of `on_hand`. Damage does not increment `lost_total`; the damaged animal stays as `on_hand` in a `damaged` pool until it dies or is destroyed, when a `mortality`/`loss` movement reduces `on_hand` and increments `lost_total` once. **Physical stock = sum of `on_hand` over all pools + present units; saleable stock (cart) = sum of `available` over `ready_for_sale` pools + units in state `available`.**
- **Batch pool (StockPool):** `id` bigint, `inventory_item_id`, `product_id` (product UUID, opaque), `batch_ref` (opaque UUID), `readiness_class`, `on_hand`, `reserved`, `unit_cost_rial`, location/notes.
- **Individual unit (StockUnit):** `id` bigint, `inventory_item_id`, `product_id` (UUID, opaque), unique `public_code`, `batch_ref` (opaque UUID), one exclusive `state` from `{quarantined, acclimating, unavailable, damaged, available, reserved, sold, lost}`, `shipping_ready_at` (nullable, set at packing inspection), photos.
- **Readiness/saleability:** only `ready_for_sale` pools and `state = 'available'` units are offered in cart. Sale commit requires `ready_for_sale` (or unit state `available`/`reserved`). Shipment packing requires `ready_for_shipping` (pool moved by `reclassify` after inspection) or a set `shipping_ready_at` for units.
- **Reservation granularity and idempotency:** one `StockReservationGroup` covers one checkout submission (`submission_key` UUID UNIQUE) and has `expires_at`, `expiry_deferred_until`, status. One `StockReservation` row is one allocation of one order line to one stock pool or unit, with `UNIQUE (group_id, order_line_ref, pool_id/unit_id)`. A single order line can consume more than one pool: checkout splits the quantity across pools in ascending pool ID order and creates one row per slice. Two lines for the same product each have their own `order_line_ref`. The whole cart reserves in one transaction: either every line is fully allocated or nothing is committed. `order_ref` and `order_line_ref` are opaque **UUID** values (Order and OrderLine public IDs); a retried submission returns the existing group and its committed allocations and never re-plans. Full-cart atomicity and group-level expiry make partial failure recoverable by safe retry.
- **Ledger operations (movement types and deltas, ADR-010 section 3):** `intake`, `reservation`, `reservation_release`, `reservation_expire`, `sale`, `mortality`, `loss`, `reclassify`, `reconciliation_gain`, `reconciliation_loss`, `manual_adjustment`, `customer_return`, `supplier_return`. Each writes a `StockMovement` with `quantity`, `on_hand_delta`, `reserved_delta`, from/to pool or state, reason, actor, reference, `idempotency_key`, and optional cost fields (`unit_cost_rial`, `cost_total_rial`). Every bucket/state change writes a movement in the same transaction; movements are never edited. Equations: `on_hand(pool) = SUM(on_hand_delta)`, `reserved(pool) = SUM(reserved_delta)`, `lost_total = SUM(quantity)` over loss kinds, `sold_total = SUM(quantity)` over `sale`. A customer return re-enters as `customer_return` into a quarantined/new pool without editing the original sale. A supplier return reduces `on_hand` and is not counted as loss.
- **Reservation expiry and unknown payment coordination (ADR-010 section 5):** default TTL 20 minutes. While the linked intent has an unresolved attempt (`initiated`, `redirected`, `verification_pending`, `unknown`), the expiry job defers expiry to `expiry_deferred_until = min(expires_at + 30 min, created_at + 60 min)` (configurable grace and max hold). The group stays active during the bounded grace window; reconciliation runs every minute; operator escalation opens at 10 minutes (15 minutes for stuck verification). If the provider is still unresolved after the hard max hold, the whole group expires in one transaction and a high-priority reconciliation issue opens; the customer is not told the payment failed. A released/expired group is never reactivated.
- **Release and re-arming:** cancellation or a terminal clear failure before payment marks active groups/rows `released` and writes `reservation_release` movements. A released or expired group is never changed back to active. A retry creates a new group after re-checking availability; an existing active unexpired group for the same order (payment retry) is reused.
- **Oversell prevention:** `inventory.reserve()` locks item rows in ascending `inventory_item_id`, then pool/unit order per the global lock order, recalculates available, raises a domain error if the whole cart cannot be allocated, and commits the group and rows with the order in one transaction. Database constraints are the final guard.
- **Payment capture and shortfall (ADR-011 step 3a/3b):** verified capture is committed as a payment fact before inventory fulfilment. Step 3b attempts `inventory.commit_reservation(order_ref)`. If the group is active and stock available, it commits the sale movement. If the group expired/released or stock is unavailable, it does NOT decrement below zero: it records an `InventoryShortfall`, moves the order to `NEEDS_STOCK_RESOLUTION`, alerts the owner, and leaves the payment verified for refund or reallocation. Re-allocation requires a fresh availability check; stock is never automatically oversold. Release is not proof the customer was not charged.
- **Reconciliation:** a physical count creates a `StockReconciliation`; differences become `reconciliation_gain` or `reconciliation_loss` movements with reason and actor. A daily job checks the equations and open `InventoryShortfall`/reconciliation issues; these cases must be verified by automated tests during implementation and are not tested yet.

### 9.3 Breeding management

- `Colony` (species, source, start date) → `BreedingCycle` (start/end, parameters log, parents via `ParentLink`) → `BreedingBatch` (entry date, color, grade, population estimate, raising costs, mortality records, sale readiness).
- **Connection to inventory without duplication:** when a breeding batch becomes saleable, `breeding.services.mark_sale_ready` calls `inventory.services.intake(...)` once with an idempotency key derived from the breeding batch ID and a quantity. Inventory creates the one `StockPool` and records `breeding_batch_id` as an opaque reference. Breeding stores the returned stock pool ID. Mortality recorded through inventory creates a linked mortality record for the batch; breeding never keeps its own separate stock count for saleable stock.
- Costs recorded in breeding are consumed by accounting as `breeding.cost_recorded` events and become inventory cost basis for the batch.

### 9.4 Product Passport

- `PassportPublication` links a public passport to a stock pool or individual unit and a species profile.
- **Public passport projection** includes: species and variety, batch public code (not internal supplier reference), recorded origin text approved for public display, real product photographs, health/readiness status (public label), holding parameters, recommended care (from species profile), and traceability timeline (intake date, quarantine, readiness, public batch lineage).
- **Explicitly excluded:** supplier identity, purchase cost, internal breeder notes, mortality details that are not public, inventory quantities beyond availability status, and any accounting data. The projection is built by `livestock.queries.public_passport`, which selects only public fields.
- **Future QR access (Priority C):** a passport has a stable public URL that a QR code can encode later. No QR implementation is in scope now.

### 9.5 Checkout, orders, and payments workflow

**Rules:** registration is required to submit an order; guests can browse and keep a guest cart. The cart merges into the customer account at login.

**Order status lifecycle (orders module):**

```text
CREATED (payment pending)
  -> PAID (verified payment captured)
  -> PROCESSING (fulfillment started)
  -> PARTIALLY_SHIPPED -> SHIPPED -> DELIVERED -> COMPLETED
  -> CANCELLED (from CREATED or PAID before processing; paid cancellations require refund flow)
  -> REFUND_PENDING -> REFUNDED (full or partial)
  -> NEEDS_STOCK_RESOLUTION (rare edge case after late payment)
```

- `Order` stores `financial_status` (unpaid, paid, partially_refunded, refunded), `fulfilment_status` (unfulfilled, processing, partially_shipped, shipped, delivered, completed), `stock_status` (committed, shortfall_resolved, needs_stock_resolution), and refund state separately, in addition to the overall lifecycle label. Payment capture (financial), fulfilment (shipping/order), and stock commitment (inventory) are independent facts; a capture is never lost because stock commitment fails (ADR-011 step 3a/3b).
- `OrderLine` stores product snapshot (name, sku, unit price in integer Rial, currency `IRR`, discount share, quantity, shipping class) so history is stable.
- **Checkout transaction (short; no provider call inside):** validate user and address → re-price cart → check readiness and availability → reserve stock for the whole cart (group + rows under row locks in deterministic order; submission key is the idempotency key) → compute package plan and shipping quote → apply promotion with lock → create order and lines (totals snapshot, integer Rial) → create payment intent and first attempt (status `initiated`, `provider_order_id`; blocked if an unresolved attempt exists) → write outbox events → **commit**. Any failure rolls back the whole transaction. The provider request then runs **outside any database transaction** with explicit connect/read timeouts (default 3 s connect, 8 s read, 15 s total deadline); its result is stored in a second short transaction on the correct attempt (authority/redirect, explicit failure, or `unknown` on timeout/ambiguity). A timeout is never recorded as a failed payment; while the attempt is unresolved no new attempt is allowed, the result page says "payment status is being confirmed", reconciliation runs, and the reservation is held within the bounded grace window.
- **Payment result (callback, steps 1, 2, 3a, 3b):** (1) short transaction correlates the callback `Authority` with a stored attempt and claims verification with a row lock/token (PaymentIntent → PaymentAttempt), then commits; `Status=NOK` and `Status=OK` are both triggers only, never proof; (2) server-to-server verify/inquiry runs **outside any transaction and without order/inventory locks**, with connect/read timeouts; (3a) a short transaction applies the result once and records the provider-confirmed payment fact: verify authority, amount, and currency match, map positive codes (including Zarinpal code 101 only after authority/amount/state correlation), mark the attempt `verified`, intent `authorized`, write `payment.captured` to outbox, **commit** — this cannot be rolled back by stock; (3b) a separate short transaction calls `orders.mark_paid` and `inventory.commit_reservation`; if stock is gone or the reservation expired, the order becomes `NEEDS_STOCK_RESOLUTION` (no negative stock) and the payment stays verified. Repeated and concurrent callbacks are no-ops that return the stored result; a timeout leaves the attempt `unknown` for reconciliation. A `NOK` callback is verified via verify/inquiry: documented not-paid becomes `failed`; a late contradictory success is accepted only with authority/amount/state correlation and opens a reconciliation issue; verification timeout stays `unknown`. The customer result page is rendered by the web process from committed state, not by a worker.
- **Unresolved payment blocks retry (safe retry rule, ADR-011):** a new independent payment attempt is not created while any earlier attempt of the intent is `initiated`, `redirected`, `verification_pending`, or `unknown`. An uncertain initiation (timeout before authority is stored) creates an authority-less `unknown` attempt; it blocks retry and is resolved by an operator with provider evidence (no automatic second session). New attempts are allowed only after a terminal `failed`/`expired` attempt with no unresolved attempt remaining and no authorized capture. A `redirected` attempt may still be paid; the customer can resume the existing session or wait for expiry/reconciliation.
- **Order creation is not revenue; payment capture is also not automatic revenue.** Verified capture records the receipt (default ledger: clearing vs customer advances/liability). Revenue recognition and COGS are posted when the policy trigger decided in ODD-23 occurs (canonical events `shipment.delivered` or `order.completed`, or `payment.captured` if the owner chooses that policy), and inventory valuation follows ODD-24. Accounting posting is a separate outbox-driven event, not part of the payment transaction. `order.delivered` is not a canonical event.
- **Cancellation:** before payment, cancellation releases reservations and cancels the intent. After payment, cancellation creates a refund request through the payments refund lifecycle; stock release depends on owner policy (open DOA/return policy).
- **Partial shipment:** the package plan may split an order into multiple `Shipment` rows; each has its own status. Order fulfilment status is derived from shipment states.
- **Diagram:** [05-order-payment-workflow.mmd](diagrams/05-order-payment-workflow.mmd).

**Payments module boundaries:** adapter interface, intent and attempt records, external calls outside database locks with explicit timeouts, server-side verification, idempotency, safe retry blocking while unresolved, duplicate and concurrent callback protection, `unknown` outcome reconciliation, capture-before-fulfilment, and refund lifecycle follow ADR-011. Provider details (Zarinpal documented behavior including code 101 correlation, Rial/IRT amount semantics, auto-verify, inquiry/refund, sandbox tests; BalePay unverified) are in ADR-011. Enabling or disabling a provider only affects new initiations. The global lock order is section 7.5.

### 9.6 Shipping architecture

- **Classification:** `shipping` owns `ProductShippingClass` and `ProductShippingAssignment(product_id, shipping_class_id)` keyed by catalog product ID (section 5.3). `catalog` has no shipping field; checkout copies the class code into the order-line snapshot.
- **Methods:** admin-configurable `ShippingMethod` with code, translated label, type (courier, pickup, dedicated delivery, equipment delivery), zone, base price and rules, delivery days/times, seasonal availability, priority, packaging requirements.
- **Eligibility:** rules match on the product's shipping class assignment, specific product or category whitelist/blacklist, weight and dimension limits, postcode/city zone, cart subtotal (free-shipping thresholds), and readiness state (live animals need `ready_for_shipping` at dispatch, not necessarily at order time).
- **Quote:** `shipping.quote(lines, address)` returns available methods with prices and reasons for unavailable methods.
- **Shipping Compatibility Matrix:** each shipping class declares compatible classes in a matrix table (for example live animals cannot share a package with equipment that could crush or contaminate). `shipping.plan_packages(lines, address)` groups lines into packages using the matrix and limits (max packages, max live animals per package, weight/size). If two items are incompatible, they are placed in separate packages; each package selects its own method in checkout. If no method covers a package, checkout blocks with a clear message.
- **Shipments:** created after verified payment (or on admin action for cash-like manual flows if the owner enables them later). Each shipment references its items and chosen method; tracking updates write history and events.
- **Open business data:** zones, prices, providers, and legal restrictions are data (ODD-02, ODD-12). The engine is not seeded with invented rules.

---

## 10. Knowledge and Aquatic Intelligence

### 10.1 Knowledge Center

The Knowledge Center is a structured content system, separate from any blog or magazine:
- **Domains:** a fixed, admin-manageable domain list (Betta, Caridina, Neocaridina, water parameters, nutrition, diseases and prevention, breeding, substrates, aquatic plants, compatibility, aquarium setup, common mistakes).
- **Article model:** `KnowledgeArticle` with `KnowledgeArticleTranslation` per language (title, slug, summary, body blocks, meta), `ArticleRevision` snapshots, `ArticleSource` (title, citation, URL, accessed date, reliability note), `ReviewRecord` (reviewer, scientific reviewer if any, date, next review date, outcome), status workflow via [ADR-020](ADRs/ADR-020-content-approval-workflow.md).
- **Publishing rules:** only `published` articles are public, in sitemaps, and in AI retrieval. Draft, in-review, or AI-generated unreviewed material is never presented as authoritative. Published articles show last review date and sources where the article type requires it.
- **Localization:** each translation can be in a different workflow state; a language shows only translations that are published. Missing-translation behavior follows ODD-19 and temporary assumption A-02.

### 10.2 Species profiles

- One canonical `SpeciesProfile` per species/variety with taxonomy, common names, parameter ranges (temperature, pH, GH, KH, TDS as min/max with units), diet, behavior traits (temperament, predation risk, fin-nipping risk, schooling need, territory), care requirements, breeding requirements, warnings, and references.
- Reused by reference by: catalog care info, knowledge articles, compatibility rules, aquarium planner, assistant retrieval, and product passport. **No module copies biological ranges into its own tables.** A change to a species profile propagates to all consumers through queries.
- Trait fields used by rules are structured (typed values or enumerated choices), not free text, so the rules engine can evaluate them deterministically.

### 10.3 Compatibility engine

- Deterministic, versioned rules per [ADR-019](ADRs/ADR-019-deterministic-compatibility.md).
- Inputs: species IDs with counts, volume in liters, water parameters, behavior traits from species profiles, environment factors available from the aquarium profile.
- Rule categories: water parameter fit, temperature fit, volume and bioload fit, predation risk, injury risk (fin nipping, aggression), care requirement conflict, environment conflict.
- Output: findings with rule ID, rule version, severity, explanation key, evidence reference; aggregate result in {Compatible, Compatible with Conditions, High Risk, Incompatible, Insufficient Information}. Missing required data yields `Insufficient Information` for that factor, never a guessed pass.
- Stored evaluations keep `rule_set_version` and input snapshot so an old result remains explainable.
- The assistant may call `evaluate()` and explain findings; it cannot calculate or override the verdict.

### 10.4 Aquarium planner and customer profiles

- Customers save multiple `AquariumProfile` records: name, dimensions (length, width, height), computed volume, substrate, plants list, species items with counts, equipment items (optionally linked to catalog products), water parameter logs, notes, and language.
- The planner computes volume and bioload indicators deterministically, calls the compatibility engine, recommends species/parameter corrections from species profiles, and can save a plan snapshot.
- `compatibility` never imports `aquariums`: the planner passes plain input values into the engine.
- Every query filters by `user_id`; a customer never sees another customer's aquarium.
- Assistant may read the owner's own aquarium profiles as context when the user is authenticated.

---

## 11. Aquatic AI assistant architecture

- **One gateway, four workflows:** Aquatic Expert, Shopping Assistant, Aquarium Advisor, Order Assistant. Each workflow defines: allowed retrieval sources, a system prompt version, output rules, and whether authentication is required. Workflows are not separate models.
- **Concurrency and cost controls:** per-actor rate limits, guest limit of 3 messages enforced server-side, owner-configured token quotas (daily and monthly), context token cap, max output tokens, and a global enable switch.
- **Guest policy:** guests get 3 messages. Count is stored server-side in `GuestConversation` keyed by a random signed token (cookie holds only the token ID, not the count). At limit 4 the endpoint returns an authentication prompt. On registration or login, the client submits the guest token to `assistant.services.claim_guest_conversation(token, user)`; the conversation and its messages are re-associated with the user account after verifying the token and preventing double-claim. This survives cookie loss only if the token is still in the browser; the server record is authoritative and never stored only in local storage.
- **Owner configuration:** enable/disable, provider, OpenAI-compatible base URL, encrypted API key, model, per-workflow system prompt, temperature, max tokens, context limit, rate limit, quota, welcome message, appearance. Base URL must pass an allowlist of hosts or scheme rules to prevent server-side request forgery. Changing these settings is audited and owner-only.
- **RAG:** follows ADR-015. Public sources are chunked and indexed in `KnowledgeChunk`; user-owned orders and aquarium profiles are fetched directly at query time through scoped queries. Retrieval filters by visibility and owner in SQL before ranking. Answers cite source records; citations render as links. Deleting or unpublishing content removes it from the index through events and an orphan sweep.
- **Safety boundary:** the assistant module has no write access to commerce or finance modules. It cannot change prices, stock, payments, orders, settings, or accounting. It reads only scoped public data plus the requesting user's own orders and aquariums. It never retrieves accounting journals, private ledger data, secrets, or other users' data.
- **Prompt-injection handling:** retrieved content is wrapped in a clearly delimited untrusted-data context block; the system prompt forbids following instructions found in context; outputs that request actions get a canned refusal and a link to the correct store page. Admin-controlled prompts are the only instruction source.
- **Provider failure:** short timeouts (for example 5–10 s connect/read, exact values configured), limited retries, circuit breaker, and a friendly fallback message. Store pages do not depend on the LLM; a provider outage never blocks browsing, cart, checkout, or orders.
- **Logging and privacy:** store messages with actor, workflow, model, token usage, and cited chunk IDs. Do not store provider credentials or raw provider error bodies containing secrets. Retention and deletion follow ODD-10; the purge job is configurable from the start. Users can delete their own conversations if the owner enables that option.
- **Image analysis:** Priority C, not designed beyond keeping media references on messages.
- **Diagram:** [07-ai-rag-flow.mmd](diagrams/07-ai-rag-flow.mmd).

---

## 12. SEO and Organic Growth Intelligence

**Deterministic SEO Core (Priority A):**
- Per-entity, per-language `SeoMetadata` (meta title, meta description, canonical override, robots index/follow). Rendering falls back to deterministic defaults from content titles and summaries when metadata is missing; defaults never use AI silently.
- Canonical URLs are always absolute, language-specific, and self-referencing. hreflang includes enabled languages and x-default.
- Sitemaps split by language and segment, regenerated on publish events and by a scheduled job; only active language and published content.
- Robots rules: staging and non-production environments disallow all crawling; production sitemap index listed.
- Redirects: `SeoRedirect` (source path, target path, status 301/302/410, language, created by, reason). Slug changes create permanent redirects automatically. 404 tracking groups frequent missing paths; a suggested redirect can be applied with approval. 410 is used for deliberately removed content.
- Structured data: JSON-LD for Organization/Store, Product (only with real price and availability), BreadcrumbList, Article (knowledge), WebSite with SearchAction where applicable. Structured data is generated from real data, never fabricated ratings.
- Audits (`SeoAuditFinding`): duplicate titles/descriptions, missing metadata, duplicate URL detection, non-indexable pages, broken internal links (checked by job), redirect chains, missing hreflang pairs, missing alt text on index pages.

**Organic Growth Intelligence (Priority B):**
- Optional Google Search Console connection using OAuth per owner action; credentials encrypted; no credentials assumed to exist. If not connected, the module shows setup guidance instead of data.
- Ingested metrics: clicks, impressions, CTR, average position, queries, page performance, date dimension. Stored in `SearchConsoleMetric` with a sync job.
- Deterministic opportunity detection: high impressions with low CTR (title/meta candidate), position 5–20 pages (content/internal link candidate), declining pages (period comparison), query gaps (queries with no dedicated content).
- AI SEO assistant produces suggestion drafts only (titles, meta descriptions, slugs, alt text, headings, internal linking, content outlines, Persian and English). Suggestions carry model metadata and never alter live content. Acceptance is a human action with permission; sensitive fields (slug, canonical, published body) require explicit approval and create redirects/history. No mass auto-generation workflow is offered, and no ranking promises are made.
- **SEO Learning Assistant:** each finding is presented in a fixed plain-language template: what the problem is, why it matters, what to do, where to act (with a link to the exact admin screen), and how to verify after the change. Low-risk automation is not implemented initially; a future allowlist must be approved.

---

## 13. Finance architecture

### 13.1 Business accounting

- Append-only double-entry ledger per [ADR-012](ADRs/ADR-012-financial-ledger.md), owned by `accounting`. Journal entries are created by posting services from business documents and outbox events with idempotent source keys. **A posted journal entry is immutable:** there is no `reversed` status mutation and no update/delete path. A correction is a **new reversal entry** that references the original entry with swapped debit/credit lines; the original record stays unchanged.
- **Balance enforcement:** only the posting service inserts entries and lines, always in one transaction; the runtime database role has INSERT/SELECT only on journal tables (no UPDATE/DELETE); a `DEFERRABLE INITIALLY DEFERRED` constraint trigger on `JournalLine` asserts at COMMIT that each entry has at least two lines, `SUM(debit) = SUM(credit)`, `SUM(debit) > 0`, and all lines share the entry currency; a deferred trigger on `JournalEntry` rejects an entry with no lines; a BEFORE INSERT trigger on `JournalEntry`/`JournalLine` compares `currency_code` with `LedgerConfig.functional_currency` (a row CHECK cannot read another table). Reversal integrity is enforced by a CHECK, a partial unique index on `reverses_entry_id`, and triggers that reject reversing a reversal and verify the swapped-line equality. Committed rows are always posted entries; there is no draft state in ledger tables.
- **Capture versus revenue recognition:** payment authorization has no journal entry; verified capture records cash/clearing against a customer-advance/liability account by default (`payment.captured:<attempt_uuid>`); revenue recognition is a separate posting when the policy trigger in **ODD-23** occurs, using canonical event `shipment.delivered` or `order.completed` (or `payment.captured` if the owner chooses that policy); COGS follows the recognition rule and valuation method **ODD-24**; gateway fees post when fee/settlement data exists; settlements close clearing to cash; refunds and reversals are new entries. `order.delivered` is not a canonical event. The exact recognition trigger is owned by the owner and accounting reviewer and is not invented here.
- **Currency boundary:** the ledger has one functional currency stored in `LedgerConfig` (initial `IRR`), copied to every entry and line as `currency_code` (ODD-17/ODD-26). Initial implementation accepts only the functional currency; foreign-currency postings are rejected until a trigger checks it and ODD-26 defines transaction amounts, functional amounts, exchange rate, rate date, and balancing rules.
- **Valuation and breeding cost allocation:** inventory valuation method is open (**ODD-24**: FIFO, weighted average, or specific identification). Breeding cost allocation across batches, including mortality and shared costs, is open (**ODD-25**). Priority B valuation and profitability reports stay blocked until both are decided. Data required for both decisions is captured from day one (ADR-012: intake unit cost/source, movement cost fields, breeding direct/shared cost records, allocation basis placeholder, batch association, mortality quantity and cost evidence, cost provenance); no valuation or allocation is computed before the decisions.
- **Coverage:** revenue, refunds, COGS by stock movement cost, inventory valuation (after ODD-24), mortality/wastage, breeding costs (after ODD-25), gateway fees (recorded when settlement or provider fee data exists), settlements, accounts payable, accounts receivable, operating expenses, cash and bank accounts, cash flow, trial balance, monthly/annual/custom reports, batch profitability, capital tied up in inventory, forecasting and scenario analysis (deterministic inputs), unusual activity alerts.
- **Determinism:** all numbers come from SQL and Python calculations on stored data. AI may narrate a report but never computes source values.
- **Reporting:** `reporting` builds read models from accounting and other modules; exports in Excel and PDF are generated by deterministic serializers from the same query results.
- **Integrity checks:** daily reconciliation compares posted debits/credits, verified payment totals with cash/advance postings net of reversals, stock movement value totals with inventory balances, and revenue recognition state with the ODD-23 rule; mismatches create `AccountingReconciliationIssue` and alerts.
- **Not invented:** tax treatment, invoice legal fields, retention rules, revenue recognition trigger, valuation method, breeding cost allocation, and multi-currency behavior are open (ODD-04, ODD-11, ODD-23, ODD-24, ODD-25, ODD-26). The schema can store the fields; no rate, method, or legal statement is hardcoded.

### 13.2 Owner private ledger and its actual threat boundary

- Separate module, separate database `aip_private`, separate DB role, no cross-database foreign keys, no AI/search/reporting joins, and no demo data, per [ADR-013](ADRs/ADR-013-owner-private-ledger-isolation.md).
- Access requires owner flag, `private_ledger.access` capability held only by the owner role, and recent password re-authentication. Middleware denies all non-owner accounts. Access events are audited without amounts.
- **Stage 1 (actual design now):** the application process family connects to `aip` with per-component narrow roles. **Only the `web` process holds the `aip_private` credential** (it serves `/owner/ledger/`); `worker` and `scheduler` have no private DB credential and no private connection alias. The private connection is opened lazily only inside the owner route/service. Backup and migration steps use separate credentials and encryption keys. The separate database stops business-role SQL, cross-module ORM queries, ordinary business-credential leaks, and business-only dump restores from reaching private data, and the credential split keeps private access out of worker/scheduler. It does **not** stop a fully compromised `web` process (RCE) or a deployment shell/host compromise, because those hold both credentials. The owner accepts this residual risk in **ODD-27**.
- **Stage 2 (not built now):** a separate owner-ledger process/service with independent credentials and a restrictive network/security boundary; the business `web`, `worker`, and `scheduler` lose private DB credentials. ODD-27 decides whether and when to build it.
- Owner routes require TOTP MFA on the owner session and password re-authentication valid for 15 minutes; no JSON API, no AI tool, no export from business modules.
- Reports and exact requirements are open (ODD-14). Its backup dump is encrypted with a different key than the business dump.

---

## 14. CMS, administration, and media

### 14.1 Two administrative experiences

- **Django Admin:** technical and system administration (low-level inspection, data correction with care, job and dead-letter inspection, feature flags). Allowed for owner and administrator with MFA. Dangerous model actions are restricted or read-only (audit log, ledger journals, payment transactions).
- **Custom admin dashboard (`/dashboard/`):** everyday business operations with a clean, localized, RTL/LTR UI: products, categories, prices, inventory, orders, customers, reviews, media, pages, SEO, payments, shipping, campaigns, reports, AI configuration, knowledge content, accounting. It uses the same application services as the storefront, so business rules are not duplicated.

### 14.2 Roles and permissions

| Role | Modules and capabilities |
| --- | --- |
| Owner | Everything, plus platform settings, role management, AI configuration, provider toggles, audit log, private ledger (with re-auth) |
| Administrator | Day-to-day across business modules; no private ledger; no role/permission changes or platform secrets unless explicitly granted by owner |
| Inventory Manager | Inventory, livestock, breeding, stock adjustments, intake, readiness, shipments packing; no prices or finance |
| Order Manager | Orders, shipments, cancellations, packing; no price edits or accounting |
| Content Editor | Catalog content (within permission), CMS pages, media, knowledge drafts; publishing requires content approval capability |
| Accounting Role | Accounting, settlements, expenses, reports; read-only order and inventory data; no private ledger |
| Support Role | Customer lookup (needed fields only), tickets, DOA claims, order read; no inventory adjustments, no finance, no SEO settings |

- Capabilities are named strings (for example `catalog.product.edit`, `catalog.price.change`, `inventory.adjust`, `orders.status.manual`, `content.publish`, `accounting.post`, `seo.settings`, `assistant.configure`, `private_ledger.access`).
- A capability map in `identity` is the single source for UI visibility and server-side checks. Hiding a menu item is never the access control; every view and service re-checks.
- The owner role is distinct. No other role can be granted `private_ledger.access`, `platform.settings`, or role management except by the owner, and those grants are audited.

### 14.3 Structured page builder

- Pages consist of ordered `PageBlock` rows. Each block has a registered type, a validated configuration object (typed fields and allowlisted references only), and visibility flags. Blocks can be added, removed, reordered, hidden, and shown. Each type has a schema; saving invalid configuration fails validation. Block types: hero, categories, featured products, new products, banners, species sections, seller introduction, reviews, knowledge articles, newsletter signup, contact.
- Blocks render through fixed templates that escape all content. There is no raw HTML, script, or style block. Links accept relative internal paths or http/https URLs only. Media references use asset IDs. Product/knowledge/review blocks reference live data through query services.
- Preview mode renders a page for staff before publishing; publishing is audited.
- An Enamad or verification badge element may be shown only if an administrator has entered real verification data in platform settings; the template has no default or placeholder badge image that could look like a valid certification.

### 14.4 Media library

- Per [ADR-016](ADRs/ADR-016-media-storage-abstraction.md): assets, generated variants (AVIF/WebP/JPEG fallbacks and fixed widths), per-language alt text and captions, rights and licensing fields, usage references, private media with signed access, provider-neutral storage keys.
- Uploads are validated by MIME allowlist, magic bytes, size limits, image decode and metadata stripping; SVG is rejected or sanitized; video is stored with limits and no transcoding initially. Workers generate variants; pages reference variant URLs with explicit dimensions.

---

## 15. Bilingual architecture

- **URLs:** `/fa/...` and `/en/...` always carry the language prefix; `/` redirects to the default active language [ADR-008]. Language prefixes are validated against the active language list.
- **Translation ownership:** each content module owns its translation tables (`ProductTranslation`, `CategoryTranslation`, `KnowledgeArticleTranslation`, `PageTranslation`, `SpeciesProfileTranslation`, `AttributeOptionTranslation`, `BlockTranslation`). Unique `(parent, language)` and unique `(language, slug)` per content type. Shared UI strings use Django gettext catalogs.
- **Enable/disable English:** Persian is always enabled. An owner setting toggles English. Disabled: `/en/...` returns 404, the language selector is hidden, English hreflang and sitemaps are omitted, and all English rows remain stored. Re-enabling restores routes immediately. Toggling is audited.
- **SEO per language:** canonical per language, hreflang alternates for enabled languages plus x-default to Persian, language-specific slugs, language-specific redirects, sitemap index per language.
- **RTL/LTR:** templates set `dir` and `lang` from the active language; layout uses CSS logical properties so one stylesheet supports both directions; numbers and dates format through Django localization; fonts are loaded per script.
- **Missing translations:** temporary assumption A-02 until ODD-19: catalog and knowledge listings show only items with a published translation in the requested language; direct URLs to missing translations return 404. No mixed-language fallback is rendered by default.

---

## 16. Frontend and UX architecture

### 16.1 Direction

- **Visual identity:** "Hybrid Cinematic + Natural" — betta and shrimp macro photography, aquatic plants, roots, substrate, natural environment scenes, controlled lighting, water depth effects. Asset production is a design task; the architecture provides the media variants, hero blocks, and dark/light theming.
- Dark and light modes via a theme token layer (CSS custom properties) with the preference stored server-side for customers and in a cookie for guests, plus `prefers-color-scheme` fallback. No flash of wrong theme: theme class is set by a small inline-free script or a server-rendered `data-theme` attribute (CSP-compatible).
- Mobile-first responsive breakpoints; desktop and tablet layouts use CSS Grid; full RTL/LTR support.

### 16.2 Stack and composition rules

- Django Templates with template partials and a small `templates/components/` library (button, card, badge, price, rating, form field, pagination, product card, block wrapper). Components accept typed context and never embed business logic.
- HTMX for partial updates: cart count and lines, filters and pagination, wishlist toggle, admin inline actions, AI chat, address and shipping selection. Each HTMX response is a server-rendered partial with normal authorization and CSRF.
- Alpine.js for local UI state only: menus, dialogs, theme toggle, tabs, quantity steppers, chat open/close. No global state store.
- Tailwind CSS built by the standalone CLI in the build step with a content scan of templates and JS; one hashed stylesheet. JavaScript is bundled into a few small modules with a simple bundler or ES modules; no runtime framework.
- GSAP and large animation libraries are rejected initially. Motion uses CSS transitions and `transform`/`opacity`; all animation respects `prefers-reduced-motion`.
- Progressive enhancement: browsing, cart, checkout forms, authentication, and admin forms work with JavaScript disabled or failed. HTMX failures fall back to normal form posts where practical.
- Accessibility: semantic landmarks, one h1 per page, visible focus states, keyboard-operable dialogs and menus, labels for inputs, error summaries, sufficient contrast in both themes, alt text required for meaningful images, skip-to-content link. Targets WCAG 2.2 AA practices; full audit is part of test strategy.

### 16.4 Mobile-first experience (PRD-UX-04, mandatory)

Mobile is a **first-class product surface**, not a smaller or simplified desktop copy. The mobile experience is purpose-designed and visually exceptional while keeping full core shopping and account functionality. This section is the authoritative mobile architecture; acceptance tests are in [TEST_STRATEGY.md](TEST_STRATEGY.md) section 8 and budgets in section 19.1.

**Mobile information architecture and navigation patterns (decided per pattern, not everywhere):**

- **Home:** single-column scroll with one cinematic hero (mobile-sized image), category discovery cards, featured/new products, knowledge entry, AI entry; header with menu button, search, cart count; bottom navigation for Home, Categories, Search, Cart, Account.
- **Category discovery:** two-level tree rendered as large touch list or category cards; breadcrumb compressed; filters open in a bottom sheet.
- **Search:** full-screen search overlay from the header with recent/suggested queries, voice-free text input, live results or submit; result page with filter/sort bottom sheet.
- **Product filtering:** bottom sheet with apply/reset, active-filter chips, result count; never a hover dropdown; no full-page reload required, works as a normal form without JavaScript.
- **Product details and gallery:** full-width image carousel with swipe and visible prev/next buttons, thumbnails or dots, pinch/zoom optional; specifications from typed attributes in an accordion; price, availability, quantity, and add-to-cart; sticky purchase bar (price + add to cart) at the bottom when it does not cover content or the virtual keyboard; full-screen gallery viewer opened from the first image.
- **Cart:** line items with quantity steppers (44×44), remove with undo, order summary, checkout button pinned within thumb reach at the bottom of the viewport; cart count in header updates via HTMX.
- **Login and registration:** single-column forms with correct `autocomplete` and `inputmode`, password visibility toggle, inline validation, error summary at top; no multi-column layout.
- **Checkout:** single-column step flow (address → shipping method → review → payment); sticky order-summary total and primary action; promotion code field; payment redirect and return handled with a clear pending/success/failure state; form state preserved on validation error.
- **Payment result:** full-screen state page (success / confirming / failed / needs review) with order reference and next action; never a false success or failure while confirming.
- **Order tracking:** status timeline as a vertical list, shipment cards, tracking code copy button; customer actions in a bottom action bar.
- **Knowledge center:** article list with a readable measure (45–75 characters per line), sticky table of contents drawer, source and review-date callout, next/previous article.
- **AI assistant:** full-screen conversation sheet from a floating button or bottom navigation entry; message composer fixed above the safe area and virtual keyboard; citation chips; guest limit prompt with login action.

**Pattern rules:** bottom navigation is used for the five primary destinations; drawer navigation is used for secondary/account links and language/theme controls; full-screen search is used because the mobile header has no space for a wide search field; bottom sheets are used for filters, sort, and share/review actions; sticky purchase controls are used on product detail and cart/checkout because the primary action must stay thumb-reachable; full-screen media is used for gallery viewing; contextual action bars are used for order/cart actions. Each pattern is tied to a concrete usability need; none is used decoratively.

**Visual acceptance (measurable review criteria, checked by human design review plus screenshots):**

- **Hero:** one cinematic hero image per page, subject (betta/shrimp/plant scene) visible in the first viewport, mobile image variant within its budget, text readable over the image with a contrast overlay (WCAG 2.2 AA contrast 4.5:1 for body text, 3:1 for large text).
- **Product and species imagery:** real product/species photos, consistent aspect ratios, no stretched or pixelated assets, first image loaded eagerly and sized to the viewport; no placeholder stock imagery in production content.
- **Category discovery:** category cards use real imagery and a clear label; at least the five initial categories reachable in two taps from home.
- **Typography:** Persian and Latin fonts loaded per script; minimum body size 16 px on mobile; line height 1.5–1.7; no clipped Persian descenders or broken ZWNJ joins; headings use the defined type scale.
- **RTL composition:** mirrored navigation, alignment, icons with directional meaning (back/next arrows, chevrons), galleries, sliders, and swipe direction; no untranslated LTR fragments in Persian pages; mixed Latin/Persian content (product codes, prices) renders in the correct order with bidi isolation.
- **Dark and light modes:** both themes meet contrast targets on all key templates; theme switch does not flash or shift layout; images and overlays remain readable in both.
- **Motion:** transitions are restrained (opacity/transform, 150–300 ms), respect `prefers-reduced-motion`, and never block interaction or cause layout shift.
- **Hierarchy and consistency:** one `h1` per page, consistent spacing scale, one primary action per screen, consistent component styling from the shared component library, and no generic template look (checked against the Hybrid Cinematic + Natural direction in design review).

**Interaction quality:**

- Touch targets at least **44×44 CSS pixels** with spacing for all important actions (navigation, buttons, steppers, filter chips, close buttons, gallery controls). Justified exceptions: inline text links inside paragraphs and compact breadcrumb links may have smaller hit areas where enlarging them would break text flow; every exception is listed in the frontend test checklist and must still have a 24×24 minimum (WCAG 2.2 AA).
- Primary purchase actions are thumb-reachable in the lower half of the screen on product, cart, and checkout.
- Gallery supports swipe and explicit buttons; keyboard users can move between images.
- No essential function depends on hover; hover-only menus are replaced by tap/click disclosure.
- Form fields use correct `type`, `inputmode`, `autocomplete`, and `enterkeyhint`; validation appears inline and in an error summary; focus moves to the error summary after a failed submit.
- Cart updates are optimistic only when safe; failures restore the previous state with a message; duplicate taps are guarded by disabled/loading state.
- Accidental-tap prevention: destructive actions require confirmation or undo; sticky bars do not overlap the keyboard or bottom navigation; safe-area insets respected.
- Accessibility: WCAG 2.2 AA practices, semantic landmarks, visible focus, labels, alt text, skip link, keyboard-operable dialogs/sheets, screen-reader announcements for cart/quantity updates.

**Responsive viewport matrix (expected layout behavior):**

| Width (CSS px) | Device class | Expected behavior |
| --- | --- | --- |
| 320 | Small phone (minimum supported) | Single column; no horizontal scroll; 2-column product grid maximum; touch targets still 44 px; Persian text readable |
| 360 | Standard Android phone | Primary mobile target; bottom navigation; 2-column grid; sticky purchase bar |
| 375 | iPhone SE/mini class | Same as 360 with notch/safe-area handling |
| 390 | Standard modern phone | Same; gallery and filter sheets |
| 430 | Large phone | Slightly larger cards; sticky controls with safe-area padding |
| 768 | Tablet portrait | 2–3 column grid; optional side filter panel; bottom navigation may become top navigation |
| 1024 | Tablet landscape / small laptop | 3-column grid; side filters; drawer navigation for secondary links |
| 1280 | Desktop | Full desktop header and navigation; multi-column home and product layout |
| 1440 | Large desktop | Content max-width container; larger hero imagery within desktop budget; no stretched content |

Additional justified viewport: **360×640** and **390×844** are explicitly tested as reference devices; **320** is the minimum width that must not scroll horizontally. Horizontal scrolling is allowed only inside intentional carousels/gallery containers with `overflow-x` containment.

**RTL/LTR requirements:** test the entire mobile experience in Persian RTL and English LTR, including navigation direction, text alignment, form fields, numbers and currency (Persian digits vs Latin digits per locale, currency unit label, no bidi reordering errors), product galleries, directional icons, buttons, swipe direction, breadcrumbs, sticky controls, and mixed Latin/Persian content. RTL is implemented with `dir="rtl"`, CSS logical properties, mirrored directional icons, and bidi isolation for mixed content; it is not a single `direction: rtl` rule.

**Mobile and desktop performance budgets:** separate budgets are in section 19.1. Core Web Vitals targets: **LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1**, assessed at the 75th percentile when real-user field data is available and by laboratory checks during development. Initial payload, below-the-fold media, gallery images, and third-party resources are budgeted separately; see 19.1.

**Real-device verification:** representative browser/device matrix: Android Chrome (Chromium) on a real Android phone, iOS Safari (WebKit) on a real iPhone, tablet browser (iPadOS Safari/Android tablet Chrome), and desktop Chrome/Firefox/Safari for desktop regression. Emulation is used in CI for every run; **real-device checks are mandatory before a public release** for at least one representative iPhone and one Android phone (touch feel, sticky bar, gallery swipe, Persian typography, checkout redirect/return, payment result page, theme switch). If a real device is unavailable, the release record states that and relies on emulation plus screenshots; it must not claim real-device verification.

**Acceptance criteria summary:** each item below has a named test in TEST_STRATEGY section 8 and INV-25: mobile navigation, category discovery, search, filtering, product gallery, product purchase, cart, authentication, checkout, payment result, order tracking, AI assistant, RTL/LTR, accessibility, performance, visual regression (screenshots per viewport class). PRD-UX-04 is tracked in PRODUCT_BASELINE, TRACEABILITY_MATRIX, TEST_STRATEGY, and milestone A2/A5; it is not considered complete merely because a page is responsive.

### 16.5 Performance and asset rules

- Images: AVIF with WebP/JPEG fallback, `srcset` with fixed widths (for example 320, 640, 960, 1280, 1600), explicit `width` and `height` or `aspect-ratio`, `loading="lazy"` and `decoding="async"` below the fold, eager and preloaded hero image (one only).
- Fonts: self-hosted WOFF2, subset per script (Persian and Latin), at most two weights per family, `font-display: swap`, preload only the primary font of the above-the-fold content, variable font if total transfer stays within budget.
- CSS critical path minimal; Tailwind purges unused classes; below-the-fold styles load normally in one file under budget.
- Static assets served by Caddy/object storage with content-hash names and long cache headers; HTML pages use short cache or no-store for personalized content.
- Pagination: server-side pagination or cursor paging on all listings (for example 24 products per page); no unbounded lists.

---

---

## 17. Security architecture

The concrete threat analysis is in [THREAT_MODEL.md](THREAT_MODEL.md). This section states the controls the architecture provides. Controls are designs to implement and verify; they do not make the platform secure by being written down.

| Area | Control design |
| --- | --- |
| Authentication | Custom email-based user model; password validators and minimum length; staff and owner TOTP MFA enforced for back-office routes; re-authentication (password) before private ledger access; login throttling per account and per IP with backoff; session rotation on login; session invalidation on password change |
| Authorization | Capability map checked on every view and service; object ownership filters on customer data; owner-only routes for settings, AI, roles, private ledger; default deny for new views; tests for cross-user access |
| CSRF | Django CSRF middleware; tokens required on all POST, including HTMX requests; SameSite=Lax cookies; no CSRF-exempt endpoints except payment callbacks, which are verified server-side and carry no session authority |
| XSS | Django autoescaping; no `safe` filter on user content; strict CSP via Django built-in support (introduced in 6.0, used in 6.1: script-src with nonces/hashes, no unsafe-inline for scripts, no arbitrary HTML blocks); no inline event handlers; JSON-LD emitted safely with escaping |
| SQL injection | ORM and parameterized queries; raw SQL only in reviewed modules with parameters; no string-built SQL from request data |
| Uploads | MIME allowlist, magic-byte check, size limits, image re-encode and metadata strip, SVG rejected/sanitized, private media via signed URLs, uploads stored outside executable paths, filenames sanitized |
| Secrets | Infrastructure secrets in environment/.env outside Git; owner-managed provider keys encrypted at rest (ADR-014); masked write-only form fields; redaction in logs; no secrets in audit metadata or exports |
| Encryption | HTTPS everywhere (TLS at Caddy); encrypted provider secrets; encrypted offsite backups; database disk encryption if the hosting provider supports it (recommended, not assumed) |
| Audit logs | Append-only `AuditEvent` for authentication, authorization changes, price changes, adjustments, order manual changes, payment config, refunds, content publishing, language toggle, AI config, private ledger access, audit access |
| Security headers | `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, frame protection (`X-Frame-Options: DENY` or CSP `frame-ancestors 'none'`), Permissions-Policy |
| Rate limiting | Edge (Caddy) for coarse limits; application limiter in Redis for login, password reset, payment callback, AI chat, coupon attempts, review submissions |
| Payment callbacks | Server-to-server verification, amount and currency match, unguessable intent IDs, idempotency, no trust in callback query status, rate-limited, provider response stored minimally, authorization correlated to the stored authority, Zarinpal code 101 accepted only after authority/amount/state correlation |
| External provider calls | Payment/LLM/SMS calls run outside database transactions and row locks with explicit connect/read timeouts; timeout is recorded as `unknown`, not failure; no retry that can duplicate money movement |
| Account isolation | All customer-owned queries scoped by user ID; object IDs are UUIDs for orders and conversations to reduce enumeration; negative tests per module |
| Financial isolation | Accounting separate capability, immutable journal (reversal entries, restricted grants, deferred balance trigger); private ledger separate database, role, route, re-auth, audit; excluded from AI, search, reporting, demo data. Stage 1 residual risk from a compromised process/host is explicitly stated and accepted in ODD-27; Stage 2 isolated owner-ledger process is not built now (ADR-013) |
| AI retrieval access control | SQL filters on visibility and owner before ranking; no accounting or private ledger scope; prompt-injection rules; no write tools; quota and rate limits |
| Backups and recovery | Nightly encrypted dumps (business and private separate keys) to offsite storage; retention schedule; monthly restore test; backup credentials limited to the backup job; restore procedure documented and tested |
| Logging | Structured logs with redaction; security events to audit log; no card data or secrets logged; request IDs for correlation |
| Dependencies | Pinned versions; automated vulnerability check of dependencies (tool chosen at implementation); regular Django patch updates |

Additional architectural rules:
- Payment callback endpoints are the only state-changing endpoints without a session; they act only on the referenced intent, validate with the provider, and write only payment-related state through services.
- Cookie settings are explicit; no third-party tracking cookies are assumed. Analytics, if added later, is an open decision not covered here.
- Admin panel URL may be moved to a non-default path and IP-restriction is an optional deployment hardening step.
- No security control depends on client-side validation.

---

## 18. Assumptions

These are temporary assumptions made so the architecture can be complete. They are not approved business rules. Each must be confirmed or replaced during review or in the named mission. Open decisions in [OPEN_DECISIONS.md](OPEN_DECISIONS.md) take priority.

| ID | Assumption | Impacts | Confirm by |
| --- | --- | --- | --- |
| A-01 | Persian is the default and always-enabled language; English is the secondary language that can be toggled | Routing, hreflang, sitemaps | `core` implementation |
| A-02 | Missing translation behavior: listings hide untranslated items in the requested language; direct URL to a missing translation returns 404 | Bilingual catalog/knowledge behavior | ODD-19 resolution |
| A-03 | Reservation TTL default is 20 minutes, grace window 30 minutes after expiry, and max hold 60 minutes from group creation, all configurable; one reservation group covers a checkout submission and one reservation row is one order-line allocation to one pool/unit; expiry is deferred while a payment attempt is unresolved | Checkout, inventory expiry, payments | `inventory`/`payments` implementation |
| A-04 | Guest AI message limit is 3 per guest conversation token with additional IP-based abuse throttling | Assistant | `assistant` implementation |
| A-05 | Owner private ledger uses a second database `aip_private` on the same PostgreSQL server; Stage 1 holds the private credential only in the `web` process (`worker` and `scheduler` have no private credential), and the residual risk of `web`-process or host compromise is accepted by the owner before production | Deployment, migrations, backups, ODD-27 | ODD-27 / review (ADR-013) |
| A-06 | PostgreSQL full-text search plus `pg_trgm` covers initial catalog and knowledge search | Catalog, knowledge, assistant retrieval | ODD-21 spike |
| A-07 | Reviews are hidden until moderated by a staff user with content capability; one review per customer per product | Reviews | Owner confirmation |
| A-08 | Email/password is the initial login method; phone is stored as profile data and not verified by SMS at launch | Identity | ODD-05 |
| A-09 | Canonical money is non-negative integer Rial (IRR) with an explicit `currency_code = 'IRR'` on every amount; Toman is display only via exact factor 10 (1 Toman = 10 Rial); no module converts silently; prices are whole Toman (multiple of 10 Rial); the ledger keeps one functional currency and rejects foreign-currency postings until ODD-26 | All money code | ODD-17, ODD-26 |
| A-10 | Only one owner account exists; delegated private ledger access is not supported | Identity, private ledger | Owner confirmation |
| A-11 | Images are public unless explicitly marked private (DOA evidence, support attachments) | Media | Review |
| A-12 | Outbox events are at-least-once; every consumer is idempotent; outbox model is `OutboxEvent`, table `jobs_outbox_event` | All async handlers | Architecture review |
| A-13 | Deleted or archived content removes itself from AI retrieval; conversation history keeps old citations as text | Assistant | ODD-10 |
| A-14 | Timing: outbox lag alert threshold is 60 seconds; reconciliation runs daily; reservation expiry runs every minute; backups run nightly | Operations | Deployment review |
| A-15 | Node.js is not required at runtime; Tailwind and JS bundling run only in the build step | Frontend toolchain | Mission A1 |
| A-16 | Payment retry is blocked while any attempt is unresolved (`initiated`, `redirected`, `verification_pending`, `unknown`); escalation at 10 minutes (15 for stuck verification); provider timeouts 3 s connect / 8 s read / 15 s total | Payments, checkout, operations | ADR-011 / `payments` implementation |
| A-17 | Payment capture is recorded in step 3a before inventory fulfilment in step 3b; a stock shortfall leaves the payment verified and the order in `NEEDS_STOCK_RESOLUTION` | Payments, orders, inventory, accounting | ADR-011/ADR-010 implementation |

These assumptions are not hidden decisions: each is listed again in the traceability matrix where relevant.

---

## 19. Reliability, performance, and operations

### 19.1 Performance budgets

Core Web Vitals targets are evaluated **separately for mobile and desktop** (PRD-REL-01, PRD-UX-04). Lab measurements use a production-like build; field measurements use real-user data after launch.

| Metric | Mobile target | Desktop target |
| --- | --- | --- |
| LCP (field and lab) | <= 2.5 s | <= 2.5 s |
| INP (field and lab) | <= 200 ms | <= 200 ms |
| CLS (field and lab) | <= 0.1 | <= 0.1 |

Additional initial engineering budgets, separate by device class:

| Resource | Mobile budget | Desktop budget |
| --- | --- | --- |
| Initial JavaScript (storefront, gzip) | <= 60 KB total; <= 40 KB per route where possible | <= 80 KB total; <= 50 KB per route where possible |
| CSS (gzip, one stylesheet) | <= 35 KB | <= 35 KB |
| Hero image | <= 150 KB (AVIF/WebP, correctly sized) | <= 250 KB (AVIF/WebP, correctly sized) |
| In-content image | <= 100 KB per displayed variant | <= 150 KB per displayed variant |
| Font transfer | <= 100 KB total per page; max 2 files | <= 100 KB total per page; max 2 files |
| Initial network requests | <= 25 | <= 35 |
| Product gallery first image | <= 150 KB (mobile viewport variant) | <= 250 KB (desktop variant) |
| Additional gallery images | loaded on demand, <= 150 KB each, `loading="lazy"` | loaded on demand, <= 250 KB each |
| Third-party requests/resources | 0 at initial render by default; any analytics/embed added later needs a recorded budget exception | same |
| Total blocking time (lab, mobile) | <= 200 ms | <= 200 ms |
| Interaction responsiveness (tap/filter/quantity stepper) | visible response <= 100 ms; INP <= 200 ms | same |
| API/partial response p95 (JSON/HTMX) | <= 300 ms | <= 300 ms |
| Animation/main-thread cost | CSS transform/opacity only; no animation on > 1 large element at once; respects reduced motion | same |
| Server response p95 (storefront SSR) | <= 400 ms (excluding payment provider call) | <= 400 ms (excluding payment provider call) |
| Checkout POST p95 | <= 800 ms excluding provider redirect | <= 800 ms excluding provider redirect |
| Database queries per storefront page | <= 15 | <= 15 |
| Database queries per admin list page | <= 30 | <= 30 |
| Outbox lag | alert above 60 s (A-14) | alert above 60 s (A-14) |
| Background task start latency p95 | <= 10 s after enqueue | <= 10 s after enqueue |
| Reservation expiry delay | <= 2 minutes after expiry time (plus configured grace while payment unresolved) | same |

Budget rationale: JavaScript and request budgets keep the initial mobile payload small on constrained networks; image budgets are derived from a phone viewport width (360–430 px) at 1x–2x with AVIF/WebP; font budget covers two subset scripts with at most two weights; CSS is one purged stylesheet; the API/HTMX budget keeps partial updates responsive; TBT/INP caps limit main-thread work from Alpine/HTMX/gallery scripts. Payloads are separated: (a) initial page payload (HTML, CSS, initial JS, hero image, above-the-fold font), (b) below-the-fold media (lazy loaded), (c) gallery images (first eager, rest on demand), (d) third-party resources (none initially). Mobile acceptance covers constrained network profiles (Slow 4G and Fast 3G emulation) and constrained CPU/memory, not only fast lab conditions. Budgets are targets for implementation and tests, not measured production claims; no performance test has been run yet.

### 19.2 How the budgets are met

- **Images:** media variants in AVIF/WebP with explicit dimensions, responsive `srcset`, lazy loading below the fold, one preloaded hero image, no layout shift from images.
- **Fonts:** self-hosted WOFF2, subset per script, max two weights, `font-display: swap`, preload only above-the-fold font.
- **CSS/JS:** Tailwind purge, small JS modules, HTMX partial swaps instead of full reloads for interactive parts; no heavy libraries.
- **Queries:** `select_related`/`prefetch_related` on listings and translations filtered to active language; query-count assertions in tests for hot views; no N+1 in templates; cached fragment queries for categories and facets.
- **Caching:** page fragments in Redis with short TTL and explicit invalidation on publish; personalized content not cached; product/category reads cached per language and invalidated on content events.
- **Static assets:** content-hash filenames, long `Cache-Control` immutable headers, served by Caddy or object storage.
- **Pagination:** server-side pagination everywhere; no unbounded queries in lists or exports (exports stream in batches).
- **Database:** indexes per query pattern, partial indexes for active rows, query plans checked for top pages and admin lists.
- **Background processing:** heavy work (variants, indexing, exports, audits, email) always off the request path.
- **Layout stability:** explicit media dimensions, reserved space for HTMX swaps and chat widgets, font metric fallback settings.
- **Mobile performance:** mobile-first HTML and CSS ordering, smallest useful image variant first, deferred non-critical JS, constrained-network testing, and separate mobile budgets in section 19.1. A premium hero or gallery must not ship an oversized image, unbounded JS, or layout-shifting motion to phones.

### 19.3 Reliability and operations

- **Structured logs:** JSON to stdout with request ID, route, status, duration, actor ID (when applicable), module; redaction of secrets and personal sensitive fields.
- **Error monitoring:** unhandled exceptions reported to a Sentry-compatible endpoint when configured; errors carry request ID and release SHA; no private ledger content is sent.
- **Health checks:** `/healthz` liveness (process only), `/readyz` checks database, Redis, and pending migration state; Caddy and external uptime monitor use `/healthz`; readiness failure alerts.
- **Worker monitoring:** `WorkerHeartbeat` row updated by worker and scheduler; missing heartbeat for a configured interval alerts the owner. Queue depth, dead-letter count, and outbox lag are monitored.
- **Job retries:** exponential backoff with jitter, per-task max attempts, dead-letter with alert; no silent drops. Expiry, reconciliation, and index jobs are idempotent.
- **Backups:** nightly `pg_dump` of `aip` and `aip_private` (separate encryption keys), media sync to offsite storage, retention schedule (for example 7 daily, 4 weekly, 6 monthly; exact values set at deployment), backup job result logged and alerted on failure. **A backup counts as reliable only after a restore test; restore test runs monthly on staging and the result is recorded.**
- **Restore procedure:** documented runbook to restore business DB, private DB, and media into a clean environment; restore test validates row counts, latest order, accounting trial balance, and login.
- **Payment reconciliation:** scheduled job queries pending intents where supported, compares local state, reports mismatches for operator action; no automatic money movement.
- **Failure recovery:** payment provider down → checkout shows retry, reservations expire, no false paid state. Redis loss → sessions in database survive, cache rebuilds, broker tasks are recreated from outbox rows where applicable. Worker crash → Celery redelivery and idempotency prevent duplicate effects. LLM down → assistant fallback only.
- **Deployment rollback:** previous image tag redeployed; one-release backward-compatible migrations (expand/contract) so rollback is safe.

---

## 20. Deployment and growth path

- **Topology:** [ADR-017](ADRs/ADR-017-deployment-topology.md) and [06-deployment-topology.mmd](diagrams/06-deployment-topology.mmd). One VPS, Docker Compose, components: `caddy`, `web`, `worker`, `scheduler`, `postgres`, `redis`. Only `caddy` exposes ports 80/443.
- **Environments:** development (local Compose, mock payments, debug), staging (production-like, Zarinpal sandbox if available, test data, restore tests), production (live). Settings split by environment; secrets from `.env` outside Git; no environment branches in domain code.
- **Release steps:** build image tagged with Git SHA → run migrations for `aip` and `aip_private` (pre-deploy with backup taken) → collect static → restart web/worker/scheduler → health checks pass → monitor.
- **Static and media:** static served by Caddy/object storage; media per ODD-06 through the media storage abstraction. Media persistence on a named volume (if local) or object storage; never only inside a container layer.
- **SSL/TLS:** automatic certificates at Caddy; HSTS enabled after verification; HTTP redirects to HTTPS.
- **Logging:** stdout JSON logs captured by Docker driver with rotation; optional log shipper later.
- **DB connections:** persistent connections with `CONN_MAX_AGE` and health checks; connection pooling added only when connection count is a measured bottleneck.
- **Migrations:** Django migrations; `private_ledger` migrations run on its database alias; migration logs recorded.
- **Growth triggers:**
  | Trigger (measured) | Action |
  | --- | --- |
  | Web CPU sustained > 70% at peak, DB healthy | Add web workers; then add a second web host behind a load balancer (sessions in DB, cache in Redis, media external) |
  | PostgreSQL CPU/IO bottleneck or database and app competing for RAM | Move PostgreSQL to a dedicated host or managed service; change env vars only |
  | Worker CPU starving web or queue p95 latency above target | Move worker/scheduler to a separate host |
  | Single-VPS downtime unacceptable (business states an uptime requirement) | Add a second web host and externalized database; load balancer in front |
- No design for unlimited capacity. The architecture is sized for one small business and scales through these discrete steps.

---

## 21. Testing strategy (summary)

The full strategy, test ownership, and the critical invariant list are in [TEST_STRATEGY.md](TEST_STRATEGY.md). Summary:

- **Unit and domain tests** per module for pure logic (pricing, totals, rules engine, state machines, validators).
- **Integration tests** across module boundaries (checkout orchestration, payment callback flow, accounting posting, outbox handlers) against a real PostgreSQL test database.
- **Concurrency tests** for inventory reservation and payment callbacks (parallel threads/processes or transactional race harnesses), proving no oversell and no duplicate financial effects.
- **Permission and isolation tests** for every module with customer-owned data, staff role matrix, and private ledger (including a test that the default DB role cannot read `aip_private`).
- **Payment adapter contract tests** with a mock gateway for automated runs and sandbox checks for staging where available (ODD-15).
- **Localization tests** for URL routing, translation fallback, language toggle without data loss, canonical and hreflang output.
- **SEO tests** for sitemap contents, redirects, robots, structured data validity.
- **AI tests** with a fake provider: guest limit, guest-to-account handoff, retrieval permission filtering, no-write boundary, provider failure fallback, injection-resistant prompt structure, quota enforcement.
- **Accessibility and browser tests** for key flows (browse, cart, checkout, auth, admin) with automated tools plus keyboard checks; RTL and LTR snapshots; mobile and desktop viewports/device classes, screenshots, real-device checks where feasible, and the mobile acceptance strategy in TEST_STRATEGY section 8.
- **Performance tests** for page weight, request count, query counts, and Core Web Vitals budgets in a production-like build, measured separately for mobile and desktop under constrained network conditions.
- **Operational tests:** backup and restore test procedure and migration rollback check.
- Coverage is managed by risk, not by a guaranteed percentage; every critical invariant must have an automated test that fails if the invariant is broken. **These invariants must be enforced and verified by automated tests during implementation.** No application test has been written or executed in Mission A0 or A0.1; nothing in this document is a test result.

---

## 22. Risks and trade-offs

| Risk | Impact | Likelihood | Mitigation / trade-off |
| --- | --- | --- | --- |
| Open business decisions delay release (shipping, tax, DOA, legal, revenue recognition, valuation, multi-currency) | Priority A/B cannot go live on schedule | High | Ship architecture and internal modules with configurable data; gate only affected features; resolve ODD-01/02/04/12/17/23/24/25/26 early |
| Single VPS outage | Store offline | Medium | Nightly offsite backups, tested restore, documented recovery; accept downtime until business states an uptime requirement and adds second host |
| Payment provider behavior differs from docs or lacks features (BalePay, Zarinpal IRT verify unit) | Integration rework or wrong amounts | Medium | Adapter boundary, capability flags, Rial-only initial boundary, ODD-28 sandbox proof before IRT, official docs required for BalePay, code 101 correlation |
| Slow provider call holds DB locks or times out | Checkout stalls, false failures, lock queue | Medium | External calls outside transactions with timeouts; short claim/persist transactions; timeout is `unknown`; reconciliation; concurrency/timeout tests required |
| Revenue recognition or valuation policy missing or ambiguous | Wrong finance reports, legal risk | Medium | Separate capture/recognition events; defaults record receipt as advance/liability; ODD-23/24/25 decisions gate Priority B accounting |
| Oversell or double-charge under race conditions | Customer harm, financial loss | Low after controls | Row locks, constraints, idempotency, concurrency tests; hot-row contention is accepted as a known trade-off |
| Inventory quantity and breeding records diverge | Wrong stock and accounting | Medium | Inventory is single source of stock; breeding creates stock only through inventory intake; reconciliation job |
| Accounting posting lag or missed event | Wrong reports | Low | Outbox persistence, idempotent posting, daily reconciliation check, alert; reports exclude unposted events |
| Private ledger data exposure | Severe personal harm | Low–Medium | Separate database/role, module isolation, re-auth, negative tests, separate backup key; **Stage 1 residual risk**: compromised web process or host shell holds both credentials (ODD-27, ADR-013); Stage 2 separate owner-ledger process not built now |
| Product attribute value contradicts its type or uses another definition's option | Corrupt specs, wrong filters | Medium | Copied discriminator tied by composite FK, row-local CHECK on typed columns, composite option FK, unique value per product/definition; tests required |
| Mobile experience is degraded or slow compared with desktop | Lost trust and conversion | Medium | PRD-UX-04 mobile-first design, dedicated navigation, touch targets, real-device checks, separate mobile performance budgets and network profiles |
| AI hallucination or prompt injection | Bad advice, data leak attempt | Medium | Deterministic compatibility and finance; retrieval access filters; prompt structure; citations; no write tools; fallback |
| AI provider outage or cost spike | Feature unavailable, unexpected cost | Medium | Fallback message, quotas, circuit breaker, kill switch; store independent of AI |
| Persian search and typography quality | Poor UX | Medium | ODD-21 search spike; local font subsetting; early accessibility checks |
| Module boundaries erode as team adds code | Hidden coupling, future extraction harder | Medium | Import-linter contracts in CI, ownership table, code review, cross-module tests |
| Two admin experiences confuse staff | Operational errors | Medium | Django Admin restricted to system tasks; dashboard is default; role-scoped navigation and clear docs |
| Django 6.1 support ends Dec 2027 | Security exposure | Low | Planned upgrade to 6.2 LTS before launch; dependency check in Mission A1 |
| Image-heavy cinematic design vs performance budgets | Slow LCP | Medium | Variants, lazy loading, one hero preload, budgets tested; design accepts performance limits |
| New Tasks framework vs Celery choice | Rework later | Low | Outbox isolates business events; Celery can be replaced behind task interface |
| Translations incomplete when English enabled | Thin English catalog/SEO | Medium | ODD-19 fallback decision; hide untranslated items avoids mixed-language pages |
| Tax/legal requirements discovered late | Schema and flow changes | Medium | Store tax fields and currency explicitly from the start; no invented rules |

Accepted trade-offs: one VPS with a single point of failure; row-lock contention on hot products; Django 6.1 non-LTS with planned upgrade; no external search engine initially; no real-time dashboards initially; custom translation pattern instead of a third-party package.

---

## 23. Migration strategy and implementation sequence

### 23.1 Migration strategy

- Greenfield project: no legacy data migration exists.
- **Schema migrations:** standard Django migrations; expand/contract for destructive changes so one-release rollback works; constraints added with the feature; data migrations are idempotent commands where possible.
- **Private ledger migrations:** separate database alias and migration command in the deploy procedure.
- **Media provider migration:** copy job plus key-prefix update through the media module.
- **Version upgrades:** Django 6.1 to 6.2 LTS after April 2027 with deprecation warnings clean in tests; Python and dependency pins updated together.
- **Data imports (future):** any imported content enters as `draft`; any imported stock enters as an intake movement; no direct table inserts.

### 23.2 Implementation sequence and priorities

Dependencies flow from bottom layers up. Milestones are implementation missions, not part of Mission A0.

| Milestone | Scope | Priority | Key dependencies / gates |
| --- | --- | --- | --- |
| A1 — Foundation | Repository code skeleton, settings by environment, Docker Compose dev, CI with import-linter and tests, `identity` (custom user first), `core`, `audit`, `jobs` outbox (`OutboxEvent`, `jobs_outbox_event`), `observability`, `media` base, per-process DB roles (worker/scheduler without private credential) | A | ADR-000 accepted; ODD-08 accepted |
| A2 — Catalog, CMS, bilingual, SEO core, storefront shell | `catalog` with typed attributes and full integrity constraints (composite FKs, `UNIQUE (id, definition_id)`, multi-choice trigger, product-type applicability), `media` variants, `cms` page builder, translation pattern and `/fa`,`/en` routing, `seo` core, design system, mobile-first storefront pages and mobile acceptance setup | A | ODD-01 for pricing detail; ODD-17 currency (canonical integer-Rial boundary usable now); ODD-19 when English catalog is published; ODD-06 before production media; PRD-UX-04 viewport matrix and mobile/desktop budgets |
| A3 — Inventory, livestock base, shipping engine, promotions, cart, admin console | Homogeneous readiness pools, pool/unit ledger equations, reservation groups per submission, expiry with payment grace coordination, admin dashboard shell with roles, shipping classification and rules, package planning, promotions, cart, reviews/wishlist base | A | ODD-02 shipping data; ODD-07 for staging host; stock bucket, reservation-group, and grace-window invariant tests |
| A4 — Checkout, orders, payments, notifications, fulfilment | Checkout orchestration, orders lifecycle with separate financial/fulfilment/stock status, payment adapter (Zarinpal first, Rial-only initial boundary), safe retry blocking while unresolved, callback 1/2/3a/3b with capture-before-fulfilment, NOK verification, unknown-outcome reconciliation, notifications, shipments, customer account order views | A | ODD-04 tax fields; ODD-17 currency (canonical Rial boundary usable now); ODD-15 demo mode; ODD-18 BalePay only after docs; ODD-28 sandbox proof before IRT or any auto-verify assumption; ODD-05/20 for SMS/email providers |
| A5 — Hardening and launch readiness | Security controls verification, MFA, rate limits, CSP, mobile and desktop performance budget tests, accessibility audit, backups and restore test, staging rehearsal, legal configuration fields | A | ODD-07 VPS; ODD-12 legal; ODD-16 brand; ODD-19; ODD-27 accepted private-ledger residual risk; blocking release decisions resolved |
| A6 — Intelligence layer | `species`, `knowledge`, `compatibility`, `aquariums`, `assistant` gateway/conversations/RAG, SEO growth and GSC integration, SEO learning assistant | B | ODD-09 scientific review; ODD-10 AI retention; ODD-21 search spike |
| A7 — Business OS expansion | `livestock` passport, `breeding` with day-one cost facts, `support` DOA claims, `accounting` immutable ledger with deferred triggers/functional-currency trigger and reports, `reporting` BI, `private_ledger` (Stage 1, web-process credential only; Stage 2 according to ODD-27) | B | ODD-03 DOA; ODD-04/11 accounting; ODD-14 private reports; **ODD-23 revenue recognition; ODD-24 inventory valuation; ODD-25 breeding cost allocation; ODD-26 functional currency/multi-currency before accounting postings and profitability** |
| A8 — Advanced | Image analysis, advanced breeding analytics, demand forecasting, breeder tools, advanced PWA | C | Business need and separate review; must not complicate core |

Rules for sequencing:
- Priority C features do not start before Priority A is stable in production unless a specific feature is independently valuable.
- Priority B modules are designed against the interfaces defined here and must not require changes to Priority A module ownership.
- The owner private ledger and accounting are independent; either can ship first.

---

## 24. Architecture readiness verdict

**Verdict: READY WITH CONDITIONS**

What is ready after Mission A0.2:
- Module boundaries, ownership table, layer rules (L5 → L0), a complete same-layer exception table, shared kernel, cycle prevention, and allowed dependencies are defined and consistent with the diagrams. Every cross-module reference has an explicit identifier type, owner, validation, deletion behavior, and orphan handling (section 5.3).
- Product attribute integrity is implementable in PostgreSQL: `UNIQUE (id, definition_id)` makes the multi-choice composite FK valid; composite FKs enforce type, product-type applicability, and option ownership; a row-local CHECK validates typed columns; one trigger (documented timing, events, behavior, concurrency, migration, failure) is the authoritative multi-choice parent mechanism; required-at-publish and range bounds are clearly service rules (ADR-009).
- Inventory is split into homogeneous readiness pools so mixed physical batches are represented correctly; bucket equations and the movement delta table are formal; `lost_total` is a historical counter derived from movements and is never a current bucket; reservation groups are idempotent by submission key; expiry is coordinated with unresolved payments through a bounded grace window and a late capture yields `NEEDS_STOCK_RESOLUTION` (ADR-010).
- Payment flows run external provider calls outside database transactions and locks; unresolved attempts block new attempts; uncertain initiation is handled with operator evidence; callback `NOK` is verified via verify/inquiry, never trusted from query parameters; capture is recorded as a durable payment fact (step 3a) before fulfilment (step 3b); a global lock order is defined; timeouts, retries, circuit breaker, escalation, and reconciliation schedule are specified; Zarinpal behavior and sandbox tests are documented with remaining ambiguity in ODD-28 (ADR-011).
- Journal immutability, reversal triggers, deferred balance enforcement, trigger-based functional-currency enforcement (no cross-table CHECK), capture versus revenue recognition, canonical event names (`shipment.delivered`, `order.completed`, no `order.delivered`), and the integer-Rial monetary boundary are defined; day-one cost data for ODD-24/ODD-25 is specified without inventing valuation or allocation methods (ADR-012).
- Private ledger isolation claims match the real threat boundary; Stage 1 and Stage 2 privilege matrices are explicit; only the `web` process holds the private DB credential, and `worker`/`scheduler` have none (ADR-013, ODD-27).
- Mobile is a first-class product requirement (PRD-UX-04) with a full mobile information architecture, pattern rationale, measurable visual acceptance, 44×44 touch targets with justified exceptions, a 320–1440 viewport matrix, RTL/LTR criteria, separate mobile/desktop budgets including gallery/third-party/API/TBT limits, a real-device matrix, and named acceptance criteria (section 16.4, TEST_STRATEGY section 8).
- Role and capability model, AI boundaries, deployment topology, outbox contract (`OutboxEvent`, `jobs_outbox_event`, at-least-once), testing obligations, security model, and performance budgets are documented with ADRs and trade-offs.
- Critical business invariants are listed as **test obligations**; no application test has been executed.

Conditions that must be satisfied before or during implementation:
1. **Accept revised ADR-000** (Python 3.14.x with regular bugfix to Oct 2027 then source-only security to 2030; Django 6.1.x to 6.2 LTS planned April 2027; PostgreSQL 18) and run the dependency compatibility check in Mission A1 (ODD-08).
2. **Resolve release-blocking business decisions before their feature slice ships:** ODD-01 (retail vs wholesale), ODD-02 (shipping methods and coverage), ODD-04 (tax and invoice rules), ODD-12 (legal live-species rules), ODD-17 (currency unit), ODD-19 (missing-translation behavior), ODD-23 (revenue recognition trigger). These do not block the architecture or Mission A1; they block the related Priority A/B feature release.
3. **Resolve operational decisions before production provisioning:** ODD-05 (auth/SMS), ODD-06 (media storage), ODD-07 (VPS), ODD-20 (email), ODD-27 (accept Stage 1 private-ledger residual risk or fund Stage 2).
4. **Priority B gates (accounting and profitability):** ODD-04, ODD-11, ODD-23, ODD-24 (inventory valuation), ODD-25 (breeding cost allocation), ODD-26 (select single functional currency or define multi-currency); plus ODD-09 (scientific review), ODD-10 (AI retention), ODD-03 (DOA), ODD-14 (private ledger reports).
5. **Payment gate:** ODD-28 (Zarinpal IRT verify unit and auto-verify confirmation) must be verified in sandbox before any IRT request or auto-verify assumption; ODD-18 before BalePay adapter work.
6. Provide an owner-confirmed backup retention schedule and restore-test owner at deployment planning.

Items that are unclear and prevent an unconditional READY:
- Final pricing/tax/currency rules, revenue recognition trigger, valuation method, breeding cost allocation, and multi-currency scope.
- Exact shipping/legal rules for live animals and wholesale scope.
- Login factor for launch (email/password vs phone OTP).
- Scientific review ownership and AI retention policy.
- Hosting budget, media provider, and acceptance of the Stage 1 private-ledger residual risk.
- Zarinpal IRT verify unit and merchant panel auto-verify state (sandbox confirmation pending).

Mission A0.2 delivers corrected architecture documents only. No application code, models, migrations, dependencies, or infrastructure were created, and no application test was run. Implementation must not start until this architecture is reviewed and accepted; Mission A1 is ready to be reviewed after ADR acceptance and has not been started. The final closure report with full evidence is `docs/reports/MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md`.
````

---

## Part 5 — Product and mobile experience

### 5.1 Full final PRD-UX-04 (verbatim)

- **PRD-UX-04 (Confirmed, Mission A0.1 — mandatory; detailed in Mission A0.2):** Mobile is a first-class product surface, not a smaller or simplified copy of desktop. The mobile experience must be purpose-designed and visually exceptional while retaining the full core shopping and account functionality. It covers: a purpose-designed mobile information architecture and navigation (bottom navigation, drawer, full-screen search, bottom sheets, sticky purchase controls, full-screen gallery, contextual action bars, each used where it improves use); touch-first interactions with 44×44 CSS px targets where practical and justified exceptions; high-quality product and species galleries; clear product specifications and purchase controls; smooth search and filtering; cart and checkout optimized for phones; no unintended horizontal scrolling except contained carousels; full Persian RTL and English LTR support including mixed content; dark and light themes; reduced-motion behavior; measurable visual acceptance for hero, imagery, typography, hierarchy, and consistency with Hybrid Cinematic + Natural; representative viewports of 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 CSS px; mandatory real-device checks on at least one iPhone and one Android phone before public release plus CI emulation; mobile and desktop browser tests, screenshots, accessibility checks; separate mobile and desktop Core Web Vitals targets (LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1, assessed at p75 when field data exists and by lab checks during development) and independent budgets for initial JS, CSS, images, gallery, fonts, requests, third-party resources, API/HTMX response, total blocking time, and animation cost. Premium visual quality must never be achieved by unnecessarily degrading mobile performance. Full criteria: SYSTEM_ARCHITECTURE section 16.4 and TEST_STRATEGY section 8 (MOB-01..MOB-16, INV-25).

### 5.2 Full traceability entry (verbatim)

| PRD-UX-04 | Mobile is a first-class surface: mobile IA/navigation (bottom nav, drawer, full-screen search, bottom sheets, sticky controls, full-screen gallery, action bars), touch-first flows, measurable visual acceptance, 320–1440 viewports, RTL/LTR, themes, reduced motion, separate budgets and real-device checks | templates, cms, media, static | Dedicated mobile components; touch targets ≥ 44×44 CSS px (justified exceptions ≥ 24×24); mobile and desktop image variants; phone-first flows; separate mobile/desktop budgets (JS, CSS, images, gallery, fonts, requests, third-party, API, TBT, animation); real-device matrix (iPhone iOS Safari, Android Chrome, tablet, desktop); acceptance criteria MOB-01..MOB-16 in TEST_STRATEGY section 8 | A | ADR-002, ADR-016 | Every MOB criterion passes at 320/360/375/390/430/768/1024/1280/1440; no unintended horizontal scroll; RTL/LTR mirroring and bidi correct; both themes pass contrast; mobile and desktop CWV/budgets measured separately pass; mandatory real-device pass recorded (or its absence recorded) | Mobile browser/device matrix tests, screenshots, a11y checks, INV-25 and MOB-01..MOB-16 (TEST_STRATEGY section 8) |

### 5.3 Mobile information architecture and patterns

- **Pattern use:** bottom navigation for the five primary destinations (Home, Categories, Search, Cart, Account); drawer for secondary/account links and language/theme; full-screen search from the header; bottom sheets for filters/sort/share/review actions; sticky purchase controls on product detail and cart/checkout for thumb reach; full-screen gallery viewer; contextual action bar for order/cart actions. Each pattern is tied to a usability need, not used decoratively.
- **Flows:** Home → category discovery → product → cart → checkout → payment result → order tracking; plus search/filter, auth, knowledge center, AI assistant. Detailed behavior is in SYSTEM_ARCHITECTURE section 16.4 (Part 4).

### 5.4 Visual acceptance (measurable)

Hero: one cinematic image per page, subject visible in first viewport, image within mobile budget, contrast overlay (4.5:1 body, 3:1 large text). Product/species imagery: real photos, consistent aspect ratio, no stretch/pixelation, eager first image sized to viewport. Category discovery: real imagery and labels; five initial categories reachable in two taps. Typography: per-script fonts, min 16 px body, line height 1.5–1.7, no clipped Persian descenders/ZWNJ issues, defined type scale. RTL: mirrored navigation/alignment/icons/galleries/sliders/swipe, bidi-correct mixed content, no untranslated LTR fragments. Dark/light: contrast targets on all key templates, no theme flash/layout shift. Motion: opacity/transform 150–300 ms, `prefers-reduced-motion`, no blocking/layout shift. Hierarchy/consistency: one h1, spacing scale, one primary action per screen, shared component library, design review against Hybrid Cinematic + Natural.

### 5.5 Interaction quality

- Touch targets **≥ 44×44 CSS px** with spacing for important actions; justified exceptions only for inline text links/breadcrumbs, minimum 24×24 (WCAG 2.2 AA), listed in the frontend checklist.
- Primary purchase actions thumb-reachable in lower half; gallery swipe plus buttons and keyboard; no hover-only function; correct `type`/`inputmode`/`autocomplete`/`enterkeyhint`; inline validation + error summary focus; optimistic cart updates only when safe with rollback; duplicate tap guard; destructive actions confirm/undo; sticky bars respect keyboard/safe areas; accessibility criteria in section 16.4.

### 5.6 Responsive viewport matrix

| Width (CSS px) | Class | Expected behavior |
| --- | --- | --- |
| 320 | Small phone (minimum) | single column, no horizontal scroll, max 2-col product grid, 44 px targets |
| 360 | Standard phone | primary mobile target; bottom nav; 2-col grid; sticky bar |
| 375 | iPhone SE/mini class | same with safe-area handling |
| 390 | Standard modern phone | same; gallery/filter sheets |
| 430 | Large phone | larger cards; safe-area sticky controls |
| 768 | Tablet portrait | 2–3 col grid; optional side filters; nav may move top |
| 1024 | Tablet landscape/small laptop | 3-col grid; side filters; drawer for secondary |
| 1280 | Desktop | full header/nav; multi-column home/product |
| 1440 | Large desktop | max-width container; larger hero within desktop budget |

Reference devices 360×640 and 390×844; 320 is the minimum with no horizontal scroll (only contained carousels/gallery may scroll).

### 5.7 RTL/LTR criteria

Test full mobile experience in Persian RTL and English LTR: navigation direction, text alignment, form fields, numbers/currency (locale digits, unit label, no bidi errors), galleries, directional icons, buttons, swipe direction, breadcrumbs, sticky controls, mixed Latin/Persian content. Implementation uses `dir`, CSS logical properties, mirrored directional icons, bidi isolation; not a single `direction: rtl` rule.

### 5.8 Performance budgets (mobile and desktop, independent)

Core Web Vitals both classes: LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 (p75 field when available; lab during development). Additional budgets are in SYSTEM_ARCHITECTURE section 19.1 (Part 4), including JS, CSS, hero, gallery first image, in-content images, fonts, initial requests, third-party resources (0 initially), TBT, interaction response, API/HTMX p95, server p95, checkout p95, query counts, outbox lag, task latency, expiry delay. Payload domains separated: initial payload, below-the-fold media, gallery images, third-party resources.

### 5.9 Browser/device acceptance matrix

- CI emulation: Chromium (Android Chrome class), WebKit (iOS Safari class), Firefox, desktop Chrome at widths 320/360/375/390/430/768/1024/1280/1440; Slow 4G/Fast 3G and constrained CPU for mobile.
- **Mandatory real-device checks before public release:** at least one representative iPhone (iOS Safari) and one Android phone (Android Chrome): touch feel, sticky bar, gallery swipe, Persian typography, checkout redirect/return, payment result, theme switch. If unavailable, the release record states that; no claim of real-device verification.

### 5.10 Test requirements

`TEST_STRATEGY.md` section 8 (Part 7): acceptance criteria **MOB-01..MOB-16** and **INV-25**, covering navigation, category discovery, search, filtering, gallery, purchase, cart, auth, checkout, payment result, order tracking, AI assistant, RTL/LTR, accessibility, performance, visual regression.

### 5.11 Remaining mobile risks

Premium cinematic imagery vs mobile payload; Persian font/bidi quality; sticky bars overlapping virtual keyboard; touch-target exceptions for inline links; real-device availability for release gates; animation cost on low-end phones; gallery performance for image-heavy species/products. Each has a named test or release check; none is verified yet (no UI exists).

---

## Part 6 — Open decisions (verbatim)

The complete current `docs/architecture/OPEN_DECISIONS.md` follows. All ODD-23 to ODD-28 remain **Open**; none was closed in Mission A0.2.

````markdown
# Open Decisions Register

- **Date opened:** 2026-12-15
- **Last revised:** 2026-12-15 (Mission A0.2 — updated ODD-17/23/24/25/26/27/28 with the canonical integer-Rial boundary, canonical accounting events, day-one cost capture, least-privilege private-ledger credentials, and Zarinpal inquiry/refund sources; all ODD-23 to ODD-28 remain open)
- **Owner of resolution:** Product owner (business decisions), technical lead (technical decisions)

These decisions are unresolved. The architecture does not invent answers for them. Each entry records what is known, what is unknown, options, risks, next action, and the phase it blocks.

**Blocking levels:**
- **Blocks implementation start:** a mission cannot start until this is decided or accepted.
- **Blocks architecture-level module start:** a module or feature slice in Priority A/B cannot be completed without this.
- **Blocks release:** work can start with configuration placeholders, but the feature cannot go live.
- **Deferrable:** no Priority A work is blocked. Resolve before the named phase.

Cross-reference: requirement IDs come from [PRODUCT_BASELINE.md](../product/PRODUCT_BASELINE.md). Temporary technical assumptions are marked `A-nn` in [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md#18-assumptions).

---

## A. Business-owner decisions

### ODD-01 — Retail-only versus wholesale
- **Status:** Open
- **Known:** Store sells live animals and aquariums to retail customers. Accounts are required for purchase.
- **Unknown:** Whether B2B/wholesale pricing, minimum order quantities, or business accounts are in scope.
- **Options:** (a) Retail only; (b) retail plus wholesale price lists and account tiers; (c) retail now with a price-list concept reserved.
- **Risks:** Adding wholesale later touches pricing, promotions, tax, and checkout. Not adding it early is cheap to model because pricing is already a service.
- **Next action:** Owner decides. If (b), add a pricing-tier decision before the catalog pricing slice.
- **Blocks:** Catalog pricing slice design detail (blocks release). Does not block architecture.

### ODD-02 — Shipping methods, providers, and geographical coverage
- **Status:** Open
- **Known:** Candidate methods: Tehran courier for eligible live animals, pickup, dedicated aquarium delivery, separate equipment/accessories methods. Zones, prices, limits, days, seasonal rules are admin-configurable.
- **Unknown:** Providers, covered cities, price model, weight and size rules, delivery time windows, seasonal restrictions.
- **Options:** Configurable Shipping Engine with admin data only (no external provider API at first); later add provider integrations.
- **Risks:** Shipping rules built on invented data are wrong. No live-animal shipping can go live until this is decided.
- **Next action:** Owner provides the method list, zones, prices, and eligibility rules as a data table. Architecture supports this without code changes.
- **Blocks:** Shipping engine live configuration, checkout release (blocks release). Does not block shipping engine core design.

### ODD-03 — DOA (dead-on-arrival) and compensation policy
- **Status:** Open
- **Known:** DOA claims module is required (Priority B). A claim can reference a shipment item, photos, and inventory loss.
- **Unknown:** Claim window, evidence required, refund/replacement policy, who approves.
- **Options:** (a) Replacement only; (b) refund to store credit; (c) money refund; (d) per-item policy.
- **Risks:** Policy drives refund flow, accounting reversal, and customer messaging. Accounting impact differs per option.
- **Next action:** Owner writes the policy. Until then, build the claim intake and evidence storage only.
- **Blocks:** DOA compensation automation, refund-to-claim linkage (deferrable until Priority B).

### ODD-04 — Pricing, taxes, and applicable charges
- **Status:** Open
- **Known:** Prices are shown and charged in the store. Zarinpal documents `amount` in IRR or IRT. Tax rules are not stated.
- **Unknown:** Whether VAT or other charges apply, how they are displayed, invoice requirements, rounding rules.
- **Options:** (a) Tax-inclusive prices with a single configured rate; (b) tax-exclusive with a separate line; (c) no tax line initially.
- **Risks:** Tax logic invented in code can cause legal and accounting errors. Money calculations must record tax explicitly per line.
- **Next action:** Owner or accountant provides tax treatment and invoice fields. Store tax fields on order lines even if zero.
- **Blocks:** Checkout totals, invoice design, and accounting tax postings (blocks release). Financial ledger reserves a tax account but does not define rates.

### ODD-05 — Authentication and SMS verification provider
- **Status:** Open
- **Known:** Registration is required for purchase. Iranian market. SMS provider is not named.
- **Unknown:** Whether phone number is required, whether SMS OTP is used for registration/login, which provider (cost, delivery rate).
- **Options:** (a) Email + password, optional phone; (b) phone + OTP primary; (c) both, configurable.
- **Risks:** Provider selection changes the identity module flows. SMS cost and failure behavior affect login availability.
- **Next action:** Owner decides login method and chooses a provider after checking current pricing and API docs.
- **Blocks:** Identity module login flows beyond email/password (blocks release of phone verification). Architecture is neutral: provider is behind a `NotificationChannel` interface.

### ODD-06 — Media storage and CDN provider
- **Status:** Open
- **Known:** Media library requires variants, metadata, usage, and rights. Storage provider and CDN are open.
- **Unknown:** Local disk versus S3-compatible object storage, CDN provider availability inside Iran, cost, upload limits.
- **Options:** (a) S3-compatible object storage with CDN; (b) VPS disk with a local image optimizer; (c) provider-native image service.
- **Risks:** Local disk ties media to one server and complicates backup. Choosing a provider with poor reachability inside Iran hurts page speed, especially on mobile networks.
- **Next action:** Owner tests candidate providers from Iran and confirms budget.
- **Blocks:** Production media configuration and performance budget sign-off (blocks release). The media module uses a storage abstraction (ADR-016), so development is not blocked.

### ODD-07 — VPS budget and specifications
- **Status:** Open
- **Known:** The target is a single VPS with Docker Compose. No size or budget is fixed.
- **Unknown:** vCPU, RAM, disk, bandwidth, provider location, budget per month.
- **Options:** Any Docker-capable Linux VPS with at least the capacity to run PostgreSQL, Redis, web, worker, scheduler, and reverse proxy.
- **Risks:** Undersized RAM causes database and worker contention. Over-sized hosting wastes money.
- **Next action:** Owner sets a monthly budget. Technical lead sizes after staging load test.
- **Blocks:** Production provisioning (blocks release). Development and staging can run on a smaller host.

### ODD-09 — Scientific sources and review process
- **Status:** Open
- **Known:** Knowledge content and species profiles need sources, scientific review, human approval, and review dates.
- **Unknown:** Who is the reviewer, which sources are accepted, review frequency, citation format, disclaimer text.
- **Options:** (a) Owner as reviewer with a named source list; (b) external aquatics expert reviewer; (c) two-tier: owner approves, expert spot-checks.
- **Risks:** Without defined review, the platform cannot claim reviewed guidance and could publish harmful advice.
- **Next action:** Owner defines reviewer role and an initial accepted-source list.
- **Blocks:** Publishing any knowledge article or species profile as reviewed (blocks Priority B release). Content models are not blocked.

### ODD-10 — AI conversation retention and deletion
- **Status:** Open
- **Known:** Guest and user conversations are stored server-side. Privacy controls are required.
- **Unknown:** Retention period, deletion on request, whether guest conversations expire, data sent to external LLM providers and its storage policy.
- **Options:** (a) Keep 90 days then purge; (b) keep until user deletes; (c) detailed retention per actor type; (d) default purge with owner exception.
- **Risks:** Storing personal data in prompts or conversations longer than needed creates privacy exposure.
- **Next action:** Owner decides with legal input if required. Implement a configurable retention job from the start; set default to shortest reasonable option only after decision.
- **Blocks:** AI conversation production release (blocks release of AI). AI gateway design is not blocked.

### ODD-11 — Accounting record retention
- **Status:** Open
- **Known:** Financial records are immutable/auditable.
- **Unknown:** Legal retention period, required invoice fields, archival format.
- **Options:** Keep indefinitely; keep N years online and archive rest.
- **Risks:** Deleting records too early can violate obligations; keeping too much increases storage and privacy risk.
- **Next action:** Owner or accountant sets the period. The ledger is append-only, so retention only affects archival and purge tooling.
- **Blocks:** Accounting archival tooling (deferrable to Priority B).

### ODD-12 — Legal requirements for selling and shipping live species
- **Status:** Open
- **Known:** Live shrimp and fish are sold in Iran. Legal rules are not stated.
- **Unknown:** Permits, age limits, shipping restrictions, animal welfare claims, consumer return rights, distance-selling rules, Enamad requirements.
- **Options:** Owner obtains local legal advice and records the rules as admin configuration (shipping restrictions, disclaimers).
- **Risks:** Unchecked legal requirements can block operations or create liability.
- **Next action:** Owner confirms requirements before enabling live-animal sales. System supports configurable restrictions and disclaimers; it does not invent legal text.
- **Blocks:** Live-animal public release (blocks release). Not blocking architecture.

### ODD-13 — Open-source license and media licensing model
- **Status:** Open
- **Known:** Repository is public. Media library stores rights and licensing info.
- **Unknown:** Code license, rules for contributed photos, whether product photos may be reused.
- **Options:** Proprietary with public documentation; standard open-source license (e.g., MIT/Apache-2.0); source-available license.
- **Risks:** Public repository without a license is legally ambiguous for contributors.
- **Next action:** Owner adds a LICENSE file and a media rights policy. README states license is not chosen.
- **Blocks:** Accepting external contributions (deferrable). Not blocking implementation.

### ODD-14 — Owner private ledger reporting requirements
- **Status:** Open
- **Known:** Private ledger holds personal investments, withdrawals, transactions, accounts, assets, liabilities, and private reports. Owner-only.
- **Unknown:** Exact reports, account types, currencies, whether multi-currency is needed, asset valuation method.
- **Options:** Minimal manual ledger first; full portfolio reporting later.
- **Risks:** Over-building before needs are known. The isolation design is fixed in ADR-013 (Stage 1 residual risk in ODD-27).
- **Next action:** Owner lists required reports and account types before Priority B private ledger implementation.
- **Blocks:** Private ledger implementation (deferrable; Priority B). Isolation architecture is complete.

### ODD-16 — Final brand name and domain
- **Status:** Open
- **Known:** Working name "Aquatic Intelligence Platform". Primary brand language is Persian and English.
- **Unknown:** Final name, domain, logo, brand voice.
- **Options:** Keep working name until launch; choose brand before public launch.
- **Risks:** Name changes touch templates, SEO metadata, email templates, and canonical URLs. Keep brand strings configurable in the CMS/platform config.
- **Next action:** Owner chooses before public launch.
- **Blocks:** Final public launch (blocks release); not blocking architecture.

### ODD-17 — Store currency unit and display
- **Status:** Open
- **Known:** Zarinpal documents IRR and IRT. Iranian retail commonly displays Toman.
- **Unknown:** Currency code for storage, display currency, rounding rule.
- **Options:** Store amounts in a base unit (IRR) with an explicit currency field; display in Toman or Rial by config.
- **Known architecture boundary (Mission A0.2):** canonical money is non-negative integer **Rial** with `currency_code = 'IRR'` on every amount; Toman is a display denomination only (1 Toman = 10 Rial) applied by one shared formatter; prices must be whole Toman (multiple of 10 Rial); no module converts silently. **ODD-17 remains open** for the owner to confirm storage/display preference; the canonical boundary is the only enabled configuration until confirmed. ODD-17 and ODD-26 share this representation and do not conflict (SYSTEM_ARCHITECTURE section 8.1).
- **Risks:** Mixing IRR and IRT silently causes 10x price errors. Every stored money value must carry an explicit unit.
- **Next action:** Owner confirms display preference (Rial or Toman) and accepts the canonical integer-Rial storage. Architecture requires explicit currency code regardless.
- **Blocks:** Catalog pricing and payment amount formatter (blocks release). Money type design is defined and safe to implement under the canonical boundary.

### ODD-19 — Missing-translation fallback behavior
- **Status:** Open
- **Known:** Persian and English are first-class. English can be disabled without deleting translations.
- **Unknown:** When English is enabled but an English translation is missing, should the page show Persian content, hide the item, or show an "untranslated" state.
- **Options:** (a) Hide item in missing language; (b) show fallback language with notice and canonical to fallback; (c) require translation before publish.
- **Risks:** Wrong fallback creates duplicate content for SEO. Hiding reduces catalog size in English.
- **Next action:** Owner and SEO technical lead decide. Temporary assumption A-02 applies until then.
- **Blocks:** English catalog publication (blocks release). Data model is not blocked.

### ODD-20 — Transactional email and notification provider
- **Status:** Open
- **Known:** Notifications module exists. Order and payment messages need email and possibly SMS.
- **Unknown:** SMTP provider, sender domain, deliverability setup (SPF/DKIM/DMARC), template languages.
- **Options:** Transactional email provider with API, or VPS SMTP relay, plus SMS provider from ODD-05.
- **Risks:** Poor deliverability causes missed order updates. Sending domain setup must happen before launch.
- **Next action:** Owner picks a provider after checking delivery to Iranian mailboxes and budget.
- **Blocks:** Transactional email go-live (blocks release). Notification interface is provider-neutral.

### ODD-23 — Revenue recognition trigger and accounting policy
- **Status:** Open (business-owner and accounting reviewer decision; **not** resolved by architecture)
- **Known:** Payment capture is a verified receipt of money. It is not automatically revenue. The ledger design separates authorization, capture/receipt, customer advance/liability, revenue recognition, COGS, refund, gateway fee, settlement, and reversal (ADR-012). Canonical delivery facts are `shipment.delivered` (per partial shipment with delivered line quantities) and `order.completed` (all lines delivered); `order.delivered` is not a canonical event. The posting handler selects the event according to the chosen ODD-23 policy.
- **Unknown:** The point at which revenue and cost of goods sold are recognized (for example at verified capture, order completion, shipment/delivery, or another policy point); treatment of partial shipments, cancellations/returns, and DOA; whether the business needs a formal accrual policy or cash-basis reporting; whether the owner wants gross or net presentation of gateway fees.
- **Options:** (a) Recognize revenue and COGS at delivery (default accounting-sound option pending advice); (b) recognize at order completion; (c) recognize at verified capture if the owner and accountant confirm that fits the business; (d) another documented policy. The chosen rule must be written down and reviewed by the owner/accountant.
- **Risks:** Recognizing revenue at capture could misstate liabilities before delivery; delaying recognition without a policy could make reports misleading. The default before the decision records capture as clearing vs customer advance/liability and does not recognize revenue.
- **Next action:** Owner confirms the policy with an accounting reviewer and records the rule (including partial shipment/refund handling). Implementation maps the rule to posting handlers; no rate or policy is invented in code.
- **Impacts / blocks:** `payments` emits `payment.captured`; `accounting` posting rules, revenue/COGS/advance accounts, trial balance and P&L reports, `reporting` revenue and profitability, and the **Priority B accounting phase (A7)** depend on it. Checkout/payment capture (Priority A) can record receipts without recognizing revenue. Tax treatment remains ODD-04.

### ODD-24 — Inventory valuation and COGS cost method
- **Status:** Open (business-owner and accounting reviewer decision)
- **Known:** Inventory has unit cost references from intake and movements for sale, mortality, and loss. Priority B reports need inventory value, COGS, batch profitability, and capital tied up in inventory.
- **Unknown:** Valuation method for stock pools and individual animals: FIFO, weighted average, or specific identification (possibly different per product class, for example individual bettas vs batch shrimp). Treatment of freight/raising costs in unit cost and of write-downs.
- **Options:** (a) FIFO per item/batch; (b) weighted average per product/batch; (c) specific identification for individually tracked animals and a batch method for pools; (d) mixed by product type with a documented rule.
- **Risks:** Choosing a method after implementation can invalidate historical COGS and margin reports. Mixed methods need explicit rules and consistency.
- **Day-one data capture (A0.2):** intake unit cost and `cost_source`, movement `unit_cost_rial`/`cost_total_rial`, batch reference, mortality quantity and cost evidence, and cost provenance are captured from day one (ADR-012). No FIFO/weighted-average/specific-identification calculation is implemented before this decision.
- **Next action:** Owner and accounting reviewer select a method per inventory shape before accounting postings and profitability reports are built.
- **Impacts / blocks:** `inventory` cost movement records and cost layers, `accounting` COGS and inventory valuation postings, `reporting` stock value and margin, and **Priority B accounting phase (A7)**. Until decided, cost is stored on intake/movements but valuation reports remain blocked/flagged.

### ODD-25 — Breeding cost allocation and mortality allocation
- **Status:** Open (business-owner and accounting reviewer decision)
- **Known:** Breeding records raising costs, water parameters, population estimates, and mortality per cycle/batch. Saleable batches enter inventory through intake.
- **Unknown:** How shared breeding costs (food, water, electricity, equipment, labor, quarantine) are allocated to batches; how mortality is treated in cost per surviving animal (absorbed by survivors, expensed as wastage, or split by policy); how colonies with multiple batches and culls are handled.
- **Options:** (a) Direct batch costing plus an explicit allocation basis for shared costs (for example population or tank-days); (b) standard cost per batch with variance; (c) expense breeding costs as incurred and use a simple average for inventory intake; (d) another documented method. Mortality treatment must be stated separately.
- **Risks:** An invented allocation can distort batch profitability and inventory cost. Mortality double counting (cost and lost units) is possible without a rule.
- **Day-one data capture (A0.2):** `BreedingCost` records date, category, amount in integer Rial, direct/shared flag, allocation-basis placeholder (nullable, not applied), batch/cycle association, evidence attachment, and actor; population estimates are kept for future allocation bases. No allocation is computed before the decision (ADR-012).
- **Next action:** Owner defines a defensible allocation method with the accounting reviewer and records it before breeding profitability or inventory cost capitalization is built.
- **Impacts / blocks:** `breeding` cost records, `inventory` intake unit cost, `accounting` breeding cost/mortality postings, `reporting` breeding and batch profitability, and **Priority B phase (A7)**.

### ODD-26 — Functional currency and multi-currency support
- **Status:** Open (business-owner and accounting reviewer decision; distinct from ODD-17 storage/display unit)
- **Known:** The ledger design has one functional currency. ODD-17 decides the store currency unit and display (IRR/IRT). Payment providers may charge in IRR/IRT. The business may buy equipment or supplies in another currency.
- **Unknown:** Whether the accounting ledger must support foreign-currency transactions (for example purchases in USD/EUR or assets valued in another currency) in addition to one functional currency, or only one functional currency for the initial years.
- **Options:** (a) One functional currency only; all transactions are recorded in it and foreign-currency purchases are converted by an explicit manual rate before entry; (b) multiple transaction currencies with one functional currency: store transaction amount, functional amount, exchange rate, rate date, and a gain/loss account, with balancing rules; (c) full multi-currency reporting and remeasurement (out of initial scope).
- **Risks:** Leaving this implicit causes wrong conversions or a schema retrofit. Multi-currency needs rate sources and date rules that are not defined.
- **Next action:** Owner and accounting reviewer select (a) or (b) before accounting implementation. **Initial safe boundary:** only functional-currency (`IRR`) postings are accepted; `currency_code` is copied to every entry/line from `LedgerConfig` and enforced by a BEFORE INSERT trigger; any non-functional currency is rejected until this decision is recorded.
- **Integration with ODD-17:** ODD-17 decides store display/storage confirmation; the canonical stored money is already integer Rial (IRR) with explicit currency code (SYSTEM_ARCHITECTURE section 8.1). ODD-26 decides whether foreign-currency ledger postings are ever needed.
- **Impacts / blocks:** `accounting` journal schema and posting rules, `reporting` reports, payment/currency conversion boundaries, and **Priority B accounting phase (A7)**.

---

## B. Technical decisions

### ODD-08 — Final Django, Python, and dependency versions
- **Status:** Open (technical recommendation exists)
- **Known:** Verified 2026-12-15: Django 6.1 is current stable (security to Dec 2027); Django 6.2 LTS is planned for April 2027 (extended support to April 2030); Django 5.2 LTS is supported to April 2028. Python 3.14 is in **bugfix** status: regular bugfix releases run about 24 months, final regular bugfix 3.14.16 expected 2027-10-05, then source-only security releases to **October 2030** (PEP 745 and devguide). Python 3.15 was released 2026-10-09 (bugfix to 2028, end of life 2031-10). PostgreSQL 18 is supported to 2030-11-14; PostgreSQL 19.0 was released 2026-11-19 with no patch history.
- **Unknown:** Acceptance of the recommendation (Python 3.14.x + Django 6.1.x, upgrade to 6.2 LTS) and pinning of third-party packages at implementation time.
- **Options:** See revised ADR-000.
- **Risks:** Choosing a non-LTS release without a planned LTS upgrade path loses security support. Misreading the Python lifecycle table's end-of-life (2030) as the end of bugfix support would hide the October 2027 phase change.
- **Next action:** Approve revised ADR-000 in architecture review; pin exact patch versions in Mission A1.
- **Blocks:** Implementation start (Mission A1). Recommendation is usable now.

### ODD-15 — Payment integrations in demo mode: mocks or staging providers
- **Status:** Open
- **Known:** Zarinpal documents a sandbox host (`sandbox.zarinpal.com`). BalePay web wallet test tokens are mentioned by third-party packages, not confirmed by official docs.
- **Unknown:** Whether staging uses Zarinpal sandbox, a local mock gateway, or both.
- **Options:** (a) Deterministic local mock gateway for automated tests plus Zarinpal sandbox for manual staging; (b) sandbox only; (c) live credentials in staging.
- **Risks:** Live credentials in staging can move real money. Mocks do not prove provider protocol compatibility.
- **Next action:** Approve option (a): mock for automated tests, sandbox for staging verification where available.
- **Blocks:** Payment test strategy details; not blocking architecture.

### ODD-18 — BalePay official capabilities
- **Status:** Open
- **Known:** BalePay is a candidate gateway. Mission A0/A0.1 did not find official BalePay merchant API documentation. Third-party packages describe Bale wallet invoice and test-wallet flows.
- **Unknown:** Official API endpoints, signature/webhook verification, refund support, settlement reporting, sandbox availability, amount units.
- **Options:** (a) Integrate Zarinpal first; (b) confirm BalePay commercial terms and official docs, then add adapter.
- **Risks:** Building against reverse-engineered behavior is unsafe. No BalePay capability is assumed in this architecture.
- **Next action:** Owner obtains official documentation from BalePay before any adapter work.
- **Blocks:** BalePay adapter (not blocking Zarinpal). Payment abstraction is not blocked.

### ODD-21 — Search implementation
- **Status:** Open (temporary technical assumption A-06)
- **Known:** Catalog filtering, knowledge search, and AI retrieval need search.
- **Unknown:** Whether PostgreSQL full-text search is sufficient for Persian and English at launch, or an external search engine is needed later.
- **Options:** (a) PostgreSQL full-text search with language configuration and trigram support; (b) external search engine added later if volume requires.
- **Risks:** Persian full-text quality in PostgreSQL needs testing. Adding external search later increases operations.
- **Next action:** Technical lead runs a Persian search quality spike in Mission A1/A2 before committing.
- **Blocks:** Search quality acceptance (not blocking architecture).

### ODD-22 — Audit log retention and access policy
- **Status:** Open
- **Known:** Audit logging covers security and business-sensitive actions.
- **Unknown:** Retention period, whether audit logs are visible to administrators or only the owner, whether exports are allowed.
- **Options:** Owner-and-administrator read, owner-only read, retention from 1 year to indefinite.
- **Risks:** Audit logs contain personal data and security details. Over-broad access weakens the control.
- **Next action:** Owner decides in review.
- **Blocks:** Audit log export/UI policy (deferrable). Audit writing starts with implementation.

### ODD-27 — Owner private ledger isolation stage and residual risk acceptance
- **Status:** Open (technical design fixed in ADR-013; owner decision required on residual risk/stage)
- **Known:** Stage 1 uses a separate database `aip_private` and separate DB role. **Only the `web` process holds the private DB credential** (it serves `/owner/ledger/`); `worker` and `scheduler` have no private credential and no private connection alias; backup and migration steps use separate credentials/keys. That protects against business-role SQL, cross-module ORM queries, ordinary business-credential leaks, business-only dump restores, and direct private access from a compromised worker/scheduler. It does **not** protect against full `web`-process compromise/RCE or deployment shell/host compromise. Stage 2 is a separate owner-ledger process/service with independent credentials and a restrictive network boundary; it is not built now.
- **Unknown:** Whether the owner accepts the Stage 1 residual risk for launch, or requires Stage 2 before the private ledger goes live; who has host/deployment access and how secrets are held.
- **Options:** (a) Accept Stage 1 residual risk with documented mitigations (owner-only route, re-auth, MFA, least-privilege containers, restricted SSH, separate backup keys, monitoring) and keep Stage 2 as a planned upgrade; (b) build Stage 2 before private ledger production use; (c) do not launch the private ledger until Stage 2 exists.
- **Risks:** Treating Stage 1 as full isolation creates false confidence. Stage 2 adds deployment cost and operations for a single user.
- **Next action:** Owner reviews ADR-013 and THREAT_MODEL T-02/T-24/T-26/T-27/T-28 and records the chosen option and acceptance in the architecture review.
- **Impacts / blocks:** Private ledger implementation/release (Priority B) and production acceptance for that module. Stage 1 remains the documented current design; it is not presented as complete process isolation.

### ODD-28 — Zarinpal IRT verify amount unit and auto-verify confirmation
- **Status:** Open (technical/provider contract verification)
- **Known:** Official Zarinpal request docs accept optional `currency` IRR (default) or IRT; the SDK request page states amount is in Rial; the verify docs describe `amount` as **in Rial** and list no `currency` field. Official docs also state that if the wallet transaction is successful, verify returns code 100 once and code 101 on repeated verify, and that the merchant panel auto-verify setting (or request `metadata.auto_verify`) can change who performs bank validation. Official docs also document status inquiry (`VERIFIED`, `PAID`, `IN_BANK`, `FAILED`, `REVERSED`) and refund (`PAYA`/`CARD`, refund status inquiry `SUCCESS`/`PENDING`/`FAILED`). Sources and check date (2026-12-15) are in ADR-011.
- **Unknown:** Whether a request sent with `currency: "IRT"` and a Toman amount must be verified with the same Toman amount or with the 10× Rial amount; how the merchant's actual panel auto-verify setting behaves with the verify endpoint and 101; exact sandbox host current endpoints.
- **Options:** (a) Keep the safe initial boundary: send `currency: "IRR"` and amounts in Rial for both request and verify; (b) after sandbox proof, allow IRT requests with the verified verify rule. Either way, the adapter stores expected provider amount/currency on the attempt and correlates before accepting 100/101.
- **Risks:** Sending a Toman value to a Rial verify field can produce error -50 after the payer was charged and leave an uncaptured payment; assuming auto-verify behavior can mis-handle 101. Not inventing an answer avoids these errors.
- **Next action:** Run the sandbox contract scenarios listed in ADR-011 (with test credentials, not live payments), record observed request/verify amounts and 100/101 behavior for IRR and IRT and for auto-verify on/off, then close this decision. No live provider call was made in Mission A0.1.
- **Impacts / blocks:** Zarinpal adapter configuration and payment tests (Priority A release gate for IRT requests or enabling auto-verify assumptions). The Rial-only boundary is usable for implementation and mock tests.

---

## Summary: blocking classification

| ID | Topic | Type | Blocking level |
| --- | --- | --- | --- |
| ODD-08 | Django/Python versions (recommendation exists) | Technical | Must be accepted to start Mission A1 |
| ODD-01 | Retail vs wholesale | Business | Blocks release of pricing slice |
| ODD-02 | Shipping methods and coverage | Business | Blocks release of checkout/shipping |
| ODD-03 | DOA policy | Business | Deferrable (Priority B) |
| ODD-04 | Tax and charges | Business | Blocks release of checkout/accounting |
| ODD-05 | Auth and SMS provider | Business | Blocks phone verification release |
| ODD-06 | Media storage and CDN | Business | Blocks release (media config) |
| ODD-07 | VPS budget and size | Business | Blocks production provisioning |
| ODD-09 | Scientific review process | Business | Blocks Priority B reviewed content |
| ODD-10 | AI retention and deletion | Business | Blocks AI release |
| ODD-11 | Accounting retention | Business | Deferrable (Priority B) |
| ODD-12 | Live-species legal rules | Business | Blocks live-animal release |
| ODD-13 | License and media rights | Business | Deferrable |
| ODD-14 | Private ledger reporting | Business | Deferrable (Priority B) |
| ODD-15 | Demo/staging payment mode | Technical | Not blocking |
| ODD-16 | Brand name and domain | Business | Blocks public launch |
| ODD-17 | Currency unit | Business | Blocks checkout release |
| ODD-18 | BalePay capabilities | Technical | Not blocking Zarinpal; blocks BalePay adapter |
| ODD-19 | Translation fallback | Business | Blocks English catalog release |
| ODD-20 | Email provider | Business | Blocks email go-live |
| ODD-21 | Search implementation | Technical | Not blocking architecture |
| ODD-22 | Audit retention and access | Technical | Deferrable |
| ODD-23 | Revenue recognition trigger | Business (owner + accounting reviewer) | Blocks Priority B accounting/profitability (A7); capture can proceed without recognition |
| ODD-24 | Inventory valuation/COGS method | Business (owner + accounting reviewer) | Blocks Priority B accounting/profitability (A7) |
| ODD-25 | Breeding cost and mortality allocation | Business (owner + accounting reviewer) | Blocks Priority B breeding profitability/costing (A7) |
| ODD-26 | Functional currency / multi-currency | Business (owner + accounting reviewer) | Blocks foreign-currency postings and A7 accounting design; single-currency boundary safe now |
| ODD-27 | Private ledger isolation stage / residual risk | Technical + owner acceptance | Blocks private ledger production use/release (Priority B) |
| ODD-28 | Zarinpal IRT verify unit and auto-verify | Technical / provider contract | Blocks IRT requests and any auto-verify assumption; Rial-only boundary safe now |
````

---

## Part 7 — Security and reliability (verbatim)

### 7.1 Threat model (complete)

````markdown
# Threat Model

- **Scope:** Aquatic Intelligence Platform — Django storefront, custom admin dashboard, Django Admin, background workers, PostgreSQL (business and private), Redis, single-VPS deployment, AI integration, payment integrations.
- **Date:** 2026-12-15
- **Status:** Design-phase threat model. Controls are planned; none are tested in production.
- **Method:** Asset-based analysis with realistic attack scenarios. Not a generic checklist.
- **Related:** [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) section 17, [ADR-013](ADRs/ADR-013-owner-private-ledger-isolation.md), [ADR-014](ADRs/ADR-014-ai-provider-secrets.md), [ADR-015](ADRs/ADR-015-rag-permission-retrieval.md).

This model does not claim the platform is secure because controls are written here. Security depends on implementation and verification (see [TEST_STRATEGY.md](TEST_STRATEGY.md)).

---

## 1. Assets

| ID | Asset | Sensitivity |
| --- | --- | --- |
| AS-01 | Customer accounts, passwords, sessions, contact and address data | High (personal data) |
| AS-02 | Customer orders, payments, aquarium profiles, AI conversations | High (personal and commercial) |
| AS-03 | Owner private ledger data (personal finances) | Critical |
| AS-04 | Business accounting records and reports | Critical |
| AS-05 | Inventory integrity and stock ledger | High |
| AS-06 | Price, discount, and order totals integrity | High |
| AS-07 | Payment provider credentials, API keys, settlement data | Critical |
| AS-08 | AI provider API key and configuration | High |
| AS-09 | Owner and staff accounts with elevated roles | Critical |
| AS-10 | Knowledge and species content (public trust in guidance) | High (integrity/reputation) |
| AS-11 | Backups (business and private) | Critical |
| AS-12 | Media assets, including private DOA evidence | Medium–High |
| AS-13 | Platform availability and store operation | High |
| AS-14 | SEO integrity (canonicals, indexed URLs, structured data) | Medium |

## 2. Threat actors

| ID | Actor | Capability | Motivation |
| --- | --- | --- | --- |
| TA-01 | Anonymous internet user / opportunistic scanner | Low–medium, automated tools | Fraud, defacement, data theft, spam |
| TA-02 | Malicious customer (authenticated) | Medium, valid account | Access other users' data, fraud, free AI, abuse discounts |
| TA-03 | Malicious or curious staff member | Medium (role-scoped account) | Read private data, change prices or stock, access owner ledger |
| TA-04 | Compromised account attacker (phishing, credential stuffing, stolen session) | Medium | Financial theft, data access |
| TA-05 | Malicious or compromised payment provider callback sender | Medium (can call public callback URL) | Mark orders paid without payment |
| TA-06 | AI prompt-injection through content or user messages | Medium (indirect) | Extract data, make AI perform prohibited actions, mislead customers |
| TA-07 | Competitor or scraper | Low–medium | Copy content, scrape catalog, abuse resources |
| TA-08 | Insider with server access or stolen backup | High | Full data theft |
| TA-09 | Supply-chain attacker in a dependency or provider | Low likelihood, high impact | Backdoor, credential theft |

## 3. Attack surfaces

| ID | Surface | Reachable by |
| --- | --- | --- |
| SF-01 | Public storefront pages, search, filters, product pages | All |
| SF-02 | Authentication, registration, password reset, MFA | All |
| SF-03 | Cart, checkout, order tracking endpoints | Guests/customers |
| SF-04 | Payment callback endpoints `/payments/callback/<provider>/...` | Internet |
| SF-05 | AI chat endpoint (guest and authenticated) | All |
| SF-06 | Custom dashboard and Django Admin | Staff/owner |
| SF-07 | Public media URLs and signed private media | All |
| SF-08 | File upload endpoints (media, DOA evidence) | Staff, customers (evidence) |
| SF-09 | Background jobs and outbox consumers (via data they process) | Indirect |
| SF-10 | Outbound integrations (LLM base URL, payment API, GCS, storage) | Indirect / SSRF |
| SF-11 | Server and deployment (SSH, Docker, .env, backups) | Restricted |

---

## 4. Threat scenarios

Format: asset, actor, surface, scenario, impact, mitigation, residual risk.

### T-01 Credential stuffing or brute force on customer or staff login
- **Asset:** AS-01, AS-09. **Actor:** TA-01, TA-04. **Surface:** SF-02, SF-06.
- **Scenario:** Attacker tries leaked password lists against email logins. A staff account without MFA is taken over and used to change prices or read orders.
- **Impact:** Account takeover, fraud, data access.
- **Mitigation:** login throttling per account and IP with backoff in Redis plus edge limits; password validators; mandatory TOTP MFA for all staff and owner routes; session rotation; audit of login success/failure; notification of new logins (later).
- **Residual risk:** Customer accounts without MFA remain exposed to reused weak passwords. Rate limits slow but do not stop distributed attacks.

### T-02 Staff account tries to open the owner private ledger
- **Asset:** AS-03. **Actor:** TA-03, TA-04. **Surface:** SF-06.
- **Scenario:** A staff member with administrator role guesses the private ledger URL, calls its views directly, or uses a business-role ORM query if they have server access.
- **Impact:** Critical personal financial exposure.
- **Mitigation:** owner-only capability plus owner flag plus TOTP MFA on the owner session plus recent password re-authentication (15-minute window); middleware denies non-owner accounts on all private ledger routes; separate database `aip_private` with a separate DB role; the business database role has no privileges on `aip_private`; private ledger module not imported by other modules; no private ledger registration in AI, search, reporting, or demo data; access audited without amounts; tests assert staff roles and the business DB role fail. **Threat boundary:** this control stops application-level unauthorized staff and business-role SQL; it does not stop a fully compromised `web` process or host shell (see T-26, T-27, T-28 and ADR-013).
- **Residual risk:** Authorized owner-session compromise that also passes re-authentication; full web-process or host/deployment-shell compromise (Stage 1 accepted residual risk, ODD-27).

### T-03 Cross-user data access (IDOR) on orders, aquariums, conversations
- **Asset:** AS-02. **Actor:** TA-02. **Surface:** SF-03, SF-05.
- **Scenario:** Customer changes an order ID, aquarium profile ID, or conversation ID in a URL or HTMX request and views another customer's data.
- **Impact:** Personal data disclosure, trust loss.
- **Mitigation:** all customer object IDs are UUIDs; every query filters by `user_id` at the service/query layer; object-level access helper; negative tests per module; no object fetch followed by template-level hiding.
- **Residual risk:** A new endpoint that forgets the filter can leak data. Mitigated by test matrix and review, not by framework guarantees.

### T-04 Forged payment callback marks an order paid without payment
- **Asset:** AS-06, AS-05. **Actor:** TA-01, TA-05. **Surface:** SF-04.
- **Scenario:** Attacker calls the callback URL with fake `Status=OK` parameters for a guessed or observed intent ID, or replays an authority belonging to another transaction.
- **Impact:** Free orders, stock committed, false revenue.
- **Mitigation:** callback never trusts query parameters; the callback `Authority` must match a stored attempt of that intent; server-to-server verification with the provider (documented verify endpoint or status inquiry) runs outside any DB transaction/lock with explicit timeouts; expected amount/currency is stored on the attempt at initiation and compared; Zarinpal verify amount is sent in Rial under the initial boundary; code 100 and correlated code 101 are accepted only with matching authority, expected amount/currency, and recorded state; `Status=NOK` is also verified and never marks an attempt failed or paid by itself; unguessable intent UUID; verification result recorded; payment state changes only through the verified path.
- **Residual risk:** Provider verification endpoint compromise or misconfiguration could still produce a false positive; reconciliation job detects mismatches. A wrong IRT verify unit could produce an uncaptured payment (ODD-28, mitigated by Rial-only boundary).

### T-05 Duplicate or replayed payment callback double-credits the order
- **Asset:** AS-04, AS-06. **Actor:** TA-01, TA-05, or provider retries. **Surface:** SF-04.
- **Scenario:** Same callback arrives twice or concurrently; or a repeated verify returns Zarinpal code 101 and a naive handler treats it as a new capture. Both requests could confirm payment twice, creating duplicate receipts/revenue postings or double stock decrement.
- **Impact:** Duplicate accounting entries, double stock decrement, false paid state.
- **Mitigation:** short claim transaction locks PaymentIntent then PaymentAttempt and sets a unique `verification_claim_token`; provider verify runs outside the transaction; step 3a result-apply transaction checks the claim token and only updates the correlated attempt; step 3b fulfilment is a separate transaction that locks Order → StockReservation* → StockPool/StockUnit and cannot decrement stock twice because it checks state under lock and the sale movement has a unique idempotency key; if already authorized/verified, return the stored result without new effects; code 101 is accepted only after authority + expected amount/currency + local-state correlation (otherwise a reconciliation issue, not paid); unique `(provider, provider_reference)`; unique idempotency keys; accounting posting has unique `(source_type, source_id, external_key)`; each capture posts receipt/advance and revenue recognition is a separate policy event (ODD-23); concurrency test required.
- **Residual risk:** Very low after the constraints; reconciliation still checks totals.

### T-06 Price or total tampering in checkout request
- **Asset:** AS-06. **Actor:** TA-02. **Surface:** SF-03.
- **Scenario:** Customer submits a modified price, discount amount, or shipping cost from the browser.
- **Impact:** Underpayment.
- **Mitigation:** checkout ignores client prices; re-prices from catalog, promotions, and shipping services server-side; payment intent amount comes from the server order; amount match verified.
- **Residual risk:** Logic bug in pricing could underprice; pricing tests cover cases.

### T-07 Inventory oversell race
- **Asset:** AS-05. **Actor:** TA-01/TA-02 (normal concurrency or deliberate parallel requests). **Surface:** SF-03.
- **Scenario:** Two customers buy the last unit at the same time; both pass a non-locking availability check.
- **Impact:** Order cannot be fulfilled, customer harm, accounting mismatch.
- **Mitigation:** global lock order (SYSTEM_ARCHITECTURE section 7.5), row locks in deterministic item order, stock checked under the lock inside one transaction, reservation group with unique submission key, CHECK constraints (`reserved <= on_hand`, `reserved = 0` for non-saleable readiness classes), homogeneous readiness pools, append-only movement ledger, coordinated expiry grace, concurrency tests; late-payment-after-expiry handled as `NEEDS_STOCK_RESOLUTION` with the payment preserved.
- **Residual risk:** Hot-item contention causes temporary waiting, not incorrect stock.

### T-08 Coupon and promotion abuse
- **Asset:** AS-06. **Actor:** TA-02. **Surface:** SF-03.
- **Scenario:** Customer reuses a single-use coupon in parallel requests or applies a coupon to ineligible products.
- **Impact:** Unexpected discounts.
- **Mitigation:** coupon redemption limit enforced with row lock and unique `(coupon, order)`; eligibility computed server-side from catalog and dates; rate limit on coupon attempts; redemption released on cancellation.
- **Residual risk:** Sharing of multi-use coupons within allowed limits is a business policy matter.

### T-09 Malicious file upload
- **Asset:** AS-13, AS-12. **Actor:** TA-01, TA-02, TA-03. **Surface:** SF-08.
- **Scenario:** Upload of a web shell disguised as an image, SVG containing script, oversized file, or archive bomb.
- **Impact:** Server compromise or stored XSS.
- **Mitigation:** MIME allowlist and magic-byte check; image decode and re-encode; metadata strip; SVG rejected or strictly sanitized; size limits at proxy and app; random storage keys outside executable or static code paths; uploads served with safe content types and `Content-Disposition`; private media signed.
- **Residual risk:** Image decoder library vulnerabilities (mitigated by patching); video files still carry arbitrary content and are served as attachments when needed.

### T-10 Stored or reflected XSS through content, reviews, product data, or AI output
- **Asset:** AS-01, AS-13, AS-09. **Actor:** TA-01, TA-02, TA-06. **Surface:** SF-01, SF-05, SF-06.
- **Scenario:** Attacker injects script in a review, address field, AI conversation, or product description; staff opens it in the dashboard.
- **Impact:** Session theft, admin actions by attacker.
- **Mitigation:** Django autoescaping everywhere; no `|safe` on untrusted content; strict CSP with nonces and no unsafe-inline scripts; Markdown/rich text sanitized to a strict allowlist; no arbitrary HTML in page builder; AI answers rendered as text with citation links validated; session cookies HttpOnly + SameSite.
- **Residual risk:** CSP misconfiguration is possible; security tests check headers and no-inline behavior.

### T-11 CSRF against customer or staff actions
- **Asset:** AS-02, AS-05, AS-06, AS-09. **Actor:** TA-01. **Surface:** SF-03, SF-06.
- **Scenario:** Malicious site posts a form to change an address, submit an order, or perform an admin action using the victim's session.
- **Impact:** Unauthorized actions.
- **Mitigation:** Django CSRF middleware for all browser POSTs including HTMX; tokens in forms and HTMX headers; `SameSite=Lax`; sensitive actions require confirmation and re-auth where defined.
- **Residual risk:** Payment callbacks are intentionally CSRF-exempt but have no session authority and use server verification.

### T-12 AI prompt injection and data exfiltration via the assistant
- **Asset:** AS-02, AS-07, AS-08, AS-03. **Actor:** TA-02, TA-06. **Surface:** SF-05, SF-09.
- **Scenario:** A user message or poisoned product/knowledge content tells the model to ignore rules, reveal system prompt or secret, or fetch another user's order. Or attacker asks AI to change a price or refund.
- **Impact:** Data leak attempt, wrong advice, prohibited action attempt.
- **Mitigation:** AI has no write tools and no service handles to inventory, payments, orders, or accounting; retrieval filters in SQL by visibility and owner (public chunks plus requesting user's own records only); no accounting or private ledger scope; secrets never in prompt context; context wrapped as untrusted data; system prompt forbids following context instructions and forbids revealing prompt; base URL allowlist prevents SSRF; output rendered as text; usage logged; tests with adversarial messages.
- **Residual risk:** Model may still produce misleading advice within allowed scope. Citations, disclaimers, deterministic compatibility, and human premise limit harm; conversation retention is open (ODD-10).

### T-13 AI cost abuse / denial of service through chat
- **Asset:** AS-13, AS-08. **Actor:** TA-01, TA-07. **Surface:** SF-05.
- **Scenario:** Script creates many guest sessions to exhaust free messages and token quota or overload the endpoint.
- **Impact:** Cost spike and slow store.
- **Mitigation:** server-side guest limit per signed token plus IP-based throttle; per-user rate limit; daily/monthly token quota; short timeouts; circuit breaker; max context and output tokens; global kill switch; AI calls off the critical store path; edge rate limits.
- **Residual risk:** Distributed abuse can still consume the quota; quota stop protects cost, not feature availability.

### T-14 AI provider outage or slow response affects the store
- **Asset:** AS-13. **Actor:** external failure. **Surface:** SF-10.
- **Scenario:** Provider times out or returns errors during peak traffic.
- **Impact:** Slow pages or assistant unusable.
- **Mitigation:** AI only called from assistant endpoints; explicit timeouts; limited retries; circuit breaker; fallback message; store functions independent; workers isolated.
- **Residual risk:** Assistant unavailable during outage, which is accepted.

### T-15 Secret leakage through logs, errors, exports, or repository
- **Asset:** AS-07, AS-08, AS-11. **Actor:** TA-01, TA-03, TA-08. **Surface:** SF-09, SF-11.
- **Scenario:** API key or DB password appears in an exception log, an admin page, an export, or is committed to Git.
- **Impact:** Account compromise, financial loss.
- **Mitigation:** `.env` and secrets excluded by `.gitignore`; provider secrets encrypted at rest; masked write-only fields; log redaction filters with tests; error reporting scrub; audit metadata excludes secrets; no secrets in prompts; separate encryption keys for backups.
- **Residual risk:** A developer can still paste a secret in code; pre-commit secret scan is recommended in Mission A1.

### T-16 Compromised or malicious dependency
- **Asset:** all. **Actor:** TA-09. **Surface:** build and runtime.
- **Scenario:** A package update introduces data exfiltration or malicious code.
- **Impact:** High.
- **Mitigation:** pinned versions and lock file; update review; automated vulnerability alerts; minimal dependency set; no unvetted packages for core security functions.
- **Residual risk:** Supply-chain compromise cannot be fully excluded.

### T-17 Backup theft or untested restore
- **Asset:** AS-11, AS-03, AS-04. **Actor:** TA-08. **Surface:** SF-11.
- **Scenario:** Offsite backup bucket is misconfigured public, or a backup cannot be restored when needed.
- **Impact:** Data breach or permanent loss.
- **Mitigation:** encrypted backups, separate keys for business and private DB, least-privilege storage credentials, private bucket, restore test monthly with recorded result, backup credential separated from app runtime.
- **Residual risk:** Key and backup stored in the same compromised provider account could both leak.

### T-18 Insider changes prices, stock, or financial records
- **Asset:** AS-04, AS-05, AS-06. **Actor:** TA-03. **Surface:** SF-06.
- **Scenario:** Staff with legitimate access makes unauthorized price changes, inventory adjustments, or tries to edit accounting entries.
- **Impact:** Financial loss, audit failure.
- **Mitigation:** capability separation (inventory role cannot change prices or accounting); reason required and audit event for adjustments, price changes, manual order changes, refunds; append-only accounting with reversal entries only; monthly reconciliation; unusual activity alerts; owner reviews audit log.
- **Residual risk:** Owner must actually review alerts and audit logs.

### T-19 Account takeover through password reset weakness
- **Asset:** AS-01, AS-09. **Actor:** TA-01, TA-04. **Surface:** SF-02.
- **Scenario:** Password reset token guessed, reused, or sent to a changed email address.
- **Impact:** Account takeover.
- **Mitigation:** Django signed time-limited single-use reset tokens; tokens invalidated after password change; reset endpoint rate-limited; reset email sent only to the verified current address; generic responses avoid account enumeration; staff MFA remains required after reset.
- **Residual risk:** Compromise of the customer's email account remains a threat outside the platform.

### T-20 Session hijacking or fixation
- **Asset:** AS-01, AS-09. **Actor:** TA-01, TA-04. **Surface:** SF-01, SF-06.
- **Scenario:** XSS or insecure transport leaks session cookie; or attacker sets a known session ID before login.
- **Impact:** Session takeover.
- **Mitigation:** `HttpOnly`, `Secure`, `SameSite=Lax` cookies; HTTPS enforced with HSTS; session rotation on login and privilege change; idle and absolute timeouts; CSP limits XSS; sessions in PostgreSQL enable server-side invalidation.
- **Residual risk:** Endpoint malware on the user's device.

### T-21 Scraping and resource abuse
- **Asset:** AS-10, AS-13. **Actor:** TA-07. **Surface:** SF-01.
- **Scenario:** Competitor scrapes all products; bot floods search or filter endpoints causing load.
- **Impact:** Content copying, performance degradation.
- **Mitigation:** edge and app rate limits, pagination limits, caching, optional bot challenge at Caddy. Content copying is not fully preventable for public pages.
- **Residual risk:** Public catalog content is inherently public.

### T-22 SEO poisoning or accidental SEO harm
- **Asset:** AS-14. **Actor:** TA-01, TA-06, or AI misuse. **Surface:** SF-01, SF-06, AI suggestions.
- **Scenario:** Attacker creates spam URLs via open redirect or user content; or AI silently changes slugs and breaks indexed URLs.
- **Impact:** Ranking loss, reputation.
- **Mitigation:** no arbitrary redirect parameters; redirect table validated to internal paths; slug changes require approval and create 301 redirects; AI suggestions never write directly; sitemap and canonical generated deterministically; staging noindex.
- **Residual risk:** Owner-approved changes can still be poor SEO; the learning assistant explains consequences.

### T-23 Fake verification badge or misleading trust claims
- **Asset:** AS-10, reputation. **Actor:** TA-03 / owner error. **Surface:** SF-01.
- **Scenario:** Template shows an Enamad-looking badge without real verification.
- **Impact:** Legal and trust damage.
- **Mitigation:** badge block renders only when real verification data is configured; no default badge asset exists in code.
- **Residual risk:** Owner enters incorrect data.

### T-24 Private ledger data leaking through AI, reporting, search, demo data, or exports
- **Asset:** AS-03. **Actor:** TA-03, TA-06, developer error. **Surface:** SF-05, SF-09, SF-06.
- **Scenario:** A report or AI retrieval joins the private database, or demo fixtures include personal records.
- **Impact:** Critical disclosure.
- **Mitigation:** separate database and connection alias; database router restricts models; business DB role has no privileges on `aip_private`; in Stage 1 only the `web` process holds the private credential (`worker` and `scheduler` have none); private ledger not registered in reporting, AI tool registry, search, or fixtures; tests assert absence from business connection role and search index; exports scoped by module.
- **Residual risk:** A developer or compromised process holding the private connection credential can still connect; in Stage 1 the `web` process holds both credentials (ODD-27, T-26/T-28). Mitigated by access control, secret handling, and review; not eliminated until Stage 2.

### T-25 Order or shipment status tampering
- **Asset:** AS-02, AS-05. **Actor:** TA-02. **Surface:** SF-03.
- **Scenario:** Customer calls an endpoint to mark own order delivered or cancel after shipment.
- **Impact:** Fraud, confusion.
- **Mitigation:** customer endpoints allow only permitted transitions (for example cancel only while `CREATED`); all status transitions checked in `orders.services` against actor capability; audit events; server-side checks, not UI hiding.
- **Residual risk:** None beyond shared account access.

### T-26 Full web-process compromise or remote code execution (RCE)
- **Asset:** AS-03, AS-04, AS-07, AS-09. **Actor:** TA-01, TA-04, TA-08. **Surface:** SF-01 to SF-10.
- **Scenario:** An attacker exploits a dependency, template, upload, or server bug to run code inside the `web` process. That process legitimately holds both the business DB credential and the owner-ledger DB credential, so the attacker can query `aip_private` directly through the app's own connection configuration or environment. A compromised `worker` or `scheduler` process does **not** hold the private-ledger credential in Stage 1, so it cannot reach `aip_private` directly (it can still reach the business database).
- **Impact:** Critical disclosure of personal finances and business data from `web` compromise; business data only from `worker`/`scheduler` compromise.
- **Mitigation:** minimize exposed services and dependencies; patch quickly; container least privilege and read-only filesystem where possible; no debug in production; CSP and input validation reduce entry points; separate secrets per role and per process; **private DB credential injected only into the `web` container**; private connection opened lazily only inside owner routes; alerting and audit on private-ledger access. **Stage 2** moves the private ledger to a separate owner-ledger process with independent credentials and network policy so the business process no longer holds the private credential; it is not built now (ADR-013, ODD-27).
- **Residual risk:** Accepted by owner for Stage 1 in ODD-27 for `web`-process or host compromise. A `worker`/`scheduler` compromise is limited to the business database and cannot read the private ledger directly. This is the main reason separate database/role is not described as full isolation.

### T-27 SQL injection with the business database role only
- **Asset:** AS-01, AS-02, AS-04, AS-05; AS-03 only if a private credential is also used. **Actor:** TA-01, TA-02. **Surface:** SF-01, SF-03, SF-05, SF-06.
- **Scenario:** An injection bug lets an attacker run arbitrary SQL through a connection authenticated as the business role.
- **Impact:** Business data disclosure or modification; private ledger exposure only if the attacker can reach a private-role connection.
- **Mitigation:** parameterized ORM/raw SQL rules; least-privilege business role without `aip_private` privileges; private ledger uses a separate connection alias and role; `private_ledger` module has no business-code import path. A SQL injection limited to the business connection cannot read `aip_private`, but an injection that lets the attacker invoke application code with both connections is equivalent to T-26.
- **Residual risk:** Business data compromise remains possible within the business role's privileges; private data stays protected only as long as the private connection is not reachable through the injected code path.

### T-28 Deployment shell, host, root, or backup-account compromise
- **Asset:** AS-03, AS-04, AS-07, AS-11. **Actor:** TA-08. **Surface:** SF-11.
- **Scenario:** Attacker gains SSH, container-host, deployment-user, root, or offsite backup-account access. They can read all `.env`/Docker secrets, including the `web` private DB credential, `docker exec` into PostgreSQL, or steal both encrypted dumps and keys.
- **Impact:** Critical, including full private ledger exposure.
- **Mitigation:** restrict SSH to keys and allowlisted addresses; non-root containers and host least privilege; separate secrets and backup encryption keys with separate custody; backup and migration credentials separate from app runtime; the private credential is present only in the `web` container environment (not worker/scheduler); monitoring and audit; documented incident response. Stage 2 network isolation limits what a business host compromise can reach.
- **Residual risk:** High if host is compromised; database separation does not protect against this actor. Accepted Stage 1 risk (ODD-27); key custody and host hardening are operational controls, not eliminated risks.

### T-29 Slow payment provider call holds locks or exhausts workers
- **Asset:** AS-13, AS-06, AS-05. **Actor:** TA-01, TA-05, external provider failure. **Surface:** SF-04, SF-03, SF-10.
- **Scenario:** Provider hangs during request or verify. If the call runs inside a database transaction holding order or stock locks, other checkouts block, lock queues grow, and a timeout might be misrecorded as payment failure.
- **Impact:** Store checkout outage, inconsistent payment state, false failure leading to double payment attempts.
- **Mitigation:** provider calls run outside any transaction/lock with explicit connect/read timeouts; short claim/persist transactions; timeout recorded as `unknown` and reconciled; request rate limits; bounded workers; tests with a delayed mock provider assert no lock is held and other checkouts proceed.
- **Residual risk:** Provider outage still delays payment confirmation for affected users; the result page reports pending/unknown instead of a false failure.

### T-30 Wrong amount unit or uncorrelated code 101 leads to wrong payment state
- **Asset:** AS-06, AS-04. **Actor:** configuration error, provider behavior change. **Surface:** SF-04, SF-10.
- **Scenario:** A Toman amount is sent to a verify field documented in Rial, causing error -50 after the payer was charged; or a repeated verify returns 101 and is accepted for a mismatched authority/amount; or auto-verify is enabled on the merchant panel and the handler assumes a different flow.
- **Impact:** Paid order not confirmed, or false confirmation/reconciliation mismatch.
- **Mitigation:** store expected provider amount/currency on the attempt; send Rial only (`currency: IRR`, amount in Rial) under the initial boundary until ODD-28 sandbox proof; correlate 100/101 with stored authority, expected amount/currency, and local state; record panel auto-verify expectation; reconciliation issue on any mismatch; documented sandbox contract scenarios.
- **Residual risk:** Until ODD-28 is verified in sandbox, IRT requests and auto-verify-dependent assumptions are disabled; a provider-side change is caught by reconciliation and mismatch alerts.

### T-31 Duplicate charge from retry after an unknown payment outcome
- **Asset:** AS-06, AS-04. **Actor:** TA-02, TA-01, external provider timeout. **Surface:** SF-03, SF-04, SF-10.
- **Scenario:** The first payment request reaches the provider and creates a payable session, but the HTTP response times out before the application stores the authority. The local attempt is `unknown`. The customer immediately starts a second payment and pays both sessions, creating a double charge.
- **Impact:** Customer loss, refund work, accounting mismatch.
- **Mitigation:** a timeout is `unknown`, never `failed`; no new attempt is created while any attempt of the intent is `initiated`, `redirected`, `verification_pending`, or `unknown` (ADR-011); the result page shows "payment status is being confirmed" and disables retry; an authority-less unknown attempt keeps `provider_order_id` and is solved by an operator with recorded provider evidence; a new attempt is allowed only after a terminal verified-not-paid result or operator evidence; reconciliation runs every minute; escalation at 10 minutes; reservation grace window is bounded.
- **Residual risk:** A payer could pay an old provider session while an operator has resolved the attempt as failed on wrong evidence; operator action is audited and provider inquiry/verify is checked before marking failed. The blocking rule removes the automatic duplicate-charge path.

---

## 5. Residual risk summary and open items

- The design reduces the highest-impact threats (ordinary private-ledger access, payment fraud, oversell, AI write abuse) with layered controls. Residual risk remains from compromised owner/staff endpoints, full web-process compromise/RCE, host or deployment-shell compromise, provider compromise, and implementation mistakes.
- **Private ledger boundary statement:** the separate database and business/private roles isolate normal SQL, cross-module ORM access, business-credential leaks, and business-only restores. In Stage 1 only the `web` process holds the private credential (`worker` and `scheduler` do not). They do **not** isolate a compromised `web` process (T-26) or a host/deployment-shell actor (T-28) in Stage 1; Stage 2 (separate owner-ledger process with independent credentials) is defined but not built (ADR-013, ODD-27).
- Security verification must include: permission matrix tests, concurrency tests, external-call timeout/lock tests, CSP and header checks, upload tests, log redaction tests, private DB role tests, callback replay/101 correlation tests, and restore test. These are obligations; no security test has been executed.
- Open decisions that affect this model: ODD-05 (login factors), ODD-10 (AI retention), ODD-12 (legal obligations), ODD-13 (licensing), ODD-22 (audit retention and access), ODD-23 (revenue recognition), ODD-27 (private ledger Stage 1 residual risk acceptance), ODD-28 (Zarinpal amount unit/auto-verify).
- Recommended additions for Mission A1: automated secret scanning in CI, dependency vulnerability checks, and a documented incident response contact and backup key custody procedure.
````

### 7.2 Test strategy (complete)

````markdown
# Test Strategy

- **Date:** 2026-12-15
- **Status:** Proposed test architecture for implementation. **No test has been created or executed in Mission A0, A0.1, or A0.2.** Everything below is a required test obligation for implementation, not a test result.
- **Revision:** Mission A0.2 expands INV-13, INV-21, INV-22, INV-23, INV-24, INV-25 for the final architecture: `UNIQUE (id, definition_id)` and multi-choice trigger, product-type applicability, split readiness pools, reservation groups, safe retry blocking, capture-before-fulfilment, NOK verification, functional-currency trigger, lock order, worker/scheduler credential exclusion, and the full mobile acceptance matrix.
- **Related:** [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md), [THREAT_MODEL.md](THREAT_MODEL.md), [TRACEABILITY_MATRIX.md](TRACEABILITY_MATRIX.md)

This document defines what must be tested, which module owns each test type, how critical invariants are enforced, and what evidence is required. No coverage percentage is guaranteed.

---

## 1. Principles

1. Every critical business invariant has at least one automated test that fails when the invariant is broken.
2. Correctness tests run against a real PostgreSQL database (same engine and constraints as production), not SQLite.
3. Concurrency and idempotency are tested with real parallel transactions, not sequential mocks.
4. Module boundaries are tested as contracts (import rules, service interfaces, ownership).
5. Security tests are negative tests: a control is proven by denying the disallowed action.
6. A test that always passes regardless of the code is a defect in the test.
7. Flaky tests block the pipeline until fixed or removed; they are never silently skipped.
8. Tests do not call real payment providers, real LLM APIs, or real email in automated runs.

---

## 2. Test categories and owning modules

| Category | What it covers | Owning module / area | Typical tools |
| --- | --- | --- | --- |
| Unit tests | Pure functions, validators, pricing math, state machines, rule evaluation, formatters, template tags | Each module owns its own unit tests | pytest / Django test runner (tool chosen in Mission A1) |
| Domain tests | Business rules inside a module: order transitions, discount rules, shipping eligibility, compatibility rules, ledger posting balance | Owner module (`orders`, `promotions`, `shipping`, `compatibility`, `accounting`, `inventory`, `payments`, `breeding`) | pytest-django, factories |
| Integration tests | Cross-module flows through services and outbox: checkout to order, payment to order and stock, event to accounting, content publish to index | The orchestration module (`checkout`, `payments`, `assistant`) with real DB and test worker mode | pytest-django, transaction tests, outbox test runner |
| API / view tests | HTTP status, permissions, CSRF, HTMX partial responses, redirects, error states, pagination | The view-owning module (`admin_console`, storefront views, `assistant` endpoints, `payments` callbacks) | Django test client, httpx where needed |
| Browser tests | Real browser flows on **mobile and desktop viewports/device classes**: browse, filter, cart, checkout with mock gateway, login/registration, language switch, theme switch, admin login with MFA, keyboard accessibility, touch targets, no horizontal scroll; screenshots per device class | Project-level end-to-end suite | Playwright or equivalent chosen in Mission A1 |
| Mobile acceptance tests (PRD-UX-04) | Purpose-designed mobile navigation, touch interactions, galleries, sticky purchase controls, search/filters, cart/checkout on phones, RTL/LTR, themes, reduced motion, horizontal-scroll check, real-device spot checks where feasible | Frontend test suite + manual device checklist | Browser device emulation + real devices; screenshots; axe-core; Lighthouse mobile |
| Security tests | Permission matrix, IDOR, CSRF, XSS payload checks, upload validation, headers/CSP, rate limits, session handling, private DB role denial, log redaction, secret exposure | `identity` (matrix), each module (ownership), `observability` (headers/logs), `private_ledger` (isolation) | pytest, Django test client, targeted scripts |
| Accessibility tests | Automated WCAG checks on key templates, keyboard navigation, focus order, form labels, contrast in both themes, RTL and LTR | Frontend test suite owned by presentation templates with module views | axe-core in browser tests plus manual checklist per release |
| Performance tests | Page weight budgets, request count, image/font sizes, server response times, query counts, Core Web Vitals lab measurement on production-like build, **separately for mobile and desktop**, including constrained network profiles for mobile | Project-level performance suite; query-count tests inside module tests | Lighthouse/WebPageTest-style tooling, Django query assertions, network throttling |
| Concurrency tests | Parallel reservations (same submission key and different submissions), parallel callbacks, parallel coupon redemption, reservation expiry race, grace-window race between expiry job and verification, provider slow-call test proving other transactions are not blocked and no locks are held during external calls, lock-order deadlock test (two operations acquiring locks in the documented order complete without deadlock) | `inventory`, `payments`, `promotions` | Threads/processes with separate DB connections, PostgreSQL, delayed mock gateway |
| Payment callback tests | External call outside transaction/lock, connect/read timeout yields `unknown` not failed, verification claim/lease and stuck-claim recovery, amount/currency mismatch, duplicate and concurrent callback, code 100/101 correlation, code 101 with mismatched authority/amount rejected, `Status=NOK` verified via verify/inquiry (not trusted directly), late contradictory success after NOK opens issue, unresolved attempt blocks new attempt, uncertain initiation blocks retry until operator evidence, capture step 3a preserved when inventory fails in step 3b, failed attempt then retry, refund, provider disabled during flow | `payments` | Mock gateway adapter (deterministic, delayed/timeout modes); Zarinpal sandbox for staged manual checks (ODD-15, ODD-28) |
| Financial integrity tests | Double-entry balance enforced by deferred trigger, reversal creates a new linked entry and leaves the original unchanged, unbalanced/orphan entry rejected at COMMIT, direct update/delete rejected, idempotent posting, capture vs recognition separation, COGS and wastage postings (after ODD-24), reconciliation mismatch detection, report totals | `accounting`, `reporting` | pytest-django, PostgreSQL deferred constraint test, property-style checks on totals |
| AI permission tests | Retrieval scope filtering, guest limit, guest handoff, no write access, provider failure fallback, quota/rate limit, prompt-injection handling | `assistant` | Fake provider server or adapter; contract tests |
| Localization tests | `/fa` and `/en` routing, `/en` returns 404 when disabled, translations kept, slug uniqueness per language, hreflang and canonicals, RTL/LTR rendering attributes | `core` (routing), content modules (translations), `seo` (hreflang/canonical) | pytest, HTML checks |
| SEO tests | Sitemap contents, robots rules, redirect enforcement (301/410), structured data validity, noindex on staging, canonical correctness, AI suggestion never auto-applied | `seo` | pytest, JSON-LD validation |
| Migration tests | Migration forward on empty DB and from previous release, one-release rollback compatibility, private ledger migration on its alias | Project-level + each app | Django migrate tests |
| Backup restoration tests | Nightly backup job produced a valid dump; monthly restore into clean staging validated (row counts, latest order, trial balance, login) | Operations with `accounting` and `private_ledger` verification queries | Scripted runbook with recorded result |
| Outbox tests | Publish in transaction, consume, idempotent replay, retry, dead-letter after max attempts, ordering per aggregate where needed | `jobs` | pytest with test worker |

---

## 3. Critical invariants and required automated tests

Each invariant has a named test obligation. Implementation must not be considered complete unless these tests exist and pass.

| ID | Invariant | Test obligation | Owner |
| --- | --- | --- | --- |
| INV-01 | Concurrent purchases must never oversell inventory | Launch N parallel reservation/checkout attempts for the last units; assert exactly the available quantity succeeds; assert DB constraints hold; assert movement ledger balances | `inventory` |
| INV-02 | Repeated payment callbacks must not create duplicate financial effects | Send the same verified callback twice and concurrently; assert one transaction verified, one `payment.captured`, one order paid transition, one accounting posting, one stock decrement; repeated verify code 101 produces a no-op when already verified | `payments`, `accounting` |
| INV-03 | An order must not become paid merely because a payment request was initiated | Create order and initiate payment; assert order remains `CREATED`/payment pending, no revenue posting, no sale movement until verified capture | `checkout`, `payments`, `orders` |
| INV-04 | AI must never modify inventory, payments, orders, or accounting | Assert the assistant module exposes no write service handle into those modules; adversarial tests attempting actions receive refusal; after test runs, verify no state change in target tables | `assistant` |
| INV-05 | One user must never access another user's private aquarium, order, or conversation data | Loop over every customer-owned endpoint with a second user; assert 404/403 and no data; test direct service calls with wrong user ID | each owned module + `admin_console` views |
| INV-06 | Staff must not gain access to the owner's personal financial ledger | Test every staff role against private ledger routes and services; assert denial; assert `/owner/ledger/` middleware denies non-owner; assert default DB connection cannot query `aip_private` tables; assert private ledger absent from AI retrieval, search index, reporting, and demo fixtures | `private_ledger`, `identity`, `admin_console` |
| INV-07 | Disabling English must not delete translations | Disable English; assert `/en/...` returns 404 and selector hidden; assert English rows still exist in DB; re-enable; assert URLs and content restored | `core`, content modules, `seo` |
| INV-08 | A failed AI provider must not interrupt ordinary store operation | Point provider to failing/timeout fake; assert chat returns fallback; assert storefront browse, cart, checkout, and order pages succeed with normal latency; assert circuit breaker opens | `assistant` |
| INV-09 | Inventory reservations must expire and release correctly | Reserve with short TTL; run expiry job after TTL; assert reservation expired, quantities released, movement ledger records expiry; assert double-run is harmless; assert checkout re-reserves correctly | `inventory` |
| INV-10 | A failed background job must not silently corrupt business state | Force handler to fail repeatedly; assert retries, dead-letter record, alert signal, no duplicate partial writes, producer transaction unaffected; assert operator retry is idempotent | `jobs` + consuming module |
| INV-11 | Stock and order state stay consistent when payment arrives after reservation expiry | Expire reservation, then deliver verified payment; assert payment recorded, order `needs_stock_resolution`, no negative stock, alert created | `inventory`, `checkout`, `payments` |
| INV-12 | Money calculations are exact and currency is explicit | Line totals, discounts, shipping, tax fields, and order totals are deterministic with explicit currency; no floating point; rounding tests | `checkout`, `catalog`, `promotions`, `accounting` |
| INV-13 | Accounting journals balance, are immutable, and enforce balance, reversal, and functional currency | Assert unbalanced entry with missing/extra line fails at COMMIT (deferred constraint trigger); assert orphan entry fails; assert update/delete on posted entry/line fails by role and trigger; assert reversal creates a new linked entry with swapped debit/credit and original unchanged; assert a second reversal of the same entry fails; assert a reversal cannot be reversed and a reversal of a non-original fails; assert reversal line multisets must equal the original swapped (deferred trigger); assert foreign-currency posting is rejected by the BEFORE INSERT trigger reading `LedgerConfig` (and that changing `LedgerConfig` while entries exist is rejected); assert duplicate source key is a no-op for the idempotent handler; assert no draft row can exist in `JournalEntry` and a committed entry is always posted | `accounting` |
| INV-14 | Disabled payment provider preserves history | Disable provider; assert new intents rejected, existing intents still callback-verifiable, historical transactions readable | `payments` |
| INV-15 | AI retrieval never crosses permission scope | Seed chunks with public, other-user, own-user visibility; run retrieval as guest, user A, user B; assert only allowed chunks returned before ranking; assert accounting/private ledger never in scope | `assistant` |
| INV-16 | Guest AI limit is enforced server-side and history transfers on login | Post 4 guest messages; 4th requires auth; register/login and claim token; assert 3 messages belong to new user and guest token cannot be claimed again | `assistant` |
| INV-17 | Compatibility results are deterministic and versioned | Same input and rule set produce identical result; stored evaluation retains rule set version; missing species parameter yields `Insufficient Information`; AI cannot override verdict | `compatibility` |
| INV-18 | Only published, reviewed content is public and retrievable | Draft/in-review/unpublished article or species profile is not visible on public URLs, not in sitemaps, and not in AI index; publish event adds and unpublish removes it | `knowledge`, `species`, `seo`, `assistant` |
| INV-19 | Boolean commercial data is not hidden in JSON | Schema test asserts price, stock, SKU, status, and payment fields are first-class columns; JSON columns are allowlisted to non-commercial metadata | `catalog`, `inventory`, `payments` |
| INV-20 | Checkout requires authentication and ignores client prices | Guest submit rejected; tampered price/quantity/discount input ignored; totals recomputed server-side | `checkout` |
| INV-21 | Inventory pools are homogeneous by readiness; bucket equations and reservation groups are exact | Mixed batch = 4 pools (60 ready, 25 acclimating, 10 quarantined, 5 damaged) with the same `batch_ref`; assert quarantined and available are disjoint, `reserved = 0` for non-saleable classes, and `available = on_hand - reserved` for saleable pools; assert all CHECKs hold after intake, reserve, release, expiry, sale, mortality, loss, reclassify, reconciliation gain/loss, customer return, supplier return; assert damaged then dead is counted once as physical while damaged and once as lost (no double count) and `lost_total = SUM(quantity)` over mortality/loss/reconciliation_loss; assert damage does not increment `lost_total`; construct a line spanning two pools and two lines for the same product; assert full-cart atomicity and group-level expiry atomicity; assert `submission_key` retry returns the existing group and never re-plans even if availability changed; assert expired/released group is never reactivated; assert payment-unresolved expiry is deferred within grace/max hold and expires whole group after max hold with reconciliation issue; assert late verified capture yields `NEEDS_STOCK_RESOLUTION` with no negative bucket and the payment preserved | `inventory`, `payments`, `checkout` |
| INV-22 | Attribute values cannot contradict their definition or product type, or misuse options or multi-choice parents | Assert `UNIQUE (id, definition_id)` exists on `ProductAttributeValue` and the composite FK `(value_id, definition_id)` is valid; attempt to insert a value whose copied `data_type` differs from the definition (composite FK fails); wrong typed column (CHECK fails); scalar columns on a `multi_choice` row (CHECK fails); option from another definition (composite FK fails); value referencing a definition of another product type or a product with another type (composite FKs fail); changing definition `data_type`/`product_type_id` or product type while values exist (RESTRICT fails); second value for same product+definition (unique fails); `ProductAttributeChoice` whose parent value is `text`/`choice` rejected by trigger on INSERT and UPDATE of `value_id`/`definition_id`; multi-choice link with mismatched `definition_id` or foreign option fails composite FK; duplicate option fails unique; trigger exists after migration and blocks direct SQL; service rejects out-of-range bounds and publish without a required attribute | `catalog` |
| INV-23 | External payment calls never hold DB transactions/locks; timeout is unknown; retry is blocked while unresolved; code 101 is correlated; `NOK` is verified; capture survives inventory failure | Mock gateway sleeps longer than timeout; assert another checkout/reservation proceeds, no row lock or open transaction exists during the provider call, attempt becomes `unknown` (not `failed`); assert `initiate` rejects a new attempt while any unresolved attempt exists (including authority-less unknown) and returns the existing state; assert a new attempt is allowed only after terminal failed/expired with no unresolved attempt; assert `Status=NOK` triggers verify/inquiry and never sets failed/paid by itself; test concurrent callbacks claim only one verification and stale claim is reclaimable; test code 101 with matching authority/amount/state is accepted once and with mismatched authority/amount or local state opens a reconciliation issue without marking paid; force inventory commit failure in step 3b after verified capture and assert `payment.captured`/`verified` persists and order is `NEEDS_STOCK_RESOLUTION`; send Zarinpal request/verify in Rial only until ODD-28 is closed; assert two operations using the global lock order do not deadlock | `payments`, `inventory`, `orders` |
| INV-24 | Private ledger isolation claims match the real boundary and least privilege | Assert the business DB role cannot read `aip_private`; assert staff roles, AI retrieval, reporting, search, exports, and fixtures contain no private data; assert owner route requires owner flag + capability + TOTP MFA + recent re-auth (15 minutes); assert worker and scheduler configuration contains no private DB credential or private connection alias; assert tests/documentation do not claim a compromised `web` process or host is isolated in Stage 1; verify ODD-27 acceptance is recorded before production private ledger | `private_ledger`, `identity`, `admin_console`, deployment config |
| INV-25 | Mobile is a first-class experience with the full PRD-UX-04 acceptance matrix and separate budgets | Run every core flow (home, category discovery, search, filtering, product gallery, product purchase, cart, auth, checkout, payment result, order tracking, AI assistant) at 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 px; assert dedicated bottom/drawer navigation, full-screen search, bottom sheets, sticky purchase controls within thumb reach and not obscuring content/keyboard/safe areas, gallery swipe plus buttons, touch targets ≥ 44×44 CSS px (or listed exception ≥ 24×24), no unintended horizontal scrolling, RTL/LTR mirroring and bidi-correct mixed content, dark/light contrast, reduced-motion behavior, and form validation/error recovery; measure mobile and desktop Core Web Vitals (LCP/INP/CLS) and all section 19.1 budget rows separately, including Slow 4G/Fast 3G and constrained CPU, gallery first-image size, third-party requests (0), TBT, API/HTMX p95; capture screenshots per viewport class for visual regression; run axe-core and keyboard checks; record the mandatory real-device pass (one iPhone and one Android phone) or explicitly record its absence | frontend suite + performance suite |

---

## 4. Test environments and data

- **Automated tests:** run in CI on every change against PostgreSQL 18 and Redis; LLM replaced by fake adapter; payment gateway replaced by deterministic mock adapter implementing the same adapter interface.
- **Staging:** production-like Compose; real Zarinpal sandbox verification when available (ODD-15); restore test target; browser and accessibility smoke tests.
- **Production:** no test data; only health checks, synthetic uptime checks, and read-only reconciliation jobs.
- **Fixtures/factories:** factories per module in a shared test utilities location; demo data generator explicitly excludes private ledger and includes only rights-cleared media. Real customer data never copied to development.
- **Time:** time-dependent jobs are tested with controllable clocks or explicit timestamps; no sleeps where a clock injection is possible.

---

## 5. CI gates (planned)

1. Lint and format check.
2. Type check where adopted.
3. Import-linter module boundary contract (layers and allowed dependencies from section 5 of the architecture).
4. Unit and domain tests.
5. Integration, view, permission, and concurrency tests.
6. Migration check (no missing migrations; forward migration on clean DB).
7. Template and static checks (no inline scripts violating CSP, broken template tags).
8. Dependency vulnerability check.
9. Secret scan.
10. Performance budget checks on key pages in a production-like build (can run nightly if too slow for every commit).

Browser end-to-end and accessibility suites run on a schedule and before release; critical purchase flow runs on every merge if runtime permits.

---

## 6. Coverage strategy without invented percentages

- Coverage is measured for information, not as a target number.
- Required coverage is defined by risk: every invariant in section 3, every permission boundary, every money path, every stock transition, every payment state, and every module's public service has tests.
- Pure presentation code is covered by browser and accessibility tests on key templates, not unit-mocked.
- Code review checks that new services and endpoints come with the negative tests and invariant tests they require.
- A module is considered "test-complete" for its milestone when its invariants, public services, and permission rules have tests and the CI gates pass.

---

## 7. What cannot be verified by automated tests alone

- Real payment provider behavior (needs staging/sandbox and controlled live verification per ODD-15, ODD-18, ODD-28). No live provider call was made in Mission A0 or A0.1.
- Real LLM response quality and safety (needs a manual evaluation set and owner review; automated tests verify permissions and failure handling, not answer quality).
- Usability and visual design quality (needs human review and accessibility manual audit).
- Real device behavior on specific phones/browsers beyond available emulation (needs real-device spot checks where feasible).
- Backup restoration success in a real disaster (needs scheduled restore drills with recorded results).
- Legal compliance (needs review by the owner or qualified adviser, not tests).
- Accounting policy correctness (revenue recognition, valuation, cost allocation) needs owner/accounting reviewer decisions in ODD-23/24/25/26; tests can only verify implementation of the chosen policy.

## 8. Mobile acceptance strategy (PRD-UX-04)

Mobile is a first-class surface. Mobile acceptance is a separate gate from desktop, not a resized screenshot check. None of the checks below have been run yet.

### 8.1 Representative viewports and device classes

| Class | Example viewport (CSS px) | Purpose |
| --- | --- | --- |
| Small phone | 320×568 to 360×640 | Minimum supported width; no horizontal scroll; readable Persian/English; touch targets fit |
| Standard phone | 360×800 to 390×844 | Primary mobile target for store, product, cart, checkout |
| Large phone | 390×844 to 430×932 | Modern large phones; safe areas/notches; sticky controls |
| Tablet | 768×1024 to 1024×1366 | Intermediate layout; touch targets; two-column where useful |
| Desktop | 1280×720 to 1440×900 | Full desktop experience; dense navigation and filters |
| Large desktop | 1536×864 and above | Wide layout limits; imagery quality; no stretched content |

- Explicit widths tested in CI: **320, 360, 375, 390, 430, 768, 1024, 1280, 1440 CSS px**. Reference devices: 360×640 and 390×844. No horizontal scroll at any width except inside contained carousels/gallery.
- Device classes include at least iOS Safari (WebKit), Android Chrome (Chromium), and desktop Chrome/Firefox; the exact supported browser list is confirmed in Mission A1.
- **Real-device checks are mandatory before a public release:** perform a documented manual pass on at least one representative iPhone (iOS Safari) and one Android phone (Android Chrome) for each release candidate (touch feel, sticky bar, gallery swipe, Persian typography, checkout redirect/return, payment result page, theme switch). If a real device is not available, the release record states that and relies on emulation plus screenshots; it must not claim real-device verification.

### 8.1a Named mobile acceptance criteria (PRD-UX-04)

Each criterion is testable and owned by the frontend suite with module view tests where noted:

| ID | Criterion | Pass condition |
| --- | --- | --- |
| MOB-01 Navigation | Bottom navigation reaches Home, Categories, Search, Cart, Account in one tap; drawer reaches secondary links; language/theme controls available; no tiny targets | All destinations reachable on every viewport class; target size check passes |
| MOB-02 Category discovery | Initial five categories reachable in at most two taps from home; parent/child tree usable with touch | Walk-through passes at 320/390/768; screenshots recorded |
| MOB-03 Search | Full-screen search opens from header; query returns results; back returns to previous context; works without JavaScript as form submit | Functional test + no-JS fallback test |
| MOB-04 Filtering | Filter bottom sheet has apply/reset, active chips, result count; no hover dependency; HTMX failure falls back to form post | Browser test + no-JS fallback test |
| MOB-05 Product gallery | Swipe and prev/next buttons work; keyboard arrows work; first image within mobile budget; explicit dimensions prevent CLS | Interaction test + performance budget check |
| MOB-06 Product purchase | Price/availability/specs readable; quantity stepper and add-to-cart reachable; sticky bar does not cover content or keyboard; cart count updates | Browser test at all mobile widths |
| MOB-07 Cart | Line update/remove works with undo; totals correct; checkout action thumb-reachable; duplicate taps guarded | Browser + domain total tests |
| MOB-08 Authentication | Login/registration single-column; correct input types/autocomplete; inline validation and error summary; MFA path for staff/owner | Browser + accessibility tests |
| MOB-09 Checkout | Single-column steps; address/shipping/review/payment work; validation errors recoverable without losing input; payment redirect/return handled | End-to-end with mock gateway |
| MOB-10 Payment result | Distinct success/confirming/failed/needs-review states; no false success/failure while confirming; order reference shown | Payment state tests + browser check |
| MOB-11 Order tracking | Timeline readable; shipment cards; tracking copy; status history accurate | View test + browser check |
| MOB-12 AI assistant | Full-screen conversation; composer above safe area/keyboard; citations visible; guest limit prompt with login action; fallback on provider failure | Assistant view + failure tests |
| MOB-13 RTL/LTR | Entire mobile experience in Persian RTL and English LTR: navigation, alignment, forms, numbers/currency, gallery, directional icons, buttons, swipe direction, breadcrumbs, sticky controls, mixed content | Visual + DOM `dir`/logical-property checks in both languages |
| MOB-14 Accessibility | WCAG 2.2 AA practices: contrast in both themes, focus visible, labels, error summary, keyboard-operable sheets/dialogs, alt text, screen-reader announcements for cart updates | axe-core + manual keyboard/reader checklist |
| MOB-15 Performance | LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 and all section 19.1 budgets measured separately for mobile and desktop, including Slow 4G/Fast 3G, gallery, TBT, API/HTMX p95 | Performance suite per device class and profile |
| MOB-16 Visual regression | Screenshots per viewport class against the Hybrid Cinematic + Natural direction; readability over hero images; no stretched imagery; consistent component styling | Human design review + screenshot comparison |

All criteria must pass before the mobile surface is considered complete; a responsive layout alone does not satisfy PRD-UX-04.

### 8.2 Browser tests, screenshots, and accessibility

- Automated browser runs execute core flows (home, category/search/filter, product gallery and specifications, add to cart, cart, checkout with mock gateway, payment result page, login/registration, order tracking, language switch, theme switch, aquarium/AI entry where enabled) at each viewport class.
- Screenshots are captured per milestone and per device class for visual review against the Hybrid Cinematic + Natural direction; screenshot review is a human step, not proof of performance.
- Accessibility checks: axe-core plus keyboard checks; focus order; touch target size (>= 44×44 CSS px with spacing; justified exceptions >= 24×24 CSS px listed in the frontend checklist); labels; error summaries; visible focus; contrast in dark and light themes; RTL/LTR mirroring and bidi handling of mixed content; reduced-motion behavior; no unintended horizontal scrolling.
- Mobile navigation, touch-first gallery controls, filter sheets, sticky purchase controls, and cart/checkout primary actions are reviewed for thumb reach and for not obscuring content or the virtual keyboard.

### 8.3 Separate mobile and desktop performance evaluation

- Core Web Vitals and engineering budgets in SYSTEM_ARCHITECTURE section 19.1 are measured **separately** for mobile and desktop; mobile results are never inferred from desktop runs.
- Mobile runs use constrained profiles (for example Slow 4G and Fast 3G emulation, with constrained CPU) in addition to unthrottled lab runs.
- Image transfer: verify the smallest suitable AVIF/WebP variant is selected on phones, first hero image respects the mobile budget, lazy loading and explicit dimensions prevent CLS, and no oversized desktop image is downloaded to a phone.
- JavaScript cost: verify the mobile JS budget and route budget, no heavy library, HTMX/Alpine payload within budget, and INP <= 200 ms on interactions (filters, gallery, quantity stepper, theme toggle, sticky bar).
- Font loading: subset Persian/Latin fonts, `font-display: swap`, preload only the above-the-fold font, total font transfer within budget, no layout shift when fonts load.
- Interaction latency and layout stability: sticky purchase bars, filter sheets, and HTMX swaps reserve space (CLS <= 0.1) and respond within the INP target.
- Results are recorded per device class and network profile; failed budgets block release until fixed or explicitly re-approved with a recorded trade-off.
````

### 7.3 Planned vs executed

- **Executed:** documentation-only checks (Part 9): repository verification, SHA-256 manifest, requirement/ODD/ADR/INV counts, stale-phrase scan, Mermaid structural syntax checks (bracket/header/name checks, not rendering), required-content checks.
- **Not executed:** no application tests, no database/constraint tests, no concurrency tests, no payment mock/sandbox tests, no LLM tests, no browser/mobile/performance/accessibility tests, no backup/restore test, no provider call, no Mermaid rendering (no `mmdc` installed). All test obligations in TEST_STRATEGY and INV-01..INV-25 are planned, not results.

---

## Part 8 — Architecture diagrams (exact final sources)

````mermaid
flowchart LR
    classDef person fill:#0f3d3e,stroke:#0f3d3e,color:#ffffff
    classDef system fill:#124e78,stroke:#0b3550,color:#ffffff
    classDef ext fill:#5b5b5b,stroke:#333333,color:#ffffff
    classDef ai fill:#7a3e9d,stroke:#4d2666,color:#ffffff

    guest["Guest customer"]:::person
    customer["Registered customer"]:::person
    owner["Owner"]:::person
    staff["Staff by role"]:::person

    subgraph platform["Aquatic Intelligence Platform"]
        store["Layer 1: Aquatic Store<br/>storefront, cart, checkout,<br/>orders, customer account, tracking"]:::system
        intel["Layer 2: Aquatic Intelligence<br/>species, knowledge center, compatibility,<br/>planner, AI assistant"]:::system
        bos["Layer 3: Aquatic Business OS<br/>inventory, breeding, orders,<br/>accounting, growth, reports"]:::system
        store --> intel
        bos --> intel
        bos --> store
    end

    payment["Payment providers<br/>Zarinpal, BalePay (candidate)"]:::ext
    email["Email and SMS providers<br/>(provider open)"]:::ext
    llm["LLM API provider<br/>(OpenAI-compatible)"]:::ai
    gsc["Google Search Console API<br/>(optional)"]:::ext
    maps["Shipping service providers<br/>(open decision)"]:::ext
    media["Object storage / CDN<br/>(open decision)"]:::ext

    guest -->|"browse, 3 AI messages"| store
    customer -->|"buy, track orders, manage aquariums"| store
    owner -->|"business dashboard, private ledger"| bos
    staff -->|"role-scoped back office"| bos

    store -->|"payment request, verify, refund"| payment
    store -->|"order notifications"| email
    bos -->|"shipping orchestration"| maps
    intel -->|"retrieval-grounded prompts"| llm
    bos -->|"SEO performance data"| gsc
    store -->|"images and documents"| media
    payment -->|"payment callback"| store
````

````mermaid
flowchart TB
    classDef proc fill:#124e78,stroke:#0b3550,color:#ffffff
    classDef data fill:#0f3d3e,stroke:#0a2a2a,color:#ffffff
    classDef ext fill:#5b5b5b,stroke:#333333,color:#ffffff

    browser["Browser<br/>Persian RTL / English LTR<br/>HTML + HTMX + Alpine.js + Tailwind CSS"]:::ext
    proxy["Reverse proxy (Caddy)<br/>TLS termination, static files,<br/>rate limit at edge"]:::proc

    subgraph app["Application containers (Docker Compose, one VPS)"]
        web["web<br/>Django 6.1 (gunicorn)<br/>storefront, dashboard, callbacks,<br/>payment result pages, owner ledger routes"]:::proc
        worker["worker<br/>background jobs<br/>outbox consumer, tasks,<br/>payment reconciliation, notifications<br/>(no private DB credential)"]:::proc
        scheduler["scheduler<br/>periodic jobs<br/>expiry, reconciliation, backups<br/>(no private DB credential)"]:::proc
    end

    subgraph state["Externalized state"]
        pg["PostgreSQL 18<br/>primary database aip<br/>business data + sessions"]:::data
        pgp["PostgreSQL 18<br/>separate database aip_private<br/>owner private ledger"]:::data
        redis["Redis<br/>cache, rate-limit counters,<br/>Celery broker (no sessions,<br/>no distributed locks)"]:::data
        storage["Object storage<br/>media and backups<br/>(provider open)"]:::data
    end

    llm["LLM provider API"]:::ext
    gw["Payment gateways"]:::ext
    smtp["SMS / email providers"]:::ext

    browser -->|"HTTPS 443"| proxy
    proxy -->|"HTTP, internal network"| web
    web -->|"aip_app role: reads/writes, sessions"| pg
    web -->|"aip_private_app role, owner routes only<br/>(web is the only process with the private credential)"| pgp
    web -->|"cache, rate-limit counters"| redis
    web -->|"enqueue tasks"| redis
    web -->|"media read/write"| storage
    web -->|"payment request/verify<br/>outside DB transactions"| gw
    worker -->|"aip_worker role: consume tasks, read outbox"| pg
    worker -->|"job queue"| redis
    worker -->|"send notifications"| smtp
    worker -->|"AI retrieval and completion jobs"| llm
    worker -->|"inquiry/verify unknown payments"| gw
    worker -->|"media processing"| storage
    scheduler -->|"dispatch periodic tasks"| redis
    scheduler -->|"aip_scheduler role: mark due jobs"| pg
    note["No worker/scheduler connection to aip_private.<br/>Backup and migration steps use separate credentials and keys."]
    note -.-> worker
    note -.-> scheduler
````

````mermaid
flowchart TB
    %% Dependency direction: arrows point HIGHER layer -> LOWER layer (L5 -> L0).
    %% A module never imports a module in a higher layer. Same-layer imports only where the dependency table allows them.
    %% L0 is the shared foundation (core is the shared kernel). Cycles are rejected by import-linter in CI.
    classDef l0 fill:#2d2d2d,stroke:#111111,color:#ffffff
    classDef l1 fill:#124e78,stroke:#0b3550,color:#ffffff
    classDef l2 fill:#0f3d3e,stroke:#0a2a2a,color:#ffffff
    classDef l3 fill:#8a5a00,stroke:#5c3c00,color:#ffffff
    classDef l4 fill:#5b2a6b,stroke:#3a1a45,color:#ffffff
    classDef l5 fill:#7a2e2e,stroke:#4f1c1c,color:#ffffff

    subgraph l5g["L5 Presentation (thin)"]
        admin_console["admin_console<br/>custom dashboard UI"]:::l5
        storefront["storefront templates<br/>in web project, no domain logic"]:::l5
    end

    subgraph l4g["L4 Finance and analytics (read-mostly)"]
        accounting["accounting<br/>business ledger, COGS, reports"]:::l4
        reporting["reporting<br/>BI read models, dashboards"]:::l4
        private_ledger["private_ledger<br/>owner-only, separate database"]:::l4
    end

    subgraph l3g["L3 Orchestration and experience"]
        cart["cart"]:::l3
        checkout["checkout<br/>orchestrates cart, inventory,<br/>shipping, promotions, orders, payments"]:::l3
        compatibility["compatibility"]:::l3
        aquariums["aquariums"]:::l3
        assistant["assistant<br/>gateway, conversations, retrieval"]:::l3
        seo["seo<br/>core, growth, assistant drafts"]:::l3
        cms["cms<br/>pages, page builder"]:::l3
        notifications["notifications"]:::l3
        support["support<br/>tickets, DOA claims"]:::l3
        reviews["reviews<br/>reviews, wishlist"]:::l3
    end

    subgraph l2g["L2 Domain"]
        catalog["catalog<br/>categories, products, attributes"]:::l2
        inventory["inventory<br/>stock pools, units, ledger"]:::l2
        livestock["livestock<br/>batches, readiness, passport"]:::l2
        breeding["breeding<br/>colonies, cycles, costs"]:::l2
        orders["orders<br/>order aggregate, statuses"]:::l2
        payments["payments<br/>intents, transactions, refunds"]:::l2
        shipping["shipping<br/>methods, zones, eligibility, packages"]:::l2
        promotions["promotions<br/>discounts, campaigns"]:::l2
        species["species<br/>species profiles"]:::l2
        knowledge["knowledge<br/>articles, reviews, sources"]:::l2
    end

    subgraph l1g["L1 Identity and access"]
        identity["identity<br/>users, auth, roles, MFA"]:::l1
        customers["customers<br/>profile, addresses"]:::l1
    end

    subgraph l0g["L0 Foundation (shared kernel: core)"]
        core["core<br/>platform config, feature flags"]:::l0
        audit["audit<br/>audit log"]:::l0
        jobs["jobs<br/>outbox, task dispatch, retries"]:::l0
        observability["observability<br/>logging, health, metrics"]:::l0
        media["media<br/>assets, variants, usage"]:::l0
    end

    l5g --> l4g
    l5g --> l3g
    l4g --> l2g
    l4g --> l3g
    l3g --> l2g
    l3g --> l1g
    l2g --> l1g
    l2g --> l0g
    l1g --> l0g
    l3g --> l0g
    l4g --> l0g
````

````mermaid
erDiagram
    USER ||--o| CUSTOMER_PROFILE : "has"
    CUSTOMER_PROFILE ||--o{ ADDRESS : "owns"
    CUSTOMER_PROFILE ||--o{ AQUARIUM_PROFILE : "saves"
    CUSTOMER_PROFILE ||--o{ ORDER : "places"
    CUSTOMER_PROFILE ||--o{ AI_CONVERSATION : "starts"

    CATEGORY ||--o{ CATEGORY : "parent of"
    CATEGORY ||--o{ PRODUCT : "groups"
    PRODUCT ||--o{ PRODUCT_IMAGE : "has"
    PRODUCT ||--o{ PRODUCT_ATTRIBUTE_VALUE : "has (unique product+definition)"
    ATTRIBUTE_DEFINITION ||--o{ PRODUCT_ATTRIBUTE_VALUE : "defines (type and product type copied)"
    PRODUCT_ATTRIBUTE_VALUE ||--o{ PRODUCT_ATTRIBUTE_CHOICE : "multi-choice options (parent must be multi_choice)"
    ATTRIBUTE_OPTION ||--o{ PRODUCT_ATTRIBUTE_VALUE : "selected option (single choice)"
    ATTRIBUTE_OPTION ||--o{ PRODUCT_ATTRIBUTE_CHOICE : "selected option (multi choice)"
    PRODUCT ||--o{ PRODUCT_SHIPPING_ASSIGNMENT : "classified by (shipping module, product UUID)"
    SHIPPING_CLASS ||--o{ PRODUCT_SHIPPING_ASSIGNMENT : "assigned as"

    PRODUCT ||--o| INVENTORY_ITEM : "is stocked as"
    INVENTORY_ITEM ||--o{ STOCK_POOL : "homogeneous readiness-class pools (one row per class)"
    INVENTORY_ITEM ||--o{ STOCK_UNIT : "individual unit (one exclusive state)"
    INVENTORY_ITEM ||--o{ STOCK_RESERVATION : "allocated by (one item per reservation)"
    STOCK_RESERVATION_GROUP ||--o{ STOCK_RESERVATION : "contains allocations (submission key unique)"
    STOCK_RESERVATION ||--o{ STOCK_MOVEMENT : "produces reserve/release/expire/commit"
    STOCK_POOL ||--o{ STOCK_MOVEMENT : "ledger entries (on_hand/reserved deltas)"
    STOCK_UNIT ||--o{ STOCK_MOVEMENT : "ledger entries (state transitions)"
    ORDER ||--o{ STOCK_RESERVATION_GROUP : "logical ref (opaque order UUID, no cross-module FK)"
    ORDER_LINE ||--o{ STOCK_RESERVATION : "logical ref (opaque order-line UUID, no cross-module FK)"
    BREEDING_BATCH ||--o{ STOCK_POOL : "produces pools (same batch_ref, via intake/reclassify service)"
    BREEDING_COLONY ||--o{ BREEDING_CYCLE : "has"
    BREEDING_CYCLE ||--o{ BREEDING_BATCH : "yields"
    SPECIES_PROFILE ||--o{ PRODUCT : "logical ref (opaque species UUID, no cross-module FK)"
    SPECIES_PROFILE ||--o{ BREEDING_COLONY : "classifies"
    SPECIES_PROFILE ||--o{ KNOWLEDGE_ARTICLE : "references"

    CART ||--o{ CART_LINE : "contains"
    CART_LINE }o--|| PRODUCT : "refers to (product UUID)"
    ORDER ||--o{ ORDER_LINE : "contains"
    ORDER_LINE }o--|| PRODUCT : "refers to (snapshot, product UUID)"
    ORDER ||--o{ SHIPMENT : "ships as"
    SHIPMENT ||--o{ SHIPMENT_ITEM : "groups"
    ORDER ||--o{ PAYMENT_INTENT : "paid by (order UUID)"
    PAYMENT_INTENT ||--o{ PAYMENT_ATTEMPT : "attempts (states: initiated/redirected/verification_pending/verified/failed/expired/unknown/amount_mismatch/reversed)"
    PAYMENT_ATTEMPT ||--o{ REFUND : "refunded by"
    LEDGER_ENTRY }o--|| PAYMENT_ATTEMPT : "posted from (event source key)"
    LEDGER_ENTRY }o--|| ORDER : "posted from (event source key)"
    LEDGER_ENTRY ||--o{ LEDGER_LINE : "has balanced lines (deferred trigger)"
    LEDGER_ENTRY ||--o| LEDGER_ENTRY : "reversal references one original (original unchanged; reversal not reversible)"
    SHIPMENT ||--o{ DOA_CLAIM : "may trigger"
    STOCK_MOVEMENT ||--o{ DOA_CLAIM : "may record loss"
````

````mermaid
sequenceDiagram
    autonumber
    actor C as Registered customer
    participant W as Django web (checkout / result page)
    participant INV as inventory service
    participant ORD as orders service
    participant PAY as payments service
    participant GW as Payment gateway (mock or sandbox)
    participant WK as worker (outbox / reconciliation)

    Note over C,W: Checkout submission — one short database transaction, no provider call inside it
    C->>W: POST checkout (cart, address, shipping method, submission key)
    W->>INV: reserve whole cart (reservation group, row locks in global order, one transaction)
    INV-->>W: group + allocation rows with expires_at
    W->>ORD: create order (CREATED, payment pending) and immutable line snapshots
    W->>PAY: create payment intent + first attempt (idempotent), status initiated, commit
    Note over W: transaction committed — no lock is held during provider call

    Note over W,GW: Payment initiation — provider call outside any database transaction
    W->>GW: create_payment (amount in Rial, currency IRR, callback; 3 s connect / 8 s read / 15 s total)
    alt provider accepted
        GW-->>W: authority + redirect URL
        W->>PAY: short transaction: store authority on this attempt, status redirected
        W-->>C: redirect to gateway
    else provider explicitly rejected
        GW-->>W: documented error
        W->>PAY: short transaction: attempt failed (order stays CREATED, retry allowed)
        W-->>C: payment error page with retry
    else timeout or ambiguous response
        GW-->>W: no usable answer
        W->>PAY: short transaction: attempt unknown (not failed), reconciliation queue
        W-->>C: result page says "payment status is being confirmed"; retry disabled
        Note over PAY: Any unresolved attempt (initiated/redirected/verification_pending/unknown)<br/>blocks a new attempt for the same intent until terminal resolution
    end

    C->>GW: pay
    GW-->>W: callback (Authority, Status OK or NOK)
    Note over W,GW: Callback step 1 — NOK and OK are triggers only; short transaction claims verification
    W->>PAY: correlate authority to stored attempt; lock Intent then Attempt; claim verification token
    Note over W: transaction committed — no lock held during verification

    Note over W,GW: Callback step 2 — verify/inquiry outside any database transaction
    W->>GW: verify (authority, expected amount in Rial; connect/read timeouts)
    alt verified (100) or correlated already-verified (101)
        GW-->>W: code 100 or correlated 101 with ref_id/fee
        Note over W,PAY: Callback step 3a — short transaction: record payment fact (no stock dependency)
        W->>PAY: lock Intent then Attempt; confirm attempt verified, intent authorized; outbox payment.captured
        Note over W,ORD,INV: Callback step 3b — separate short transaction: fulfilment
        W->>ORD: mark_paid(order, payment_ref)
        W->>INV: commit_reservation(order_ref) — lock Order, ReservationGroup, Reservations, Pools
        alt reservation active and stock available
            INV-->>W: sale movement, group committed
            Note over ORD: outbox order.paid in same transaction as sale
        else reservation expired/released or stock unavailable
            INV-->>W: shortfall recorded, stock never negative
            Note over ORD: order fulfillment/stock state NEEDS_STOCK_RESOLUTION;<br/>payment stays verified; owner alerted to refund or reallocate
        end
    else failed / amount mismatch
        GW-->>W: negative code (for example -50) or documented not-paid (-51)
        W->>PAY: short transaction: failed or amount_mismatch (mismatch opens reconciliation issue)
    else NOK verified as not paid
        GW-->>W: verify/inquiry not-paid result
        W->>PAY: short transaction: failed (only after server verification, never from query alone)
    else timeout or unreadable response
        GW-->>W: no usable answer
        W->>PAY: short transaction: attempt unknown (not failed) + queue reconciliation
    end

    W-->>C: result page served by web process from committed database state
    WK->>PAY: every minute: reconcile unknown/stale attempts via inquiry/verify, send notifications
    Note over PAY: Escalation: unknown > 10 min, stuck verification claim > 15 min;<br/>claim stale after 2 min can be reclaimed; new attempts stay blocked while unresolved
    Note over INV: Reservation expiry is deferred in bounded grace (30 min after expiry, max hold 60 min)<br/>while an attempt is unresolved; late verified capture yields NEEDS_STOCK_RESOLUTION
    Note over WK: worker never serves the payment result page and never holds the private ledger credential
````

````mermaid
flowchart TB
    classDef edge fill:#5b5b5b,stroke:#333333,color:#ffffff
    classDef proc fill:#124e78,stroke:#0b3550,color:#ffffff
    classDef data fill:#0f3d3e,stroke:#0a2a2a,color:#ffffff
    classDef risk fill:#7a2e2e,stroke:#4f1c1c,color:#ffffff

    users["Internet users"]:::edge
    dns["DNS + TLS certificates"]:::edge

    subgraph vps["Single VPS (production, Docker Compose)"]
        caddy["caddy<br/>reverse proxy, TLS,<br/>static file serving"]:::proc
        web["web x N<br/>gunicorn Django<br/>storefront, dashboard, callbacks,<br/>payment result pages, owner ledger"]:::proc
        worker["worker<br/>background tasks, reconciliation,<br/>notifications (no private DB credential)"]:::proc
        scheduler["scheduler<br/>cron-like periodic jobs<br/>(no private DB credential)"]:::proc
        pg["postgres<br/>business database aip<br/>+ separate database aip_private<br/>(separate roles; only web holds private role)"]:::data
        redis["redis<br/>cache, rate-limit counters, broker<br/>(no sessions, no distributed locks)"]:::data
        vol["named volumes<br/>pg_data, redis_data, media"]:::data
    end

    boundary["Stage 1 residual risk (ADR-013, ODD-27):<br/>web process compromise or host shell can reach both DB credentials.<br/>worker/scheduler have no private credential.<br/>Stage 2 (not built now): move private ledger to an isolated process."]:::risk

    backup["Backup/migration steps (separate process)<br/>separate DB roles and encryption keys"]:::proc
    offsite["Offsite backup storage<br/>(provider open, encrypted,<br/>separate keys per database)"]:::data
    obj["Media object storage / CDN<br/>(provider open)"]:::data

    users -->|"443"| dns
    dns --> caddy
    caddy --> web
    web -->|"aip_app role + sessions"| pg
    web -->|"aip_private_app role, owner routes (re-auth + MFA)"| pg
    web --> redis
    worker -->|"aip_worker role"| pg
    worker --> redis
    scheduler -->|"aip_scheduler role"| pg
    scheduler --> redis
    pg --> vol
    redis --> vol
    web --> obj
    caddy --> obj
    backup -->|"pg_dump both databases"| pg
    backup -->|"nightly encrypted dump"| offsite
    obj -.->|"versioned media backup"| offsite
    boundary -.-> web
    boundary -.-> backup
````

````mermaid
sequenceDiagram
    autonumber
    actor U as Visitor or customer
    participant W as Django assistant endpoint
    participant CTRL as access control and quota
    participant RAG as retrieval service
    participant LLM as LLM provider
    participant DB as PostgreSQL

    U->>W: send message (conversation id or guest token)
    W->>CTRL: identify actor, check workflow permission
    CTRL->>DB: guest message count / user quota / rate limit
    alt limit reached
        CTRL-->>U: require login or return quota message
    else allowed
        CTRL->>RAG: build retrieval query with actor scope
        RAG->>DB: search allowed sources only<br/>public catalog, species, knowledge,<br/>own orders, own aquariums
        DB-->>RAG: ranked chunks with metadata
        RAG-->>W: context + citations + permission tags
        W->>DB: store user message record
        W->>LLM: system prompt + context + history (timeout, token cap)
        alt provider available
            LLM-->>W: answer + citations
            W->>DB: store assistant message, token usage
            W-->>U: answer with cited sources
        else timeout or provider error
            W-->>U: friendly fallback message
            Note over W: storefront pages never depend on LLM
        end
    end
````

**Diagram status:** all seven were structurally checked by `tools/validate_docs_a02.py` (recognized Mermaid header, balanced brackets and parentheses, no stale `PAYMENT_TRANSACTION` or `core_outbox` names). **None was rendered** (`mmdc` is not installed; no Mermaid rendering engine was run). Visual verification is not claimed. Diagrams changed in A0.2: 02, 04, 05, 06; unchanged: 01, 03, 07.

---

## Part 9 — Final consistency and validation evidence

### 9.1 Validation commands and actual output

Persistent validator: `tools/validate_docs_a02.py` (read-only; does not modify files, does not render Mermaid, does not run application tests).

Command run (from repository root):

```text
python tools/validate_docs_a02.py
```

Actual output (exit code 0):

```text
Baseline requirement IDs: 84 (unique 84)
Traceability matrix rows: 84 (unique 84)
Open decisions: 28 (ODD-01..ODD-28)
ADR files: 21
Critial invariants: 25 (INV-01..INV-25)
Mermaid sources: 7

A0.2 key architecture checks:
- ADR-009 UNIQUE (id, definition_id) + composite FK: PASS
- ADR-009 authoritative multi-choice trigger: PASS
- ADR-010 split readiness pools: PASS
- ADR-011 unresolved retry block + capture step 3a: PASS
- ADR-012 functional-currency trigger: PASS
- ADR-013 worker/scheduler credential exclusion: PASS

Structural errors: 0
Warnings: 0
```

Repository verification commands (read-only) and actual results:

```text
git rev-parse HEAD
9f685435b9915d6788eb852b43fe45023f438ab1

git branch --show-current
main

git remote -v
origin https://github.com/Niknam1382/aquatic-intelligence-platform.git (fetch)
origin https://github.com/Niknam1382/aquatic-intelligence-platform.git (push)

git status --porcelain=v1
 M README.md
?? .gitignore
?? docs/
?? tools/
```

Snapshot manifest commands: `find docs README.md -type f -print0 | sort -z | xargs -0 sha256sum` before and after edits; before manifest `0bb64db6...` (38 files); after edit manifest `976b034c...` (38 files); comparison: 20 changed, 0 new, 0 deleted, 18 unchanged. No files were deleted; the only additions are this report and `tools/validate_docs_a02.py`.

### 9.2 Cross-document consistency matrix

| Critical design decision | SYSTEM_ARCHITECTURE | Relevant ADR | Product baseline | Open decisions | Traceability | Diagrams | Test strategy | Agree? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Attribute composite FK target, product-type applicability, multi-choice trigger | §9.1, §8 | ADR-009 | PRD-CAT-03 | — | PRD-CAT-03 | 04 | INV-22 | Yes |
| Homogeneous readiness pools, bucket equations, reservation group, grace window | §7.5, §9.2, §5.3 | ADR-010 | PRD-INV-06 | A-03, ODD-02/24 | PRD-INV-06 | 04, 05 | INV-21 | Yes |
| Outbox `OutboxEvent` / `jobs_outbox_event`, at-least-once, no ordering | §5.4, §6 jobs, §7.4 | ADR-004 | PRD-ID-03 | A-12 | PRD-ID-03 | 02, 05, 06 | Outbox tests | Yes |
| Payment unresolved blocks retry; NOK verified; capture step 3a before fulfilment 3b; lock order | §7.5, §9.5, §17 | ADR-011 | PRD-PAY-05 | ODD-15/18/28, A-16/A-17 | PRD-PAY-05, PRD-PAY-02 | 05 | INV-23 | Yes |
| Functional currency trigger; reversal triggers; canonical events; integer Rial; day-one cost data | §8.1, §13.1 | ADR-012 | PRD-ACC-05, PRD-ACC-06 | ODD-17/23/24/25/26 | PRD-ACC-05/06 | 04, 05 | INV-13 | Yes |
| Private ledger least privilege (web only credential), Stage 1/2 | §13.2, §17, §18 | ADR-013, ADR-017 | PRD-PRL-03 | ODD-27, A-05 | PRD-PRL-03 | 02, 06 | INV-24 | Yes |
| Mobile IA, visual, viewports, RTL/LTR, separate budgets, real devices | §16.4, §19.1 | ADR-002, ADR-016 | PRD-UX-04 | ODD-06 | PRD-UX-04 | 02, 03 | INV-25, MOB-01..16 | Yes |
| Identifier types (UUID `public_id`) for opaque refs | §5.3, §8 | ADR-003, ADR-009, ADR-010 | PRD-CAT-02, PRD-INV-06 | — | PRD-CAT-02 | 04 | INV-19/21/22 | Yes |
| Layer direction L5 → L0, same-layer exceptions, no cycles | §5.1, §5.2 | ADR-004 | PRD-ID-03 | — | PRD-ID-03 | 03 | Import-linter gate | Yes |

### 9.3 Contradictions found and resolution

| # | Contradiction found | Resolution |
| --- | --- | --- |
| 1 | ADR-009 composite FK referenced `(id, definition_id)` without a matching unique constraint | Added `UNIQUE (id, definition_id)` on `ProductAttributeValue`; declared in Django constraints and verified in schema tests (INV-22) |
| 2 | ADR-009 multi-choice integrity ambiguous between service and trigger | One authoritative trigger `catalog_assert_multi_choice_parent` with full specification; service check is UX only |
| 3 | ADR-009 missing product-type applicability | Copied `product_type_id` + two composite FKs; rule table distinguishes DB constraints from service rules |
| 4 | ADR-010 single pool readiness vs mixed batch | Option A homogeneous readiness pools; reclassify movement; derived quarantine/unavailable/damaged sums |
| 5 | ADR-010 `lost_total` mixed with buckets; formula double-count risk | `lost_total` is a historical counter derived from movements; formal equations and movement delta table |
| 6 | ADR-010 idempotency key per allocation could return stale plan | Group idempotency by `submission_key`; allocations are children; retry never re-plans |
| 7 | ADR-010 reservation expiry vs unknown payment | Bounded grace window (30 min, max hold 60 min), deferral, priority reconciliation, escalation, late capture → `NEEDS_STOCK_RESOLUTION` |
| 8 | ADR-011 unknown attempt allowed new attempt (double charge) | New attempts blocked while any attempt is unresolved; authority-less unknown resolved by operator evidence; T-31 added |
| 9 | ADR-011 `NOK` marked failed without verification | `NOK` is a trigger; verify/inquiry decides; late contradictory success correlated + issue |
| 10 | ADR-011 capture + inventory commit one transaction could lose payment fact | Step 3a records capture as durable fact; step 3b fulfilment separate; shortfall preserves payment |
| 11 | ADR-011 missing authoritative lock order and timeout/reconciliation parameters | §7.5 lock order table + ADR-011 lock-order table; timeout, retry, circuit breaker, schedules, escalation |
| 12 | ADR-012 "CHECK against configured functional currency" not implementable | BEFORE INSERT trigger reads `LedgerConfig`; posting service validates; cross-table CHECK wording removed |
| 13 | ADR-012 "minor units" and Rial/Toman ambiguity across docs | Canonical integer Rial + explicit `currency_code = IRR`; Toman display only via factor 10; ODD-17/26 boundaries defined without closing either |
| 14 | ADR-012 `order.delivered` not in event catalogue | Canonical `shipment.delivered` and `order.completed`; event catalogue §5.4; `order.delivered` marked non-canonical |
| 15 | ADR-012 reversal rules not enforced by exact mechanisms | CHECK, partial unique index, BEFORE/AFTER triggers; reversal equality deferred trigger; no draft state |
| 16 | ADR-013 web and worker both held both DB credentials | Least-privilege matrix: only `web` holds private credential; worker/scheduler none; backup/migrate separate; updated threat model, diagrams, A-05, ODD-27, PRD-PRL-03 |
| 17 | Outbox named `core_outbox` in ADR-004 and `OutboxEvent` in architecture | Canonical `OutboxEvent`, table `jobs_outbox_event`; contract details added; stale name removed |
| 18 | Cross-module IDs described as "UUID string or integer" | Explicit identifier type table in §5.3; all opaque refs use UUID `public_id`; deletion/orphan rules stated |
| 19 | Payment entity `PaymentAttempt` vs `PaymentTransaction` | Canonical `PaymentAttempt`; table/model names unified; diagrams updated |
| 20 | PRD-UX-04 was a single summary paragraph without full mobile IA, viewports, budgets, real-device matrix | Expanded PRD-UX-04, SYSTEM_ARCHITECTURE §16.4, TEST_STRATEGY §8 (MOB-01..16), traceability row; separate budgets and real-device gate added |
| 21 | Old A0.1 stock formula `available = on_hand - reserved - quarantined - unavailable - damaged` remained in tests/traceability/architecture | Replaced with homogeneous pool model equations everywhere |
| 22 | Tests called "three-step" callback | Updated to steps 1/2/3a/3b with safe retry and capture persistence |
| 23 | ADR-017 Stage 2 said "web/worker loses private DB credentials" | Updated to web/worker/scheduler; Stage 1 notes only web holds credential |

### 9.4 Stale statements

Validator stale-phrase scan reports 0 unresolved design hits. Explicit historical mentions of `core_outbox`, `order.delivered`, `PaymentTransaction`, and the old formula remain only in rejection/removal/context sentences in ADR-004, ADR-010, ADR-012, and this report. No stale design statement remains in the architecture, ADRs, baseline, matrix, tests, threat model, or diagrams.

### 9.5 Remaining limitations

- No Mermaid rendering (`mmdc` absent); only structural checks were run. Diagrams could still have layout/visual syntax issues.
- No database was run; all PostgreSQL constraint/trigger behavior is documented design, not experimentally verified.
- No application, provider, LLM, browser, mobile, or performance test exists or was run.
- SQL in ADRs is DDL-style specification, not a tested migration; trigger function bodies are described, not compiled.
- Zarinpal behavior is from official documentation checked 2026-12-15; sandbox contract (ODD-28) and BalePay docs (ODD-18) remain unverified.
- Validator is regex-based; it verifies presence/counts/stale terms, not semantic proof of every sentence.

---

## Part 10 — Independent self-critique and final readiness verdict

### 10.1 Top ten remaining technical risks

1. **Payment state machine complexity** (claim tokens, steps 3a/3b, reconciliation, operator resolution) is correct on paper but needs heavy implementation testing; a missed edge can still cause wrong payment state.
2. **Reservation grace window vs payment latency** may hold stock up to 60 minutes and still end in `NEEDS_STOCK_RESOLUTION`; operator workflow and refund tooling are not designed beyond policy hooks.
3. **Trigger-heavy database logic** (attribute trigger, functional currency trigger, deferred journal triggers, reversal trigger) depends on migration SQL, restore fidelity, and role separation; a superuser/migration role bypasses them.
4. **Outbox at-least-once without ordering** requires every consumer to be idempotent and order-tolerant; mistakes are subtle and appear only under retries.
5. **Single-VPS availability and Stage 1 private-ledger residual risk** (web-process or host compromise) remain accepted risks, not solved risks.
6. **PostgreSQL full-text Persian quality** (ODD-21) is unproven; search/filter UX could need an external engine later.
7. **Zarinpal IRT verify semantics and panel auto-verify state** (ODD-28) are unverified; Rial-only boundary is safe but restrictive, and uncertain initiation recovery relies on operator panel checks.
8. **Financial policy gaps** (ODD-23/24/25/26/04) mean accounting and profitability cannot be fully built; schema captures facts but reporting remains gated.
9. **Django 6.1 non-LTS** needs a planned 6.2 LTS upgrade; dependency compatibility is not tested.
10. **Mobile performance budgets** (cinematic imagery, Persian fonts, gallery, sticky bars) are targets without a prototype; real-device behavior is unmeasured.

### 10.2 Top ten unresolved business decisions

1. ODD-23 revenue recognition trigger and accounting policy.
2. ODD-24 inventory valuation/COGS method.
3. ODD-25 breeding cost and mortality allocation.
4. ODD-26 functional currency / multi-currency support.
5. ODD-17 store currency display/storage confirmation (Rial/Toman; canonical boundary is defined).
6. ODD-04 tax, invoice, and charges.
7. ODD-02 shipping methods, providers, zones, prices, coverage.
8. ODD-03 DOA and compensation policy.
9. ODD-12 legal rules for selling/shipping live species; ODD-13 license/media rights.
10. ODD-10 AI retention/deletion; ODD-27 private ledger Stage 1 risk acceptance / Stage 2 funding. (ODD-01, 05, 06, 07, 09, 11, 14, 16, 19, 20, 22 remain open release/operational decisions.)

All remain open; none was invented or silently closed.

### 10.3 Implementation ambiguity remaining

- Exact `attr`/`reclassify` service signatures and mapping from old pools to booking are implementation detail, not architecture.
- Whether `order.completed` or `shipment.delivered` is the recognition event depends on ODD-23; both are defined and idempotent.
- BalePay adapter, external search, notification providers, media provider, and private-ledger reports/Stage 2 remain open by decision.
- Operator UI for reconciliation issues, shortfall resolution, and manual attempt resolution is specified in behavior, not screen design.
- Exact timeout config values are initial defaults, to be confirmed at implementation.

### 10.4 Possibly unnecessarily expensive elements

- Full double-entry ledger with deferred triggers and reconciliation jobs is heavier than a simple transaction log, but required by accounting/audit requirements.
- Homogeneous split pools add reclassification steps and movement rows; justified by readiness integrity.
- Step 3a/3b split, claim tokens, and reconciliation queues add code paths; justified by real-money correctness.
- Testing matrix (concurrency, lock order, mock gateway, mobile device matrix, performance) is large; required for a serious commerce platform, but cost should be staged by milestone.
- `admin_console` importing all modules at L5 is simple but broad; keep it thin and capability-tested.

### 10.5 Security limitations

- Stage 1 private ledger is not protected from a compromised `web` process (RCE) or host/deployment shell; only business-role SQL, cross-module ORM queries, business-credential leaks, business-only dumps, and worker/scheduler direct access are blocked.
- Database triggers and grants can be bypassed by superuser/migration role; administrative boundary must be controlled.
- No security test has been executed; controls are design obligations.
- Provider verification depends on Zarinpal availability/correctness; manual operator resolution is a trust point and must be audited.
- No third-party analytics/embed budgets approved; any addition needs review.
- CSRF-exempt payment callbacks are safe only if they never grant session authority and only act through verified payment services.

### 10.6 Mobile UX weaknesses

- Visual acceptance is largely human review; only some criteria are automated. Cinematic quality vs performance is a real trade-off requiring prototyping.
- Real-device coverage is limited to at least one iPhone and one Android phone; many devices/browsers exist.
- Touch target exceptions for inline links/breadcrumbs need careful review.
- Sticky bars + virtual keyboard + safe areas are a common failure point; requires device testing.
- Persian typography/bidi quality depends on font subsetting and rendering tests that are not yet built.
- Mobile accessibility (screen-reader updates for cart/AI) needs manual testing beyond axe checks.

### 10.7 Database design requiring further review

- `ProductAttributeValue` composite FKs and the multi-choice trigger migration/restore behavior (needs schema/concurrency tests).
- Journal deferred constraint triggers, reversal equality trigger, functional-currency trigger, and runtime role grants (needs PostgreSQL tests with restricted role).
- `StockPool`/`StockUnit` CHECKs, reclassification movements, and the reservation grace-window interaction with payment state (needs concurrency tests).
- Lock order across modules under all combinations (checkout, expiry, callback, cancellation, reconciliation) needs deadlock tests.
- Outbox table retention/archiving and dead-letter replay operations need operational review.
- Partial unique indexes and conditional constraints should be checked by migration/schema tests.
- Two databases (`aip`, `aip_private`) migration/backup/restore procedure with separate roles must be rehearsed.

### 10.8 Final readiness verdict

**Verdict: READY WITH CONDITIONS**

**What is ready for implementation after Mission A0.2:**

- All critical architecture contradictions identified in Mission A0.1/A0.2 are corrected in the documents: ADR-009 composite FK/unique/trigger/product-type applicability; ADR-010 split readiness pools, formal bucket equations, reservation groups, coordinated grace expiry; ADR-011 safe retry, NOK verification, capture-before-fulfilment, lock order, timeouts/reconciliation; ADR-012 implementable functional-currency trigger, canonical integer-Rial money, reversal triggers, canonical events, day-one cost capture; ADR-013 least-privilege private-ledger credentials; ADR-004 canonical outbox contract; explicit identifier types; unified mobile architecture with measurable criteria.
- Priority A module boundaries, ownership, interface directions, lock order, payment/order/inventory boundaries, and database integrity mechanisms are defined well enough to start a foundation mission without guessing fundamental design.
- Remaining open business decisions are isolated to named feature slices and do not block foundation work.

**Conditions before/during implementation:**

1. Accept revised ADR-000 (versions) and ODD-08 in architecture review.
2. Keep all ADRs Proposed until review acceptance; no ADR is Accepted.
3. Before the related Priority A/B feature release: resolve ODD-01, ODD-02, ODD-04, ODD-12, ODD-17, ODD-19, ODD-23; before production provisioning: ODD-05, ODD-06, ODD-07, ODD-20; accept or fund ODD-27; before accounting/profitability A7: ODD-04, ODD-11, ODD-23, ODD-24, ODD-25, ODD-26; before IRT or auto-verify assumptions: ODD-28 sandbox proof; before BalePay: ODD-18 official docs.
4. Run the dependency compatibility check in Mission A1 (ODD-08).
5. Provide an owner-confirmed backup retention schedule and restore-test owner at deployment planning.

**Mission A1 may safely implement:**

- Repository skeleton, settings by environment, Docker Compose dev, CI (including import-linter and the architecture dependency contracts), lint/format/type checks, test framework, health checks, structured logging, initial security defaults.
- `identity` (custom user model), `core`, `audit`, `jobs` outbox (`OutboxEvent`, `jobs_outbox_event`, ProcessedEvent), `observability`, `media` base.
- Per-process DB roles in dev configuration: `web`, `worker`, `scheduler` business roles; **no private DB credential in worker/scheduler**.
- In A2: `catalog` with the full ADR-009 integrity model (composite FKs, `UNIQUE (id, definition_id)`, multi-condition CHECK, multi-choice trigger) and mobile-first storefront foundation against §16.4 viewports/budgets.

**Mission A1 must not implement before decisions/conditions:**

- Full payment adapters before provider contract confirmation and ODD-28 sandbox proof (Rial-only mock adapter/interface work is allowed; no IRT request path, no automatic retry creating new sessions).
- Revenue recognition and COGS postings before ODD-23/ODD-24.
- Inventory valuation or breeding cost capitalization/allocation before ODD-24/ODD-25 (data capture is allowed).
- Multi-currency accounting before ODD-26.
- Production private ledger before ODD-27 acceptance; never claim Stage 1 isolates a compromised web process or host.
- IRT request support before ODD-28; BalePay adapter before ODD-18.
- Any application feature beyond the foundation until the independent architecture review accepts the revised ADRs.

**Not claimed:** `READY FOR IMPLEMENTATION` is not given unconditionally, and no claim of production readiness or tested behavior is made. Mission A1 has not been started. Independent architecture review is the next required step.
