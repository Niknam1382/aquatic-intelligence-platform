# Architecture Decision Record Index

- **Date:** 2026-12-16
- **Index owner:** Technical lead
- **Review state:** All ADRs are **Proposed**. They are subjects of the architecture review before Mission A1. ADRs 000, 002, 004, 005, 006, 009, 010, 011, 012, 013, 015, 017, and 018 were revised in Mission A0.1; ADRs 004, 009, 010, 011, 012, and 013 were revised in Mission A0.2 and A0.4; ADRs 004, 010, 011, and 012 were revised in Mission A0.5. No ADR is Accepted.

Status meanings:
- **Proposed** — recommended by Mission A0 / revised by Mission A0.1, not yet accepted.
- **Accepted** — accepted in architecture review (none yet).
- **Superseded** — replaced by a later ADR (none yet).

| ADR | Title | Status | Date | Related open decisions |
| --- | --- | --- | --- | --- |
| [ADR-000](ADRs/ADR-000-version-selection.md) | Runtime and framework version selection | Proposed | 2026-12-15 | ODD-08 |
| [ADR-001](ADRs/ADR-001-modular-monolith.md) | Modular monolith architecture | Proposed | 2026-12-15 | — |
| [ADR-002](ADRs/ADR-002-django-frontend.md) | Django-centered frontend with HTMX and Alpine.js | Proposed | 2026-12-15 | — |
| [ADR-003](ADRs/ADR-003-postgresql-data-ownership.md) | PostgreSQL as primary database with explicit data ownership | Proposed | 2026-12-15 | ODD-21 |
| [ADR-004](ADRs/ADR-004-module-communication.md) | Internal module communication and consistency boundaries | Proposed | 2026-12-15 | — |
| [ADR-005](ADRs/ADR-005-background-jobs.md) | Background jobs and scheduling | Proposed | 2026-12-15 | — |
| [ADR-006](ADRs/ADR-006-redis-cache-state.md) | Cache and shared-state strategy with Redis | Proposed | 2026-12-15 | — |
| [ADR-007](ADRs/ADR-007-authentication-user-model.md) | Authentication and user model strategy | Proposed | 2026-12-15 | ODD-05 |
| [ADR-008](ADRs/ADR-008-bilingual-url-content.md) | Bilingual content and URL strategy | Proposed | 2026-12-15 | ODD-19 |
| [ADR-009](ADRs/ADR-009-dynamic-product-attributes.md) | Dynamic product attributes | Proposed | 2026-12-15 | — |
| [ADR-010](ADRs/ADR-010-live-inventory-concurrency.md) | Live inventory model and concurrency control | Proposed | 2026-12-15 | — |
| [ADR-011](ADRs/ADR-011-payment-boundaries.md) | Payment integration boundaries, external calls, and idempotency | Proposed | 2026-12-15 | ODD-15, ODD-18, ODD-28 |
| [ADR-012](ADRs/ADR-012-financial-ledger.md) | Business financial ledger, immutability, and accounting semantics | Proposed | 2026-12-15 | ODD-04, ODD-11, ODD-23, ODD-24, ODD-25, ODD-26 |
| [ADR-013](ADRs/ADR-013-owner-private-ledger-isolation.md) | Owner private ledger isolation | Proposed | 2026-12-15 | ODD-14, ODD-27 |
| [ADR-014](ADRs/ADR-014-ai-provider-secrets.md) | AI provider abstraction and secret management | Proposed | 2026-12-15 | ODD-10 |
| [ADR-015](ADRs/ADR-015-rag-permission-retrieval.md) | RAG and permission-aware retrieval | Proposed | 2026-12-15 | ODD-10 |
| [ADR-016](ADRs/ADR-016-media-storage-abstraction.md) | Media storage abstraction | Proposed | 2026-12-15 | ODD-06 |
| [ADR-017](ADRs/ADR-017-deployment-topology.md) | Deployment topology and growth path | Proposed | 2026-12-15 | ODD-07, ODD-22, ODD-27 |
| [ADR-018](ADRs/ADR-018-observability-audit.md) | Observability and audit logging | Proposed | 2026-12-15 | ODD-22 |
| [ADR-019](ADRs/ADR-019-deterministic-compatibility.md) | Deterministic compatibility engine separate from AI | Proposed | 2026-12-15 | ODD-09 |
| [ADR-020](ADRs/ADR-020-content-approval-workflow.md) | Content approval workflow for knowledge and AI-assisted changes | Proposed | 2026-12-15 | ODD-09 |

## Mission A0.1 revision notes

- **ADR-000:** corrected Python 3.14 lifecycle (regular bugfix to October 2027, source-only security to October 2030), Django feature provenance (CSP/partials/Tasks from 6.0), PostgreSQL 18 versus 19 rationale and revisit conditions, sources and check dates.
- **ADR-002:** made mobile a first-class product surface (PRD-UX-04) with separate budgets.
- **ADR-004, ADR-006, ADR-005, ADR-017:** fixed dependency direction to L5 → L0; removed Redis sessions and Redis distributed locks; sessions in PostgreSQL; external calls outside locks; payment result page served by web.
- **ADR-009:** replaced the impossible cross-table CHECK with copied discriminator + composite FK + row-local CHECK + option composite FK; moved shipping classification to `shipping` and species reference to an opaque ID.
- **ADR-010:** defined disjoint stock buckets, reservation granularity per order-line allocation, cross-module opaque refs, unknown-outcome/expiry/re-arm/shortfall behavior; corrected the ER relationship direction.
- **ADR-011:** external provider calls outside DB transactions/locks, short claim/verify/apply callback steps (refined in A0.2 to steps 1/2/3a/3b), timeout = unknown, verification claim, Zarinpal contracts (Rial/IRT amount semantics, code 101 correlation, auto-verify, sandbox tests) with ODD-28 for remaining ambiguity.
- **ADR-012:** posted entries immutable with new linked reversal entries; capture/receipt/advance/revenue/COGS/fees/settlement separated; deferred constraint trigger + restricted grants for balance enforcement; single functional currency boundary; ODD-23/24/25/26 for policy decisions.
- **ADR-013:** honest threat boundary for Stage 1 single-process design with accepted residual risk (ODD-27) and Stage 2 separate owner-ledger process not yet built.
- **ADR-015, ADR-018:** rewording from "is tested" to "must be verified by tests during implementation".

## Mission A0.2 revision notes

- **ADR-004:** canonical outbox names fixed: model `OutboxEvent`, table `jobs_outbox_event`; producer/consumer permissions, schema versioning, retention, dead-letter, replay, PII rules, at-least-once and no-ordering-guarantee contract written.
- **ADR-009:** added missing `UNIQUE (id, definition_id)` on `ProductAttributeValue` as the composite FK target; added copied `product_type_id` with two composite FKs for product-type applicability; defined one authoritative trigger (`catalog_assert_multi_choice_parent`) with timing, event, lookup, insert/update behavior, concurrency, migration, and failure behavior; added complete rule-to-mechanism integrity table distinguishing database constraints, trigger, and service rules.
- **ADR-010:** chose Option A (homogeneous readiness pools by readiness class) to fix the mixed-batch readiness contradiction; formal bucket and movement delta table; `lost_total` defined as a historical counter derived from movements; reservation groups keyed by submission key; full-cart and group-level expiry atomicity; expiry coordinated with unresolved payment attempts through a bounded grace window and max hold; late capture yields `NEEDS_STOCK_RESOLUTION`.
- **ADR-011:** unresolved payment attempts block new attempts; uncertain initiation handled with operator evidence; callback `NOK` verified via verify/inquiry; capture recorded in step 3a before fulfilment in step 3b; complete attempt and intent state-machine tables; authoritative lock order; timeout, retry, circuit-breaker, escalation, and reconciliation parameters; Zarinpal inquiry/refund added with sources.
- **ADR-012:** functional currency enforced by a BEFORE INSERT trigger reading `LedgerConfig` (cross-table CHECK removed); canonical integer-Rial money and Rial/Toman boundary; reversal triggers and no-draft rule; canonical events `shipment.delivered`/`order.completed` replace `order.delivered`; day-one cost capture for ODD-24/ODD-25; accounting event reliability table.
- **ADR-013:** least-privilege process credential matrix; only `web` holds the private DB credential in Stage 1 (`worker`/`scheduler` have none); Stage 1 and Stage 2 privileges explicit; MFA and 15-minute re-auth stated.

## Mission A0.4 revision notes

- **ADR-004:** processed outbox rows archive after 30 days, but `ProcessedEvent` rows for financial and stock handlers are retained indefinitely; journal/movement unique keys are the permanent idempotency guard.
- **ADR-010:** `InventoryItem.tracking_mode` (`pool`/`unit`) prevents double counting; `StockUnit.animal_ref` uniquely links one `IndividualAnimal`; a breeding batch creates one pool per readiness class; `ready_for_shipping` is fulfilment staging and never saleable; A0.4 allowed reserved staging, which A0.5 replaced: `ready_for_shipping` now holds only committed stock, reserved stock is never reclassified, and committed stock moves only between `ready_for_sale` and `ready_for_shipping`; `payment_hold_reason`/`payment_hold_until` replace the inventory→payments read dependency.
- **ADR-011:** stored attempt/intent states use `captured` (no `authorized`); `amount_mismatch` is unresolved, not terminal; step 3a sets an inventory capture hold; step 3b recovery via `fulfil_captured`/outbox; expiry never locks or reads payments.
- **ADR-012:** functional-currency trigger reads `LedgerConfig` with `FOR SHARE`; single-row config is immutable while entries exist; column names `debit_amount_rial`/`credit_amount_rial`; A0.4 assigned `settlement.recorded` to accounting, which A0.5 replaced: `payments` owns provider `PaymentSettlement` facts and emits `settlement.recorded`; `accounting` consumes it and owns the ledger posting.
- **ADR-013:** no module imports `private_ledger`; `admin_console` only links to `/owner/ledger/`; Stage 1/Stage 2 matrix unchanged and ODD-27 remains open.

## Mission A0.5 revision notes

- **ADR-004:** outbox retention and financial dedupe wording aligned with settlement ownership; no change to delivery semantics.
- **ADR-010:** pools now store `on_hand`, `reserved`, `committed`; `available = on_hand - reserved - committed` only for `ready_for_sale`; capture and order commitment keep physical stock present; packing and delivery are zero-delta; dispatch is the physical stock-exit event; movement table adds commitment, commit release, packing, dispatch, delivery, damage, damage-to-loss, customer return, supplier return; unit states add committed, packed, dispatched, delivered, returned, supplier_returned; reserved stock cannot be reclassified; committed stock moves only between `ready_for_sale` and `ready_for_shipping`; `ready_for_shipping` holds only committed stock.
- **ADR-011:** Checkout creates Order and PaymentIntent only; `payments.services.initiate` is the single PaymentAttempt creator/claimer; step 3a records capture, sets order `financial_status = paid` and emits `order.paid`; step 3b commits inventory only (`reserved -> committed`) or records shortfall without changing financial status; physical stock exits at dispatch; state tables include all required effect columns; `payments` owns `PaymentSettlement` facts and emits `settlement.recorded`.
- **ADR-012:** `payments` owns provider `PaymentSettlement` facts and settlement import/reconciliation, emits `settlement.recorded`; `accounting` consumes the event and owns settlement ledger postings; journal integrity, reversal, currency, and ODD-23/24/25 gates unchanged.

## Extra ADRs beyond the mission minimum

- **ADR-000** records version verification with sources and dates, as required by rule 12.
- **ADR-019** records the hard separation between the deterministic compatibility engine and AI.
- **ADR-020** records the human approval workflow that spans knowledge, SEO, and rules.

## Planned future ADRs (not written yet)

These topics are deferred until the related feature is designed or a decision is made. They are not written now to avoid recording obvious or premature decisions.

- Search engine choice (after ODD-21 spike).
- Owner private ledger reporting model (after ODD-14).
- Owner private ledger Stage 2 process isolation (after ODD-27).
- Notification provider integration once ODD-05 and ODD-20 are decided.
- Multi-currency ledger design (after ODD-26) and inventory valuation/cost layer design (after ODD-24/25).
