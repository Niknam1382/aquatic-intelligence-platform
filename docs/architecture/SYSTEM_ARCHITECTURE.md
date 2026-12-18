# System Architecture

- **Product:** Aquatic Intelligence Platform (working name)
- **Document status:** Architecture proposal for Mission A0.5 (final architecture consistency closure). Not implemented.
- **Version:** 1.4 (Mission A0.5); Mission A0 version 1.0, A0.1 version 1.1, A0.2 version 1.2, and A0.4 version 1.3 preserved in history
- **Date:** 2026-12-16
- **Final report:** [MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md](../reports/MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md)
- **Previous approval package:** [MISSION_A0_4_ARCHITECTURE_APPROVAL_PACKAGE.md](../reports/MISSION_A0_4_ARCHITECTURE_APPROVAL_PACKAGE.md) (preserved)
- **Previous closure report:** [MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md](../reports/MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md) (preserved)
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
13. Stock pools are homogeneous by readiness class; each pool stores `on_hand`, `reserved`, and `committed`; `available = on_hand - reserved - committed` only for `ready_for_sale` pools; `lost_total` and `dispatched_total` are historical counters derived from movements and are never buckets.
14. A product attribute value cannot contradict its definition's data type, use a definition or option of another definition or product type, or link a multi-choice option to a non-multi-choice parent.
15. Reservation groups are idempotent by submission key; a retried submission returns the existing group and never re-plans allocations.
16. Reservation expiry is coordinated with unresolved payments: a bounded grace window defers expiry, and a late verified capture is recorded as a payment fact with `financial_status = paid` and `stock_status = needs_stock_resolution` (never negative stock).
17. Journal entries cannot commit unbalanced; posted entries are immutable; reversal is a new linked entry; functional currency is enforced by a database trigger, not a cross-table CHECK.
18. All monetary values are integer Rial with an explicit currency code; Toman is a display denomination (1 Toman = 10 Rial) with no silent conversion anywhere.
19. Outbox events use one canonical name (`OutboxEvent`, table `jobs_outbox_event`), at-least-once delivery, and idempotent consumers. Financial deduplication evidence is retained long enough to prevent repeated accounting effects.
20. Every `InventoryItem` has one immutable `tracking_mode` (`pool` or `unit`); a pool-mode item never has `StockUnit` rows and a unit-mode item never has `StockPool` rows. One `IndividualAnimal` maps to exactly one `StockUnit` through a unique opaque `animal_ref`; livestock owns identity and inventory owns current state.
21. Only `ready_for_sale` pools and `available` units enter a cart. `ready_for_shipping` is a fulfilment staging class that holds only committed stock: it is never offered in cart and never adds saleable quantity. A reclassification transfer preserves total quantity and cannot lose or duplicate a unit; reserved stock is never reclassified and committed stock moves only between `ready_for_sale` and `ready_for_shipping`.
22. Inventory expiry reads only its own reservation hold fields. Payments sets and clears holds through inventory services (`protect_reservation`, `mark_captured`, `release_reservation`, `commit_reservation`); inventory never imports or queries payments. A captured payment awaiting commitment cannot expire its reservation.
23. Payment attempt and intent states use `captured` for a provider-confirmed payment; `authorized` is not a stored state. `amount_mismatch` is unresolved, blocks a new attempt, and keeps reconciliation open until an operator resolves it with evidence.
24. A crash between payment capture and inventory commitment is recovered by an idempotent fulfilment sweep; the capture fact is never lost, the order stays `financial_status = paid`, and stock is never decremented twice.
25. Checkout creates the `Order` and `PaymentIntent` only. `payments.services.initiate` is the single owner of `PaymentAttempt` creation and claiming; no duplicate attempt is created by retry or concurrent calls.
26. `order.paid` means successful financial payment receipt and is emitted by `orders` in step 3a with the verified capture fact. Inventory commitment is a separate fact with event `inventory.stock_committed`; physical stock stays `on_hand` through capture, commitment, and packing; dispatch is the physical stock-exit event; delivery never changes quantity a second time.
27. `payments` owns provider `PaymentSettlement` facts, settlement import, and settlement reconciliation, and emits `settlement.recorded`; `accounting` consumes the event and owns the settlement ledger posting. `accounting` never imports payments and `payments` never writes journal tables.
28. Every movement in ADR-010 section 5 is append-only and balanced: packing and delivery have zero bucket deltas; dispatch decreases `on_hand` and `committed` once; damage preserves total `on_hand`; customer returns create a new movement and never rewrite dispatch; `lost_total` never acts as a bucket.
29. The global lock order includes Shipment and ShipmentItem after StockPool/StockUnit; no external provider call runs inside any transaction or lock.

**Readiness verdict:** READY FOR INDEPENDENT APPROVAL. See [section 24](#24-architecture-readiness-verdict).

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
| promotions | L2 | core, audit, catalog, identity | A |
| shipping | L2 | core, audit, jobs, media, catalog (product refs), orders (status refs only), customers (address read), inventory (packing/dispatch/delivery services) | A |
| payments | L2 | core, audit, jobs, identity, orders (status update via service), inventory (reservation hold/commit/release services) | A |
| orders | L2 | core, audit, jobs, catalog (read), identity | A |
| livestock | L2 | core, audit, media, inventory (service), catalog (refs), species (read, optional) | B |
| breeding | L2 | core, audit, inventory (intake service), species (read), identity | B |
| species | L2 | core, audit, media | B |
| knowledge | L2 | core, audit, media, species (read) | B |
| cart | L3 | core, catalog (read), inventory (availability query) | A |
| checkout | L3 | cart, catalog, inventory, promotions, shipping, orders, payments, customers, core, audit | A |
| reviews | L3 | core, audit, catalog (read), orders (purchase check), media, identity | A |
| cms | L3 | core, audit, media, catalog (read for product blocks), knowledge (read), species (read), reviews (read approved reviews) | A |
| seo | L3 | core, audit, media, jobs, catalog/knowledge/cms/species (read via queries) | A |
| notifications | L3 | core, jobs, customers (contact data via query) | A |
| support | L3 | core, audit, orders (read), shipping (read), inventory (loss service), media, customers | B |
| compatibility | L3 | core, species (read) | B |
| aquariums | L3 | core, audit, species (read), compatibility (service), customers, catalog (read) | B |
| assistant | L3 | core, audit, jobs, media, catalog/species/knowledge/seo (read), orders (own read), aquariums (own read), customers (language preference) | B |
| reporting | L4 | read services of orders, inventory, payments, accounting, shipping, breeding, catalog | B |
| accounting | L4 | core, audit, jobs, catalog; commerce facts only through outbox events and read-only UUID references (no import of any commerce module; consumes events) | B |
| private_ledger | L4 | core, audit, identity (owner check only; separate DB) | B |
| admin_console | L5 | all business modules via their service/query interfaces (never private_ledger) | A |

Same-layer edges in this table are explicit, individually listed exceptions. Any edge not listed (including every upward edge to a higher layer) is forbidden by the import-linter contract. A module with no row entry for another module must not import it; for example `catalog` does not list `shipping` or `species`, so it may not import them.

**Same-layer exception table (all same-layer edges, each justified):**

| Layer | Source → Target | Justification | Acyclic check |
| --- | --- | --- | --- |
| L0 | `media` → `audit` | Media writes audit records for upload/usage changes | `audit` imports only `core` |
| L2 | `inventory` → `catalog` | Validate product existence by UUID at service boundary; no catalog model import | `catalog` does not import `inventory` |
| L2 | `promotions` → `catalog` | Read product and price eligibility for discount quotes; no catalog write | `catalog` does not import `promotions` |
| L2 | `shipping` → `catalog` | Read product references and published state for classification/quotes | `catalog` has no shipping field or import |
| L2 | `shipping` → `orders` | Read order status through `orders.queries`; shipping does not write orders | `orders` does not import `shipping` |
| L2 | `shipping` → `inventory` | Call `inventory.services.pack_order_lines`, `dispatch_order_lines`, and `record_delivery` at packing, dispatch, and delivery; inventory never imports shipping | `inventory` does not import `shipping` |
| L2 | `payments` → `orders` | Read order total and call `orders.services.mark_paid` / `mark_refunded` | `orders` does not import `payments` |
| L2 | `payments` → `inventory` | Call reservation hold, capture-mark, release, and commit services; inventory never imports or queries payments | `inventory` does not import `payments` |
| L2 | `livestock` → `inventory` | Call inventory intake/readiness services; inventory never imports livestock | `inventory` does not import `livestock` |
| L2 | `livestock` → `catalog` | Read product references for intake/passport; catalog never imports livestock | `catalog` does not import `livestock` |
| L2 | `livestock` → `species` | Read species profile by query; species never imports livestock | `species` imports no L2 module |
| L2 | `breeding` → `inventory` | Call inventory intake service; inventory never imports breeding | `inventory` does not import `breeding` |
| L2 | `breeding` → `species` | Read species profile; species never imports breeding | `species` imports no L2 module |
| L2 | `knowledge` → `species` | Reference species profile; species never imports knowledge | `species` imports no L2 module |
| L3 | `checkout` → `cart` | Orchestration reads and clears the cart through cart services | `cart` imports no L3 module |
| L3 | `seo` → `cms` | Read published page slugs/titles and request approval-gated page updates through cms services | `cms` does not import `seo` |
| L3 | `cms` → `reviews` | Render approved review blocks through read-only review queries | `reviews` does not import `cms` |
| L3 | `assistant` → `seo` | Read public URLs and metadata for citations | `seo` does not import `assistant` |
| L3 | `assistant` → `aquariums` | Read only the requesting user's own aquarium profiles | `aquariums` does not import `assistant` |
| L3 | `aquariums` → `compatibility` | Call `compatibility.evaluate(input)` with plain values | `compatibility` imports only `core`, `audit`, `species` |
| L2 | `orders` → `catalog` | Read product snapshot data at order creation; catalog does not import orders | `catalog` does not import `orders` |

The following edges are same-layer only in the table above and have no reverse edge: `promotions` → `catalog` (`catalog` never imports `promotions`); `shipping` → `orders`/`customers` (neither imports `shipping`); `payments` → `orders` and `payments` → `inventory` (`orders` and `inventory` never import `payments`); `inventory` never imports `payments`; `checkout` → `cart` (`cart` never imports `checkout`); `seo` → `cms` → `reviews` (`cms` never imports `seo`; `reviews` imports neither); `assistant` → `seo`/`aquariums` (neither imports `assistant`); `aquariums` → `compatibility` (`compatibility` never imports `aquariums`); `orders` → `catalog` (`catalog` never imports `orders`); `catalog` → `identity` (L2→L1, downward). `support` → `shipping` is L3→L2 (downward). `seo` reads `catalog`, `knowledge`, `cms`, `species` through queries; none of them imports `seo`. `assistant` reads `orders` and `aquariums` through scoped queries; neither imports `assistant`. `reporting` and `accounting` import only lower-layer modules; none of those modules imports `accounting` or `reporting`. `private_ledger` imports only `core`, `audit`, `identity`. **No module imports `private_ledger`.** Its URLs are mounted directly from the `private_ledger` app in the project URL configuration; `admin_console` renders a plain link to `/owner/ledger/` only. `reporting`, `accounting`, `assistant`, `seo`, and customer-facing code never import it. No dependency cycle exists in the allowed-edge graph; import-linter enforces the layered contract and a cycle check in CI.

### 5.2 Cycle analysis

- `checkout` sits above `cart`, `orders`, `payments`, `inventory`, `shipping`, `promotions` and depends on them downward. Those modules never import `checkout`.
- `orders` does not import `payments`, `shipping`, or `inventory`. It exposes `mark_paid`, `mark_refunded`, `mark_fulfilment_status`, and status transition services called by `checkout`, `payments`, and `shipping`.
- `inventory` does not import `orders` or `payments`. Reservations store `order_ref` as an opaque UUID set by `checkout`. Payment coordination is one-directional: `payments` calls `inventory.services.protect_reservation`, `mark_captured`, `release_reservation`, and `commit_reservation`; inventory expiry reads only its own `payment_hold_reason` and `payment_hold_until` fields. `inventory` never reads payment state.
- Same-layer experience edges are acyclic: `checkout` → `cart`; `seo` → `cms` → `reviews`; `assistant` → `seo` and `assistant` → `aquariums`; `aquariums` → `compatibility`. No reverse edge exists.
- `shipping` reads order status through `orders.queries` only; `shipping` calls `inventory` packing/dispatch/delivery services to change stock state at handover; `inventory` never imports `shipping`. `orders` stores no shipping rule logic. `shipping` owns product shipping classification (`ProductShippingClass`, `ProductShippingAssignment`) and reads catalog product references; `catalog` never imports `shipping` and has no shipping field.
- `catalog` stores `primary_species_ref` as an opaque UUID (no FK, no import of `species`). The L5 presentation layer composes product and species data from `catalog.queries` and `species.queries`; `species` never imports `catalog`.
- `livestock` calls `inventory` services downward; `inventory` never imports `livestock`. `livestock` and `knowledge` may read `species` (listed same-layer exception). `breeding` calls `inventory` intake/reclassify services and never keeps a stock quantity of its own.
- `inventory` stores opaque `order_ref` and `order_line_ref` strings and never imports `orders` or `checkout`; `orders` and `checkout` call inventory services/queries and never read inventory tables directly.
- `media` never imports content modules; usage registration is done by the calling module into `media.services.attach_usage`.
- `seo` reads content through low-level module queries and never writes content; content modules do not import `seo` (their templates receive SEO data via `seo.queries` from views).
- `aquariums` calls `compatibility.evaluate(input)` and passes plain values; `compatibility` never imports `aquariums`. The dependency table row for `compatibility` is: `core`, `audit`, `species` only.
- `accounting` receives business facts through outbox events and read-only references; no commerce module imports `accounting` and `accounting` does not import `private_ledger`.
- No module imports `private_ledger`. Its URLs are mounted from its own app; `admin_console` only links to `/owner/ledger/`.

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
| `PaymentIntent`, `PaymentAttempt`, `Refund`, `PaymentSettlement` | UUID `public_id` (unique); internal bigint `id` | `payments` | Public payment result/callback route uses intent UUID; `PaymentSettlement` facts are owned by `payments` and referenced by `settlement.recorded` |
| `Shipment`, `ShipmentItem` | UUID `public_id` (unique) | `shipping` | Events use shipment UUID |
| `SpeciesProfile` | UUID `public_id` (unique) | `species` | `Product.primary_species_ref` is this UUID; breeding/knowledge/aquariums/compatibility use it |
| `BreedingBatch`, `BreedingCycle`, `BreedingCost` | UUID `public_id` (unique) | `breeding` | `batch_ref`, `breeding_cost_ref` opaque UUIDs in `inventory`/`accounting`; a breeding batch has no stock quantity |
| `LivestockBatch`, `IndividualAnimal`, `PassportPublication` | UUID `public_id` (unique) | `livestock` | `IndividualAnimal.public_id` is the only identity for a unique animal; public passport URL uses the publication UUID |
| `InventoryItem`, `StockPool`, `StockUnit`, `StockReservation*` | Internal bigint `id`; `StockReservationGroup.public_id` UUID | `inventory` | Internal IDs never leave `inventory`; other modules use product/order UUIDs and `animal_ref` through services |
| `IndividualAnimal` ↔ `StockUnit` link | `StockUnit.animal_ref` UUID (UNIQUE, opaque, no FK) | `inventory` stores the link; `livestock` owns the animal | One animal has exactly one stock unit; livestock reads current state through `inventory.queries.stock_unit_for_animal(animal_ref)` |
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
| orders | shipping / payments | status and total references | Service/query calls through `orders.services` / `orders.queries` | payments reads order total and calls `mark_paid` / `mark_refunded`; shipping reads status and calls fulfilment service | payments/shipping never write order tables directly | payments/shipping (L2) → orders (L2, listed) | Order financial, fulfilment, and stock statuses are separate fields; shipment updates via service and audit |
| payments | orders, inventory | capture confirmation, hold, and fulfilment | Checkout creates Order and PaymentIntent only; `payments.services.initiate` creates/claims PaymentAttempt. Step 3a short transaction locks intent/attempt, marks attempt `captured` and intent `captured`, calls `inventory.services.mark_captured(order_ref)` (no-expiry hold), calls `orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)` (sets order `financial_status = paid`, emits `order.paid`), and emits `payment.captured`; on initiation/unresolved outcome payments calls `inventory.services.protect_reservation(order_ref)`; step 3b calls `inventory.commit_reservation(order_ref)` and `orders.mark_stock_outcome(order_ref, outcome)` in a separate short transaction; shortfall sets `stock_status = needs_stock_resolution` without changing `financial_status`; `payments` owns `PaymentSettlement` and emits `settlement.recorded` | payments reads order total/status; no direct table reads | payments never edits order lines or stock tables directly; inventory never imports payments; accounting only consumes settlement events | payments (L2) → orders/inventory (L2 listed) | Capture/order-paid fact commits in 3a independent of stock; commitment in 3b may end in shortfall; recovery sweep re-runs idempotent 3b after a crash; physical stock exits only at dispatch |
| shipping | orders, customers | order status, delivery address | Queries and snapshots | shipping reads status/address for quote and shipment | no write to orders/customers | shipping (L2) → orders/customers (listed) | Quote uses current data; order totals snapshot at checkout |
| breeding | inventory | saleable batch intake | `breeding.services.mark_sale_ready(batch_id, quantities_by_readiness_class)` calls `inventory.services.intake_pools(product_id, batch_ref, initial_pools, idempotency_key='breeding-intake:<batch_uuid>')`; inventory creates one `StockPool` per readiness class with the same `batch_ref` | breeding stores the returned pool ID set; inventory does not read breeding tables | breeding never writes stock quantities; inventory never edits breeding | breeding (L2) → inventory (L2, listed) | The batch intake key is unique; retry returns the existing pool set; later changes use `reclassify`, never a second intake |
| livestock | inventory, species | animal identity, readiness request, biological reference | `livestock.services.register_animal` creates `IndividualAnimal` then calls `inventory.services.intake_unit(product_id, animal_ref, ...)` idempotent on `animal_ref`; readiness via `inventory.services.request_readiness(animal_ref, state, ...)`; species profile read via query | livestock reads stock state through `inventory.queries.stock_unit_for_animal(animal_ref)`; species read-only | livestock never writes stock movements or quantities directly; species never writes livestock | livestock (L2) → inventory/species (listed) | One animal maps to one `StockUnit` by unique `animal_ref`; readiness changes through inventory service with audit |
| support | inventory | DOA loss | `inventory.services.record_loss` with claim reference | support reads inventory status; order/shipment reads through queries | support never writes ledger or orders directly | support (L3) → inventory/orders/shipping (lower) | Loss movement and claim decision commit together; accounting reacts by outbox |
| accounting | orders, payments, inventory, shipping, breeding | postings | Outbox events with canonical names and source keys (`payment.captured`, `shipment.delivered`, `order.completed`, `refund.completed`, `payment.fee_recorded`, `settlement.recorded`, `inventory.mortality_recorded`, `breeding.cost_recorded`); `settlement.recorded` is produced by `payments` from its `PaymentSettlement` facts; read-only references use UUIDs | accounting consumes event payloads and read refs; no direct table joins into owner tables; settlement ledger postings are written only by accounting | accounting never edits commerce/inventory; commerce never imports accounting; payments never writes journal tables | events from lower/same modules to accounting (L4) → read refs | Eventual, bounded by outbox lag, monitored and reconciled |
| seo | catalog, knowledge, cms, species | published slugs/titles/URLs | Read queries only; suggestions applied through owner's own service | seo reads published content | seo never writes content directly | seo (L3) → L2/L3 listed | Eventual index refresh via events; slug change through owner service creates redirect |
| assistant | catalog, species, knowledge, seo, orders, aquariums, customers | retrieval context | Read queries with actor scope; own orders/aquariums fetched at query time | assistant reads only public content plus requesting user's own records | assistant has no write services into commerce, finance, settings | assistant (L3) → lower/listed | Direct read for own data (always fresh); public chunks refreshed by events and orphan sweep |
| admin_console | all business modules | presentation actions | Owner module services/queries only; no import of `private_ledger` (plain link to `/owner/ledger/` only) | presentation reads; writes only through owner service | admin_console owns no domain data except `AdminPreference` | admin_console (L5) → all lower layers except `private_ledger` | Same transaction as owner service; no direct ORM writes |
| private_ledger | identity | owner check | Owner user UUID comparison only, separate database | reads owner flag/UUID via identity query at route gate | no cross-database FK or query | private_ledger (L4) → identity (L1, listed) | n/a (separate database) |

### 5.4 Outbox ownership and canonical event catalogue

- **Outbox table owner:** `jobs`. Model `OutboxEvent`, table `jobs_outbox_event`. Producers write only via `jobs.outbox.publish(...)` in their own transaction; consumers dedupe through `jobs.ProcessedEvent` on `(event_id, handler_name)`. Delivery is **at-least-once**; there is no global ordering guarantee and no claim of exactly-once delivery (ADR-004).
- **Retention:** processed outbox rows may be archived and removed after a configurable default of 30 days, only after the archive copy is recorded. There is no exactly-once delivery claim. `ProcessedEvent` rows for financial and stock handlers (accounting, payments, inventory, orders) are retained indefinitely and are not removed by the outbox purge task, because they are deduplication evidence. The permanent second guard is the unique source key on the financial record itself (`JournalEntry (source_type, source_id, external_key)`); an old event replayed after archive must still be a no-op.
- Every event has `event_id` (UUID), `event_type`, `schema_version`, `aggregate_type`, `aggregate_id` (UUID), `payload`, `occurred_at`. Consumers validate the payload; breaking changes use a new event type or incremented version.
- **Canonical business events.** This table is the only event-name list. Section 6 producers and consumers use only names in this table. Every produced event appears here; no `*` wildcard exists.

| Event type | Producer | Main consumers | Payload identity / idempotency note |
| --- | --- | --- | --- |
| `setting.changed`, `language.toggled` | core | audit, seo (language toggle), reporting | setting/language key + version |
| `identity.user.registered`, `identity.user.deactivated`, `identity.role.changed` | identity | customers, notifications, audit | user UUID + version |
| `customer.profile.updated` | customers | notifications, support | customer UUID + version |
| `media.asset.ready`, `media.asset.rejected` | media | content modules (catalog, cms, knowledge, species, livestock, support) | asset UUID |
| `catalog.product.published`, `catalog.product.unpublished`, `catalog.product.updated` | catalog | seo, assistant (index), media (orphan sweep), reporting | product UUID + version |
| `catalog.price.changed` | catalog | audit, reporting cache invalidation | product UUID + version |
| `cart.updated` | cart | reporting (abandonment metric only) | cart UUID + version |
| `checkout.completed`, `checkout.failed` | checkout | notifications, reporting | checkout session UUID + order UUID (if created) |
| `order.created` | orders | notifications, reporting | order UUID |
| `order.paid` | orders (`mark_paid_financial` in step 3a) | notifications, reporting, audit, shipping, reviews, accounting (receipt/advance) | order UUID; **sole meaning: successful financial payment receipt**; emitted when `financial_status` becomes `paid` from a verified capture, before inventory commitment; does not mean stock is committed or shipped |
| `order.completed` | orders | accounting (if ODD-23 selects completion), reporting, notifications | `order.completed:<order_uuid>` accounting source key |
| `order.needs_stock_resolution` | orders | notifications, admin alert, reporting, payments | order UUID + shortfall UUID; emitted in step 3b when stock commitment fails after capture |
| `order.cancelled` | orders | notifications, reporting, promotions (coupon release), payments | order UUID + version |
| `order.fulfilment_updated` | orders | notifications, reporting | order UUID + version |
| `order.refunded_partial`, `order.refunded_full` | orders | notifications, reporting, accounting (read reference) | order UUID + refund UUID |
| `promotion.redeemed` | promotions | reporting, audit | coupon UUID + order UUID |
| `review.submitted`, `review.approved`, `review.rejected` | reviews | catalog (rating cache), cms (review block cache), seo, reporting | review UUID + product UUID |
| `seo.metadata.changed`, `seo.redirect.created`, `seo.issue.detected` | seo | reporting, admin alert | object/redirect/issue UUID |
| `cms.page.published`, `cms.page.unpublished` | cms | seo, assistant (index), media (orphan sweep) | page UUID + version |
| `knowledge.article.published`, `knowledge.article.unpublished`, `knowledge.article.updated` | knowledge | seo, assistant, cms, media | article UUID + version |
| `species.profile.published`, `species.profile.updated` | species | seo, assistant, compatibility (rule cache), media | profile UUID + version |
| `compatibility.ruleset.published` | compatibility | aquariums (cache invalidation), audit | rule set version |
| `aquarium.profile.updated`, `aquarium.plan.created` | aquariums | reporting (aggregate only), audit | profile/plan UUID |
| `assistant.conversation.started`, `assistant.message.recorded`, `assistant.provider.failed` | assistant | audit, observability, admin alert | conversation/message UUID; never includes secrets |
| `payment.initiated` | payments | audit | attempt UUID |
| `payment.captured` | payments (step 3a) | accounting (receipt/advance posting), orders (service call in 3b), notifications, reporting | `payment.captured:<attempt_uuid>`; never emitted twice for one attempt |
| `payment.failed`, `payment.expired`, `payment.unknown`, `payment.amount_mismatch`, `payment.reversed` | payments | audit, admin alert, reconciliation, orders (status reference) | attempt UUID + resolution |
| `payment.fee_recorded` | payments | accounting | `payment.fee_recorded:<attempt_uuid>:<fee_ref>` |
| `refund.completed` | payments | accounting, orders (service call sets refunded status), notifications | `refund.completed:<refund_uuid>` |
| `payments.provider.toggled` | payments | audit, admin alert | provider code + enabled flag |
| `settlement.recorded` | payments (provider settlement import/reconciliation service, `PaymentSettlement`) | accounting (settlement ledger posting), reporting | `settlement.recorded:<settlement_uuid>`; payments owns provider settlement facts, accounting owns the posting |
| `inventory.reservation_group_created` | inventory | reporting, audit | group UUID |
| `inventory.reservation_expired` | inventory | checkout (close stale session), reporting | group UUID; one per group expiry |
| `inventory.stock_committed` | inventory (step 3b `commit_reservation`) | reporting, audit, orders (read/notification) | reservation group UUID + movement id; means order allocation committed, physical stock still `on_hand` |
| `inventory.dispatched` | inventory (`dispatch_order_lines`, called by shipping) | reporting, audit, orders (stock status read) | shipment UUID + movement ids; physical stock exits at dispatch only |
| `inventory.return_recorded` | inventory (`customer_return` movement) | reporting, audit, support | return UUID + movement id; new stock intake, original dispatch unchanged |
| `inventory.movement_posted` | inventory | reporting, catalog (optional availability cache invalidation) | movement UUID |
| `inventory.mortality_recorded` | inventory | breeding (link loss), livestock (link death), accounting | `inventory.mortality_recorded:<movement_uuid>` |
| `inventory.stock_low` | inventory | notifications, admin | product UUID |
| `shipment.created`, `shipment.status_changed` | shipping | orders (fulfilment status), notifications, reporting | shipment UUID + version |
| `shipment.delivered` | shipping | accounting (delivery-triggered recognition if ODD-23 selects it), orders (`order.completed` when all lines delivered), notifications, support (DOA window) | `shipment.delivered:<shipment_uuid>`; includes delivered `order_line_ref`s and quantities |
| `shipping.cost_recorded` | shipping | accounting | shipment UUID + cost reference |
| `livestock.batch.created`, `livestock.readiness.requested` | livestock | reporting, audit | batch/animal UUID |
| `breeding.batch.created`, `breeding.batch.sale_ready` | breeding | reporting, audit | batch UUID |
| `breeding.cost_recorded` | breeding | accounting (after ODD-25 allocation policy; facts stored from day one) | `breeding.cost_recorded:<cost_uuid>` |
| `doa.claim.opened`, `doa.claim.decided`, `support.ticket.updated` | support | notifications, accounting (`doa.claim.decided`), reporting | claim/ticket UUID; decision includes policy outcome |
| `notification.sent`, `notification.failed` | notifications | audit, observability | template code + recipient hash (no raw contact in event) |
| `accounting.entry_posted` | accounting | reporting | entry UUID |
| `accounting.reconciliation_issue`, `accounting.alert_raised` | accounting | admin alert, notifications | issue/alert UUID |
| `report.generated` | reporting | audit, notifications | report UUID |

- `order.delivered` is **not** a canonical event and must not be produced or consumed. The canonical delivery facts are `shipment.delivered` (per shipment) and `order.completed` (all lines delivered).
- Events never carry secrets, card data, or unnecessary personal data; `accounting` receives value snapshots needed for a journal entry and identifiers for follow-up reads.

---

## 6. Module responsibilities

Each entry gives the module contract. **Owns** means the only writer of those tables. **Reads** lists public interfaces it may call. **Never modifies** lists data outside its ownership. Events are facts in past tense (see [ADR-004](ADRs/ADR-004-module-communication.md)). Cross-module writes happen only through the owner's services.

### 6.1 Foundation modules (L0)

**core — Platform Configuration** (Priority A)
- Responsibility: platform settings (store name, contact info, currency display, active languages, refund and discount limits), feature flags, draft/published workflow helper, translation base pattern, shared pricing helpers.
- Owns: `PlatformSetting`, `FeatureFlag`. Reads: takes actor UUID as a plain value; imports no module. Never modifies: any domain data.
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
- Outbox contract: at-least-once delivery; consumers dedupe on `(event_id, handler_name)`; `schema_version` for breaking payload changes; dead-letter after max attempts with alert; operator replay is safe; processed outbox rows archive after default 30 days, but `ProcessedEvent` rows for financial and stock handlers are retained indefinitely as deduplication evidence; payloads contain no secrets or unnecessary personal data (ADR-004).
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
- Events: produces `media.asset.ready`, `media.asset.rejected`. Consumes: `catalog.product.unpublished`, `cms.page.unpublished`, `knowledge.article.unpublished` (orphan-usage sweep only). Dependencies: core, audit.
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
- Events: produces `catalog.product.published`, `catalog.product.updated`, `catalog.product.unpublished`, `catalog.price.changed`. Consumes: `media.asset.ready` (image status), `inventory.movement_posted` (optional availability cache invalidation). Dependencies: core, audit, jobs, media, identity.
- Security: price changes audited with old and new value; only catalog permission can edit. Priority: A.

**inventory — Inventory and Live-Animal Ledger** (Priority A)
- Responsibility: **single source of truth for current stock quantity and state.** Homogeneous readiness-class stock pools (batch) and stock units (individual); stored pool buckets `on_hand`, `reserved`, `committed`; computed `available = on_hand - reserved - committed` only for `ready_for_sale`; one exclusive unit state (`quarantined`, `acclimating`, `unavailable`, `damaged`, `available`, `reserved`, `committed`, `packed`, `dispatched`, `delivered`, `lost`, `returned`, `supplier_returned`); append-only stock movements with formal bucket equations; reservation groups per checkout submission and reservation rows per order-line allocation; local payment holds; goods intake; readiness reclassification; commitment to paid orders; packing, dispatch, delivery recording; damage, mortality, loss, returns; reconciliation. `InventoryItem.tracking_mode` (`pool` or `unit`) is immutable. Physical stock remains `on_hand` through capture, commitment, and packing; dispatch is the physical stock-exit event. Does not own or read shipping classes, shipping rules, or payment state.
- Owns: `InventoryItem`, `StockPool`, `StockUnit`, `StockMovement`, `StockReservationGroup`, `StockReservation`, `StockReconciliation`, `InventoryShortfall`. `StockPool` stores `on_hand`, `reserved`, `committed` with CHECKs (`reserved + committed <= on_hand`; only `ready_for_sale` holds reserved; only `ready_for_sale`/`ready_for_shipping` holds committed; `ready_for_shipping` has `reserved = 0 AND committed = on_hand`). `StockUnit.animal_ref` (UUID UNIQUE, opaque) links a unique animal to its one unit; `StockPool.batch_ref` links a pool to a breeding/livestock batch.
- Reads: catalog (product existence by UUID), audit, identity. **Never reads payments, orders, shipping, livestock, or breeding tables.** Never modifies: catalog products, orders, livestock biology records, ledger accounting. Stores `order_ref`/`order_line_ref`/`shipment_ref`/`batch_ref`/`animal_ref` as opaque UUIDs, not foreign keys.
- Interface: `inventory.services.intake_pools(product_id, batch_ref, initial_pools, idempotency_key)`, `intake_unit(product_id, animal_ref, ...)`, `reserve(lines, submission_key, order_ref, ttl)`, `commit_reservation(order_ref)`, `release_commitment(order_ref, reason)`, `release_reservation(order_ref, reason)`, `protect_reservation(order_ref)` (bounded hold while a payment attempt is unresolved), `mark_captured(order_ref)` (no-expiry hold while a captured payment awaits commitment), `request_readiness(animal_ref, state, reason, actor)`, `expire_due_reservations()`, `reclassify(from_pool, to_pool, quantity, reason, actor)`, `damage(...)`, `adjust(item_id, delta, reason, actor)`, `record_mortality(...)`, `record_loss(...)`, `customer_return(...)`, `pack_order_lines(order_ref, lines, shipment_ref)`, `dispatch_order_lines(order_ref, lines, shipment_ref)`, `record_delivery(order_ref, lines, shipment_ref)`, `queries.availability(product_ids)`, `queries.reservations_for_order(order_ref)`, `queries.stock_unit_for_animal(animal_ref)`.
- Events: produces `inventory.reservation_group_created`, `inventory.reservation_expired`, `inventory.stock_committed`, `inventory.dispatched`, `inventory.return_recorded`, `inventory.movement_posted`, `inventory.mortality_recorded`, `inventory.stock_low`. Consumes: none (scheduled expiry/reconciliation jobs call the service). Dependencies: core, audit, jobs, catalog, identity.
- Security: every adjustment requires inventory capability plus reason; audited; constraints prevent negative stock. Priority: A.

**orders — Orders** (Priority A)
- Responsibility: order aggregate with three separate fields: `financial_status` (`unpaid`, `paid`, `partially_refunded`, `refunded`), `fulfilment_status` (`unfulfilled`, `processing`, `partially_shipped`, `shipped`, `delivered`, `completed`), and `stock_status` (`reserved`, `committed`, `packed`, `partially_dispatched`, `dispatched`, `needs_stock_resolution`, `shortfall_resolved`, `released`); order lines with frozen price and product snapshot; totals snapshot; status history; cancellation; notes; tracking references; customer-facing order queries. `order.paid` means financial payment receipt only; `stock_status` tracks inventory commitment/packing/dispatch separately.
- Owns: `Order`, `OrderLine`, `OrderStatusHistory`, `OrderNote`. Reads: catalog (snapshot at creation), customers (address snapshot passed in), identity. Never modifies: inventory, payments, shipping, accounting.
- Interface: `orders.services.create_order(checkout_payload)` (atomic, called by checkout; creates order `financial_status = unpaid`, `stock_status = reserved`), `mark_paid_financial(order_ref, payment_ref, captured_amount_rial)` (called only by payments in step 3a; idempotent; sets `financial_status = paid` and emits `order.paid`), `mark_stock_outcome(order_ref, outcome, shortfall_ref=None)` (called by payments in step 3b; sets `stock_status = committed`, `packed`, `partially_dispatched`, `dispatched`, `needs_stock_resolution`, `shortfall_resolved`, or `released`; emits `order.needs_stock_resolution` on shortfall; never changes `financial_status`), `mark_refunded(order_ref, refund_ref, amount_rial)`, `mark_fulfilment_status(...)`, `cancel(order_ref, actor, reason)`, `queries.order_for_customer(order_id, user_id)`. `mark_paid` is retired; no method combines financial and stock outcomes.
- Events: produces `order.created`, `order.paid` (step 3a), `order.completed`, `order.cancelled`, `order.needs_stock_resolution` (step 3b), `order.refunded_partial`, `order.refunded_full`, `order.fulfilment_updated`. Consumes: `inventory.stock_committed`/`inventory.dispatched` via service calls/read references; `shipment.status_changed` updates fulfilment status; `refund.completed` via service call sets refund status. Dependencies: core, audit, jobs, catalog, identity.
- Security: customer queries filter by user ID; manual status changes audited. Money on order lines is frozen and never recalculated from catalog. Priority: A.

**payments — Payments** (Priority A)
- Responsibility: gateway adapters, provider configuration (enable/disable), payment intents, **single owner of PaymentAttempt creation/claiming**, callbacks, server-to-server verification, safe retry blocking while an attempt is unresolved (including `unknown` and `amount_mismatch`), verification for `NOK`, reconciliation issues, refunds, provider fee records, recovery of captured-but-uncommitted inventory, **provider settlement facts (`PaymentSettlement`), settlement import and reconciliation**, and emitting `settlement.recorded`.
- Owns: `PaymentProvider`, `PaymentIntent`, `PaymentAttempt`, `Refund`, `PaymentSettlement`, `PaymentReconciliationIssue`, `ProviderCallbackLog`. Reads: orders (service calls), inventory (service calls only), jobs (outbox). Never modifies: inventory tables directly, accounting directly, order prices (uses order total), journal tables.
- Interface: `payments.services.initiate(intent_id, request_id)` (only creator/claimer of PaymentAttempt), `handle_callback(provider, intent_public_id, payload)`, `reconcile_pending()`, `fulfil_captured(order_ref)` (idempotent retry of inventory commitment step 3b), `record_settlement(...)` (creates/reconciles `PaymentSettlement` and emits `settlement.recorded`), `refund(transaction_id, amount_rial, reason, actor)`, `queries.status_for_order(order_id)`.
- Events: produces `payment.initiated`, `payment.captured`, `payment.failed`, `payment.expired`, `payment.unknown`, `payment.amount_mismatch`, `payment.reversed`, `payment.fee_recorded`, `refund.completed`, `payments.provider.toggled`, `settlement.recorded`. Consumes: none. Dependencies: core, audit, jobs, identity, orders, inventory.
- Status boundary: attempt states are `initiated`, `redirected`, `verification_pending`, `unknown`, `captured`, `failed`, `expired`, `amount_mismatch`, `reversed`; intent states are `created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `unresolved`, `captured`, `failed`, `expired`, `cancelled`. `verified` is a verification result, not a stored state; `authorized` is not used because provider verify captures funds. Step 3a records capture, sets order `financial_status = paid`, and emits `order.paid`; step 3b only commits inventory. Settlement facts belong to payments; accounting owns the posting. See [ADR-011](ADRs/ADR-011-payment-boundaries.md).
- Security: secrets encrypted; callback verified server-to-server; amount match required; idempotency keys; no new attempt while unresolved; capture recorded before fulfilment; provider toggle audited. Priority: A.

**promotions — Discounts and Promotions** (Priority A)
- Responsibility: discount rules (percentage, fixed, free shipping), coupons with usage limits and expiry, campaigns with translations and scheduling, redemption tracking tied to orders.
- Owns: `DiscountRule`, `Coupon`, `CouponRedemption`, `Campaign`, `CampaignTranslation`. Reads: catalog (eligibility), identity. Never modifies: orders or prices; it returns computed discounts to checkout.
- Interface: `promotions.services.quote(cart_lines, customer, code)`, `redeem(code, order_id)` (idempotent), `release(code, order_id)` on cancel.
- Events: produces `promotion.redeemed`. Consumes: `order.cancelled` (releases redemption). Dependencies: core, audit, catalog, identity.
- Security: coupon guessing prevented by rate limits and length; redemption limit enforced under row lock. Priority: A.

**shipping — Shipping and Fulfilment** (Priority A)
- Responsibility: product shipping classification (the class list and each product's assignment), shipping methods, zones, eligibility rules (shipping class, category, weight, dimensions, readiness), delivery days and times, seasonal restrictions, priority, free-shipping thresholds, packaging requirements, Shipping Compatibility Matrix, package splitting, shipment records and tracking, pickup and courier methods.
- Owns: `ProductShippingClass`, `ProductShippingAssignment`, `ShippingMethod`, `ShippingZone`, `ShippingRule`, `ShippingMatrixEntry`, `PackagePlan` (computed), `Shipment`, `ShipmentItem`, `ShipmentStatusHistory`. Reads: catalog (product references and published state), orders (status and address snapshot), customers (address), inventory (packing/dispatch/delivery services and readiness queries). Never modifies: catalog products, orders totals (quotes are returned to checkout), inventory tables directly (calls inventory services).
- Interface: `shipping.services.quote(lines, address, language)`, `plan_packages(lines, address)` (compatibility matrix), `create_shipments(order_ref, chosen_methods)` (idempotent; requires order paid and stock committed/committed stock present), `pack_shipment(shipment_id)` (calls `inventory.pack_order_lines`), `dispatch_shipment(shipment_id)` (calls `inventory.dispatch_order_lines` in the same short transaction as shipment status change; dispatch is the physical stock exit), `mark_delivered(shipment_id)` (calls `inventory.record_delivery`; no second stock decrement), `update_tracking(shipment_id, ...)`, `queries.methods_for(address)`.
- Events: produces `shipment.created`, `shipment.status_changed`, `shipment.delivered`, `shipping.cost_recorded`. Consumes: `order.paid` (eligible to create shipment after stock is committed; idempotent), `inventory.stock_committed` (readiness for packing). Dependencies: core, audit, jobs, media, catalog, orders, customers, inventory.
- Security: tracking updates require shipping or order capability; addresses read per role. Priority: A.

### 6.4 Livestock, breeding, and content domain modules (L2)

**livestock — Livestock and Product Passport** (Priority B)
- Responsibility: **single source of truth for animal identity and biology.** Livestock batches (origin record, entry date, species, variety, color, grade, supplier reference stored privately), health observations, holding water parameters, `IndividualAnimal` identity and photo links, readiness requests to inventory, Product Passport assembly for public display. It stores no stock quantity or current availability.
- Owns: `LivestockBatch`, `IndividualAnimal`, `HealthObservation`, `HoldingParameterLog`, `PassportPublication`. Reads: species (profile), inventory (stock state queries and service calls), media, catalog (product refs). Never modifies: inventory quantities or movements; it requests readiness changes through `inventory.services.request_readiness(animal_ref, state, ...)`.
- **Animal-to-inventory identity rule:** one `IndividualAnimal` has exactly one `StockUnit`, linked by the unique opaque `StockUnit.animal_ref = IndividualAnimal.public_id`. The animal is created by `livestock.services.register_animal(...)`, which calls `inventory.services.intake_unit(product_id, animal_ref, ...)` once with an idempotent key. No other module stores a second state for the animal; passport and care views read the current inventory state through `inventory.queries.stock_unit_for_animal`.
- Interface: `livestock.services.create_batch(...)`, `register_animal(...)`, `request_readiness(animal_ref, state, reason, actor)`, `public_passport(animal_or_batch_id, language)`.
- Events: produces `livestock.batch.created`, `livestock.readiness.requested`. Consumes: `inventory.mortality_recorded` (links death to animal/batch; no stock counter kept). Dependencies: core, audit, media, inventory, catalog, species.
- Security: supplier and breeder identity are internal fields and never included in passport queries; passport uses an explicit public projection. Priority: B.

**breeding — Breeding Management** (Priority B)
- Responsibility: colonies, parent identification, breeding cycles, breeding batches, source records, entry dates, color and grade, population estimates, mortality tracking per cycle, raising costs, water parameters, sales readiness. Population estimates are biological estimates, not saleable stock quantities.
- Owns: `Colony`, `ParentLink`, `BreedingCycle`, `BreedingBatch`, `SourceRecord`, `PopulationEstimate`, `BreedingCost`, `WaterParameterLog`, `MortalityRecord`. Reads: species, inventory (intake/reclassify services), identity. Never modifies: inventory stock records directly; it holds no saleable stock count of its own.
- **Batch-to-inventory rule:** `breeding.services.mark_sale_ready(batch_id, quantities_by_readiness_class)` calls `inventory.services.intake_pools(product_id, batch_ref, initial_pools, idempotency_key='breeding-intake:<batch_uuid>')` once. Inventory creates **one `StockPool` per readiness class** with the same `batch_ref` and returns the pool ID set; breeding stores that ID set. Later changes use `inventory.services.reclassify` between pools, never a second intake. Retry of the intake returns the existing pool set.
- Interface: `breeding.services.create_cycle`, `record_estimate`, `record_cost`, `mark_sale_ready(batch_id, quantities_by_readiness_class)`.
- Events: produces `breeding.batch.created`, `breeding.cost_recorded`, `breeding.batch.sale_ready`. Consumes: `inventory.mortality_recorded` (links death to batch loss). Dependencies: core, audit, inventory, species, identity.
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
- Events: produces `cms.page.published`, `cms.page.unpublished`. Consumes: `media.asset.ready`, `review.approved` (review block cache). Dependencies: core, audit, media, catalog, knowledge, species, reviews.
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
- Interface: `assistant.services.chat(actor, workflow, message, conversation_id)`, `guest_chat(...)`, `claim_guest_conversation(token, user)`, `admin config services`, `retrieval.search(query, actor_scope)`. Events: produces `assistant.conversation.started`, `assistant.message.recorded` (audit-safe metadata), `assistant.provider.failed`. Consumes: content publish/unpublish events (index update and removal). Dependencies: core, audit, jobs, media, catalog, species, knowledge, seo, orders, aquariums, customers.
- Security: retrieval filters in SQL by visibility and owner; no secrets or private ledger in scope; encrypted API key; hard timeouts. See [ADR-014](ADRs/ADR-014-ai-provider-secrets.md), [ADR-015](ADRs/ADR-015-rag-permission-retrieval.md). Priority: B.

### 6.6 Finance and reporting modules (L4)

**accounting — Business Accounting** (Priority B)
- Responsibility: chart of accounts, journal entries, postings from business events, **settlement ledger postings derived from `payments` settlement facts**, expenses, supplier invoices, gateway fee postings, AP/AR, COGS, inventory valuation, mortality and breeding cost postings, reconciliation checks, unusual activity alerts, period close snapshots.
- Owns: `Account`, `LedgerConfig`, `JournalEntry`, `JournalLine`, `Expense`, `SupplierInvoice`, `AccountingReconciliationIssue`, `PeriodSnapshot`, `AlertRule`, `Alert`. Does not own `PaymentSettlement`; `payments` owns provider settlement facts and import/reconciliation. Reads: events and read-only references; catalog cost refs via inventory events. Never modifies: orders, payments, inventory, provider settlement records.
- Interface: `accounting.services.post_entry(...)`, `post_event(event)`, `reverse_entry(entry_id, reason, actor, date)`, `record_expense`, `post_settlement_event`, `queries.trial_balance`, `profit_and_loss`, `cash_flow`, `batch_profitability`.
- Events: produces `accounting.entry_posted`, `accounting.reconciliation_issue`, `accounting.alert_raised`. **`payments` owns `PaymentSettlement` and is the only producer of `settlement.recorded`**; `accounting` consumes `settlement.recorded` and posts the financial effect idempotently. Consumes canonical events only: `payment.captured`, `order.paid` (receipt/advance), `payment.fee_recorded`, `refund.completed`, `settlement.recorded`, `shipment.delivered`, `order.completed`, `inventory.mortality_recorded`, `breeding.cost_recorded`, `doa.claim.decided`. (`order.delivered` is not a canonical event.) Dependencies: core, audit, jobs, catalog.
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
- Interface: owner-only internal services and views under `/owner/ledger/`; its URLs are mounted from its own app. Events: none across databases (internal audit only). Dependencies: core, audit, identity (owner check). No module imports `private_ledger`; `admin_console` links to the route only.
- Security: separate database, separate DB role, owner flag + `private_ledger.access` + TOTP MFA + re-authentication, excluded from AI, search, demo data, exports, and general staff permissions (ADR-013). In Stage 1 only the `web` process holds the private DB credential; `worker` and `scheduler` do not. Priority: B.

### 6.7 Presentation module (L5)

**admin_console — Custom Administration** (Priority A)
- Responsibility: the custom business dashboard: role-scoped navigation, list/detail/edit screens for products, categories, prices, inventory, orders, customers, reviews, media, pages, SEO, payments, shipping, campaigns, reports, AI configuration, knowledge content, accounting; capability checks on every view; confirmation and reason prompts for sensitive actions.
- Owns: `AdminPreference` only. Reads and writes through each business module's services and queries; contains no domain logic of its own. It never imports `private_ledger`; it shows a plain link to `/owner/ledger/` for the owner.
- Interface: Django views and URL namespace `/dashboard/`. Events: none of its own (services emit events). Dependencies: all business modules through their public interfaces (never `private_ledger`).
- Security: every view applies `identity.services.has_capability`; MFA required; owner-only routes for settings, AI config, roles, and private ledger link. Django Admin remains available for system-level operations under owner/administrator with MFA. Priority: A.

---

## 7. Data ownership, consistency, and transaction boundaries

### 7.1 Entity ownership table

| Entity group | Owner module | Writers | Readers |
| --- | --- | --- | --- |
| User, Role, MFA device | identity | identity | all modules (user id, capability check) |
| CustomerProfile, Address | customers | customers | checkout, orders (snapshot), support, assistant (language) |
| Category, Product, ProductTranslation, Attributes | catalog | catalog | cart, checkout, orders (snapshot), cms, seo, assistant, reviews, shipping (product refs), inventory (product refs) |
| InventoryItem, StockPool, StockUnit, StockMovement, StockReservationGroup, StockReservation, StockReconciliation, InventoryShortfall | inventory | inventory only (through inventory services) | catalog (availability via query), cart, checkout, shipping, support, accounting (events), reporting; livestock/breeding read state through inventory queries |
| LivestockBatch, IndividualAnimal, PassportPublication | livestock | livestock | admin, reporting, support (read); inventory stores only opaque `animal_ref`/`batch_ref` |
| Colony, BreedingCycle, BreedingBatch, costs | breeding | breeding | reporting, accounting (events); inventory stores only opaque `batch_ref` |
| Order, OrderLine, OrderStatusHistory | orders | orders only (via services) | checkout, payments, shipping, support, reviews, reporting, assistant (own) |
| PaymentProvider, PaymentIntent, PaymentAttempt, Refund, PaymentSettlement | payments | payments | orders (service), inventory (service calls), accounting (events), reporting, admin |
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
| JournalEntry, JournalLine, Account, LedgerConfig, Expense, SupplierInvoice, AccountingReconciliationIssue | accounting | accounting only | reporting, admin |
| ReportSnapshot, SavedReport | reporting | reporting | admin |
| PersonalAccount, PersonalTransaction, Holding, Liability | private_ledger (separate DB) | private_ledger only | owner only |
| AuditEvent | audit | audit only (append) | owner, administrator |
| OutboxEvent (`jobs_outbox_event`), ProcessedEvent, DeadLetter | jobs | jobs (append by any producer through `publish`) | worker, admin |
| PlatformSetting, FeatureFlag | core | core | all modules |

Rule: if a module needs to change data it does not own, it calls the owner's application service. Direct ORM writes to another module's tables are a defect caught in review and by an import check.

### 7.2 When consistency is strong and when it is eventual

**Mandatory strong consistency (one short database transaction):**
- Stock reservation and order creation (checkout): the reservation group, all reservation rows for the cart, order rows, and checkout session state commit together or not at all. No provider HTTP call runs in this transaction. The submission key is the idempotency key for the whole group.
- Payment capture and order-paid fact (step 3a): after the provider verify call returns outside any transaction, provider-confirmed capture, attempt `captured`, intent `captured`, the inventory capture hold (`inventory.services.mark_captured(order_ref)`), the order financial update (`orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)`), the `payment.captured` outbox row, and the `order.paid` outbox row commit together in a short transaction. This transaction has no stock-quantity dependency and cannot be rolled back by inventory fulfilment failure.
- Inventory commitment (step 3b): a separate short transaction calls `inventory.commit_reservation(order_ref)` and `orders.mark_stock_outcome(order_ref, outcome)`. On success, reserved q becomes committed q (`on_hand` unchanged), `stock_status = committed`, and `inventory.stock_committed` is written. If the reservation is expired/released or stock is unavailable, `stock_status` becomes `needs_stock_resolution`, `order.needs_stock_resolution` is written, no stock goes negative, and the payment/order-paid fact from step 3a remains. A crash before 3b completes is retried idempotently by the fulfilment sweep. Dispatch is the physical stock-exit event; delivery never decrements stock again. Revenue recognition is a separate accounting event per ODD-23.
- Refund recording and its order/ledger reversal references.
- Coupon redemption limits (row lock on coupon plus unique redemption per order).
- Inventory movements and bucket quantities always change together; `reserved + committed <= on_hand`; dispatch decreases `on_hand` and `committed` once; packing and delivery have zero bucket deltas; customer returns add a new movement without editing dispatch.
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
| `transaction.atomic()` | Checkout submit (Order and PaymentIntent, no attempt), payment initiation claim/attempt creation, short claim/3a/3b persist transactions around provider calls, inventory reserve/commit/release/reclassify/pack/dispatch/deliver, refund, coupon redemption, ledger posting |
| `SELECT ... FOR UPDATE` | Global lock order in section 7.5: PaymentIntent → PaymentAttempt → Order → OrderLine → Coupon → StockReservationGroup → StockReservation → StockPool/StockUnit → Shipment → ShipmentItem |
| `FOR UPDATE SKIP LOCKED` | Expiry and reconciliation workers scanning due rows |
| Deferred constraint trigger | `accounting_journalline` balance and at-least-two-lines check at COMMIT; journal table UPDATE/DELETE blocked by role and trigger |
| No lock during external I/O | Payment provider request and verify calls run outside any transaction and hold no row locks; explicit connect/read timeouts; timeouts recorded as `unknown` |
| No Redis locks | PostgreSQL row locks and constraints are the concurrency mechanism; Redis is not a safety control |
| Unique constraints | SKU, slug per language, per-entity translation, `StockMovement.idempotency_key`, `StockReservationGroup.submission_key`, `StockReservation (group_id, order_line_ref, pool_id/unit_id)`, `StockUnit.animal_ref`, `InventoryItem.product_id` (one active item per product), `(provider, provider_reference)`, `(source_type, source_id, external_key)` on journal entries, `(event_id, handler_name)` in `ProcessedEvent`, `(user, product)` review, `ProductAttributeValue (id, definition_id)`, `(product_id, definition_id)` |
| CHECK constraints | Non-negative stock quantities; `reserved + committed <= on_hand`; `reserved = 0` unless `ready_for_sale`; `committed = 0` unless `ready_for_sale`/`ready_for_shipping`; `ready_for_shipping` has `reserved = 0 AND committed = on_hand`; unit exclusive state; debit/credit non-negative and named `debit_amount_rial`/`credit_amount_rial`; one side zero per journal line; typed attribute value; trigger guard on `tracking_mode` |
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
9. `Shipment`
10. `ShipmentItem`

Accounting posting acquires no row locks on existing rows: journal tables are INSERT/SELECT only, and the unique source-key index is the concurrency guard.

- Checkout submit follows the order for Coupon → StockReservationGroup → StockReservation → StockPool/StockUnit; Order and PaymentIntent are inserted in the same transaction (inserts acquire no conflicting locks on existing rows); **no PaymentAttempt is inserted by checkout**.
- Payment initiation step 1 locks PaymentIntent → PaymentAttempt (insert or lock) → StockReservationGroup through `inventory.protect_reservation` hold update (after reading Order); the provider call runs after commit. `payments.services.initiate` is the only code that inserts or claims an attempt.
- Callback claim locks PaymentIntent → PaymentAttempt. Step 3a locks PaymentIntent → PaymentAttempt → Order (through `orders.mark_paid_financial`) → StockReservationGroup (through `inventory.mark_captured`). Fulfilment step 3b locks Order → StockReservationGroup → StockReservation → StockPool/StockUnit. Packing and dispatch lock Order → StockReservationGroup → StockReservation → StockPool/StockUnit → Shipment → ShipmentItem. Delivery locks Order → StockPool/StockUnit → Shipment → ShipmentItem. Expiry locks StockReservationGroup → StockReservation → StockPool/StockUnit only; it never locks payment rows and never reads the payments database. Cancellation follows the full order. Reconciliation apply locks PaymentIntent → PaymentAttempt, then Order (if capture confirms) and StockReservationGroup (capture hold); its inventory commitment runs step 3b in a separate transaction.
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
| Stored amount | Non-negative integer count of Rial in every amount-bearing column; every column name ends in `_rial` (for example `price_amount_rial`, `sale_price_amount_rial`, `amount_rial`, `debit_amount_rial`, `credit_amount_rial`, `unit_cost_rial`) |
| Explicit currency | Every amount-bearing table has `currency_code` (`CHAR(3)`, value `IRR` initially). A CHECK refuses null; the domain value is validated against the allowed set |
| Precision | Integer only. No float, no `Decimal` stored as money, no rounding in storage |
| Rounding | Rounding happens at most once at defined calculation points (line total, discount allocation, tax field) and is documented per formula. Prices and customer-facing amounts must be whole Toman (multiple of 10 Rial); validation rejects a non-multiple price at entry |
| Toman display | One formatter converts Rial → Toman by exact division by 10. If an accounting amount is not a multiple of 10, the formatter shows the exact value (one decimal Toman) or Rial with an explicit unit label; it never rounds silently. Display setting is owner-configurable (ODD-17) |
| Provider boundary | Adapter sends `currency: "IRR"` and integer Rial for request and verify under the initial boundary; the exact sent values are stored as `provider_amount`/`provider_currency`. Enabling `IRT` requires ODD-28 sandbox proof |
| Functional accounting | One functional currency for the ledger, stored on single-row `LedgerConfig` (`id=1`, `functional_currency` immutable while any `JournalEntry` exists) and copied to every `JournalEntry`/`JournalLine` as `currency_code`; the BEFORE INSERT trigger reads `LedgerConfig` with `FOR SHARE`, so a concurrent `LedgerConfig` update cannot race; foreign-currency postings are rejected until ODD-26 decides multi-currency |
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
- **Product** carries first-class fields: `sku` (unique), `product_type_id`, `category_id`, `price_amount_rial`, `currency_code = 'IRR'`, `sale_price_amount_rial`, `sale_status` (draft, active, archived), `created_at`, `updated_at`. Display name, description, short description, care summary, and localized slug live in `ProductTranslation`. Specifications are typed attribute values (ADR-009).
- **Structured attribute handling (ADR-009):** `ProductType` defines the allowed attributes. Each `AttributeDefinition` has a data type, unit, validation bounds, filterable flag, and required flag, with `UNIQUE (id, data_type)` and `UNIQUE (id, product_type_id)`. `ProductAttributeValue` copies `data_type` and `product_type_id` into the value row and has `UNIQUE (id, definition_id)`. Four composite FKs enforce integrity: `(definition_id, data_type) -> AttributeDefinition(id, data_type)` ties the type; `(definition_id, product_type_id) -> AttributeDefinition(id, product_type_id)` and `(product_id, product_type_id) -> Product(id, product_type_id)` guarantee product-type applicability; `(definition_id, option_id) -> AttributeOption(definition_id, id)` guarantees option ownership for single-choice values. A **row-local CHECK** requires exactly the value column matching the copied type and forbids scalar values on multi-choice rows (a `CHECK` never reads another table). Multi-choice rows live in `ProductAttributeChoice` with composite FKs `(value_id, definition_id) -> ProductAttributeValue(id, definition_id)` and `(definition_id, option_id) -> AttributeOption(definition_id, id)`; one trigger (`catalog_assert_multi_choice_parent`) is the authoritative guard that a choice's parent value has `data_type = 'multi_choice'`. Choice options are rows with translations. Bounds (`min_value`/`max_value`), required-at-publish, and immutability of key/unit are validated by the catalog service on write because a row CHECK cannot read them; they are service rules, not database constraints. Filtering uses a query layer over indexed typed columns and option links; facet counts are cached per category and language. A definition's `data_type`, `product_type_id`, or a product's type cannot change while values exist; a type change is a new definition plus data migration.
- **Images:** ordered `ProductImage` rows referencing `media` assets with localized alt text in the media asset. A primary image is derived from sort order.
- **Related products:** explicit or rule-based (same category, same species) resolved at query time.
- **Care information:** summary text on the product translation plus an opaque `primary_species_ref` UUID (no FK, no import of `species`). Biological facts are never duplicated into product fields; the L5 product-page composition reads `species.queries` for the referenced profile and passes it to the template. If the profile is missing or unpublished, the care section shows a safe fallback.
- **Shipping classification:** owned by `shipping`, not `catalog`. `shipping` owns `ProductShippingClass` (for example live animal, aquarium, equipment, accessory, including whether live-animal shipping is required) and `ProductShippingAssignment(product_id, shipping_class_id)` keyed by catalog product ID. `catalog` has no shipping field and does not import `shipping`. Checkout copies the class code into the order-line snapshot as an opaque value; the shipping engine uses its own class data (section 9.6).
- **Price freezing:** cart and checkout always read current prices; at order creation, price and tax-relevant fields are copied to `OrderLine`. Later catalog price changes never alter existing orders.

### 9.2 Live-animal inventory

Models, bucket semantics, reservation rules, movement table, and concurrency follow ADR-010. Operational summary:

- **Homogeneous readiness pools (Option A):** each `StockPool` has one `readiness_class` in `{ready_for_sale, ready_for_shipping, in_quarantine, acclimating, temporarily_unavailable, damaged}`. A mixed physical batch is several pools with the same opaque `batch_ref` (for example 100 animals = 60 ready, 25 acclimating, 10 quarantined, 5 damaged in four pools). Quarantined, temporarily unavailable, and damaged quantities are derived sums over pools, never stored columns. Moving animals between classes is a paired `reclassify` transfer (source pool −q, destination pool +q, total `on_hand` unchanged, shared transfer UUID) that cannot lose or duplicate quantity.
- **Three stored pool buckets:** every `StockPool` stores `on_hand` (physical animals present), `reserved` (active checkout reservations), and `committed` (present animals committed to paid orders). `available` is computed, never stored: `available = on_hand - reserved - committed` only when `readiness_class = 'ready_for_sale'`; it is 0 for every other class. Checks: `on_hand >= 0`, `reserved >= 0`, `committed >= 0`, `reserved + committed <= on_hand`; `reserved = 0` unless `ready_for_sale`; `committed = 0` unless `ready_for_sale` or `ready_for_shipping`; a `ready_for_shipping` pool has `reserved = 0 AND committed = on_hand`. `ready_for_shipping` is fulfilment staging only: it holds committed stock being prepared for dispatch, is never offered in cart, and adds no saleable quantity.
- **Physical stock does not decrease at payment capture or order commitment.** Capture and commitment move value between `reserved` and `committed` only. `on_hand` decreases only on physical exit: `dispatch`, `mortality`, `loss`, `damage_to_loss`, `supplier_return`, `reconciliation_loss`, or `manual_adjustment`. Packing changes fulfilment state, not quantity. Delivery updates shipment/order fulfilment, not quantity. Customer return adds a new `customer_return` movement into a new quarantine pool / returned unit; it never rewrites the original dispatch.
- **Historical counters:** `lost_total(item) = SUM(quantity)` over movements `mortality`, `loss`, `damage_to_loss`, and `reconciliation_loss` — never a current bucket, never part of `on_hand`. `dispatched_total(item) = SUM(quantity)` over `dispatch` — also a historical counter. Damage moves stock into a `damaged` pool and does not increment `lost_total`; damage-to-loss uses `mortality`/`loss`/`damage_to_loss` on damaged stock and increments `lost_total` once. **Physical stock = sum of `on_hand` over pool-mode pools + count of units in present states `{quarantined, acclimating, unavailable, damaged, available, reserved, committed, packed, returned}`; saleable stock (cart) = sum of `available` over `ready_for_sale` pools + units in state `available`.**
- **Tracking mode:** `InventoryItem.tracking_mode` is `pool` or `unit` and never changes. A pool-mode item never has `StockUnit` rows; a unit-mode item never has `StockPool` rows. This prevents double counting between physical animals in pools and individually tracked units.
- **Batch pool (StockPool):** `id` bigint, `inventory_item_id`, `product_id` (product UUID, opaque), `batch_ref` (opaque UUID of a breeding or livestock batch), `readiness_class`, `on_hand`, `reserved`, `committed`, `unit_cost_rial`, location, notes.
- **Individual unit (StockUnit):** `id` bigint, `inventory_item_id`, `product_id` (UUID, opaque), `animal_ref` (opaque UUID, UNIQUE, nullable for non-animal unit items), `serial_ref` (nullable unique per item), `batch_ref` (opaque UUID), one exclusive `state` in `{quarantined, acclimating, unavailable, damaged, available, reserved, committed, packed, dispatched, delivered, lost, returned, supplier_returned}`, photos. Present states are the nine states listed above; non-present states are `{dispatched, delivered, lost, supplier_returned}`. Reserved/committed/packed stock cannot be damaged, lost, or supplier-returned directly; the order commitment must first be released through `release_commitment` after a recorded order/payment decision.
- **Identity ownership:** `livestock` owns `IndividualAnimal` biological identity, origin, photos, health history, parentage, and passport; `inventory` owns the one matching `StockUnit` and its current commercial state. One unique animal (`IndividualAnimal.public_id`) maps to exactly one `StockUnit` through unique `animal_ref`; a retried intake returns the existing unit. A breeding batch (`BreedingBatch.public_id`) maps to one or more `StockPool` rows through `batch_ref`, one pool per readiness class, created by one idempotent intake call.
- **Readiness/saleability and unit transitions:** only `ready_for_sale` pools and `state = 'available'` units enter cart and can be reserved. A unit moves `available -> reserved` on reservation; `reserved -> committed` on order commitment; `committed -> packed` at packing; `packed -> dispatched` at dispatch (physical exit); `dispatched -> delivered` at delivery (no quantity change); `delivered -> returned` on customer return; `returned` is inspected and reclassified to `quarantined`, `available`, or `damaged`. Reserved stock is never reclassified. Committed stock moves only between `ready_for_sale` and `ready_for_shipping` while preserving the `committed` bucket; dispatched, delivered, lost, and supplier-returned stock cannot be reclassified.
- **Movement table (exact deltas, ADR-010 section 5):** `intake`, `reservation`, `reservation_release`, `reservation_expire`, `commitment`, `commit_release`, `packing`, `dispatch`, `delivery`, `reclassify`, `damage`, `damage_to_loss`, `mortality`, `loss`, `customer_return`, `supplier_return`, `reconciliation_gain`, `reconciliation_loss`, `manual_adjustment`. Each writes a `StockMovement` with `quantity`, `on_hand_delta`, `reserved_delta`, `committed_delta`, from/to pool or state, reason, actor, reference, `idempotency_key`, and optional cost fields. Every bucket or state change writes a movement in the same transaction; movements are never edited. `commitment` is `reserved -q, committed +q, on_hand 0`; `commit_release` is `committed -q, on_hand 0`; `packing` and `delivery` are zero-delta; `dispatch` is `on_hand -q, committed -q`; `damage` is a paired transfer with net zero `on_hand`; `reclassify` is a paired transfer with net zero `on_hand` and, for committed staging only, net zero `committed`; returns add a new movement without editing the original dispatch. Equations: `on_hand(pool) = SUM(on_hand_delta)`, `reserved(pool) = SUM(reserved_delta)`, `committed(pool) = SUM(committed_delta)`, `lost_total = SUM(quantity)` over loss kinds, `dispatched_total = SUM(quantity)` over `dispatch`.
- **Reservation granularity and idempotency:** one `StockReservationGroup` covers one checkout submission (`submission_key` UUID UNIQUE) and has `expires_at`, `expiry_deferred_until`, `payment_hold_until`, `payment_hold_reason` (`null`, `unresolved_attempt`, `captured_awaiting_commit`), status in `{active, committed, partially_dispatched, dispatched, released, expired}`. One `StockReservation` row is one allocation of one order line to one stock pool or unit, with `UNIQUE (group_id, order_line_ref, pool_id/unit_id)`, `quantity`, `committed_quantity`, `dispatched_quantity`, CHECK `0 <= dispatched_quantity <= committed_quantity <= quantity`. A single order line can consume more than one pool: checkout splits the quantity across `ready_for_sale` pools in ascending pool ID order and creates one row per slice. Two lines for the same product each have their own `order_line_ref`. The whole cart reserves in one transaction: either every line is fully allocated or nothing is committed. `order_ref`, `order_line_ref`, and `shipment_ref` are opaque **UUID** values. A retried submission returns the existing group and its committed allocations and never re-plans. Full-cart atomicity and group-level expiry make partial failure recoverable by safe retry.
- **Reservation expiry and payment coordination (ADR-010 section 7, ADR-011):** default TTL 20 minutes. **Inventory never reads payments.** `payments` calls `inventory.services.protect_reservation(order_ref)` when an attempt is initiated or becomes unresolved; inventory sets `payment_hold_reason = 'unresolved_attempt'` and `payment_hold_until = min(expires_at + 30 min, created_at + 60 min)` (configurable grace and max hold). The expiry job skips any group with an active hold (`payment_hold_until > now()` or `payment_hold_reason = 'captured_awaiting_commit'`) and reads only local fields. Reconciliation runs every minute; operator escalation opens at 10 minutes (15 minutes for stuck verification). If the provider is still unresolved after the hard max hold, the whole group expires in one transaction and a high-priority reconciliation issue opens; the customer is not told the payment failed. A released/expired group is never reactivated.
- **Release, commitment, and re-arming:** cancellation or a terminal clear failure before payment marks active groups/rows `released` and writes `reservation_release` movements. After verified capture, step 3b runs `inventory.commit_reservation(order_ref)`: it converts reserved q into committed q (`reserved -q, committed +q, on_hand unchanged`), sets reservation `committed_quantity = quantity`, group status `committed`, and emits `inventory.stock_committed`. A released or expired group is never changed back to active. A retry creates a new group after re-checking availability; an existing active unexpired group for the same order (payment retry) is reused.
- **Oversell prevention:** `inventory.reserve()` locks item rows in ascending `inventory_item_id`, then pool/unit order per the global lock order, recalculates available as `on_hand - reserved - committed` for `ready_for_sale`, raises a domain error if the whole cart cannot be allocated, and commits the group and rows with the order and payment intent in one transaction. Database constraints are the final guard.
- **Payment capture, order paid, and inventory shortfall (ADR-011 step 3a/3b):** in step 3a, provider-confirmed capture sets attempt/intent `captured`, calls `inventory.services.mark_captured(order_ref)` (sets `payment_hold_reason = 'captured_awaiting_commit'` on the active group, or returns `missing` without error; no stock quantity change), calls `orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)` (sets `financial_status = paid`, emits `order.paid`), writes `payment.captured`, and commits. Step 3b is separate: it calls `inventory.commit_reservation(order_ref)` and `orders.mark_stock_outcome(order_ref, outcome)`. If the group is active or captured-held and stock is present, reserved q becomes committed q and `stock_status = committed`; no stock leaves the facility. If the group expired/released or stock is unavailable, it does NOT decrement below zero: it records an `InventoryShortfall`, sets `stock_status = needs_stock_resolution`, emits `order.needs_stock_resolution`, alerts the owner, and leaves `financial_status = paid` for refund or reallocation. If the worker crashes between 3a and 3b, `payments.fulfil_captured(order_ref)` and the outbox `payment.captured` handler re-run step 3b idempotently. Capture is never lost; `order.paid` is never rolled back by inventory failure; physical stock is never removed before dispatch.
- **Packing, dispatch, delivery, and returns:** `shipping.pack_shipment` calls `inventory.pack_order_lines(order_ref, lines, shipment_ref)`; packing records a zero-delta `packing` movement and sets unit `committed -> packed`. `shipping.dispatch_shipment` calls `inventory.dispatch_order_lines` in the same short transaction as the shipment status change: each line writes `dispatch` (`on_hand -q, committed -q`; unit `packed -> dispatched`), updates `dispatched_quantity`, and emits `inventory.dispatched`. Dispatch is the physical stock-exit event. `shipping.mark_delivered` calls `inventory.record_delivery`, which writes a zero-delta `delivery` movement (unit `dispatched -> delivered`) and updates shipment/order fulfilment; it never decrements stock again. Customer returns create `customer_return` (+q into a new quarantine pool or unit `returned`) and emit `inventory.return_recorded`; the original dispatch is never edited.
- **Reconciliation:** a physical count creates a `StockReconciliation`; differences become `reconciliation_gain` or `reconciliation_loss` movements with reason and actor. A daily job checks the equations and open `InventoryShortfall`/reconciliation issues; these cases must be verified by automated tests during implementation and are not tested yet.

### 9.3 Breeding management

- `Colony` (species, source, start date) → `BreedingCycle` (start/end, parameters log, parents via `ParentLink`) → `BreedingBatch` (entry date, color, grade, population estimate, raising costs, mortality records, sale readiness). Population estimates are biological estimates, not stock quantities.
- **Connection to inventory without duplication:** when a breeding batch becomes saleable, `breeding.services.mark_sale_ready(batch_id, quantities_by_readiness_class)` calls `inventory.services.intake_pools(product_id, batch_ref, initial_pools, idempotency_key='breeding-intake:<batch_uuid>')` once. Inventory creates **one `StockPool` per readiness class** with the same `batch_ref` and returns the pool ID set; breeding stores that set. Later readiness changes use `inventory.services.reclassify`; a second intake for the same batch is rejected by the unique idempotency key and returns the existing pools. Mortality recorded through inventory emits `inventory.mortality_recorded`, which creates one linked mortality record for the batch; breeding never keeps a separate saleable stock count.
- **Identity boundaries:** `BreedingBatch` owns the breeding event and parentage; `InventoryItem`/`StockPool` own current saleable quantity and readiness; `StockUnit` exists only for unit-mode items (unique fish) and is linked to `IndividualAnimal` by unique `animal_ref`. A product is either pool-tracked or unit-tracked by `InventoryItem.tracking_mode`; the two shapes cannot both count the same animal.
- Costs recorded in breeding are consumed by accounting as `breeding.cost_recorded` events and become inventory cost basis for the batch.

### 9.4 Product Passport

- `PassportPublication` links a public passport to an `IndividualAnimal` (unit-mode) or `LivestockBatch`/`BreedingBatch` (pool-mode) and a species profile. The public URL uses the publication UUID; the animal identity uses `IndividualAnimal.public_id`. The current readiness/availability shown on the passport is read from the one matching `StockUnit` or pool set through `inventory.queries`; livestock stores no duplicate state.
- **Public passport projection** includes: species and variety, batch public code (not internal supplier reference), recorded origin text approved for public display, real product photographs, health/readiness status (public label), holding parameters, recommended care (from species profile), and traceability timeline (intake date, quarantine, readiness, public batch lineage).
- **Explicitly excluded:** supplier identity, purchase cost, internal breeder notes, mortality details that are not public, inventory quantities beyond availability status, and any accounting data. The projection is built by `livestock.queries.public_passport`, which selects only public fields.
- **Future QR access (Priority C):** a passport has a stable public URL that a QR code can encode later. No QR implementation is in scope now.

### 9.5 Checkout, orders, and payments workflow

**Rules:** registration is required to submit an order; guests can browse and keep a guest cart. The cart merges into the customer account at login.

**Separate order status fields (orders module):**

- `financial_status` in `{unpaid, paid, partially_refunded, refunded}` — payment receipt and refunds only.
- `fulfilment_status` in `{unfulfilled, processing, partially_shipped, shipped, delivered, completed}` — packing, shipping, delivery only.
- `stock_status` in `{reserved, committed, packed, partially_dispatched, dispatched, needs_stock_resolution, shortfall_resolved, released}` — inventory commitment and dispatch only.
- `NEEDS_STOCK_RESOLUTION` is the display label for `financial_status = paid AND stock_status = needs_stock_resolution`; it is not a separate financial state. Payment capture/order-paid (step 3a), inventory commitment (step 3b), packing, dispatch, and delivery are independent facts; capture is never lost because stock commitment fails, and physical stock is not removed until dispatch.

**Status vocabulary (authoritative):**

- Payment attempt: `initiated`, `redirected`, `verification_pending`, `unknown`, `captured`, `failed`, `expired`, `amount_mismatch`, `reversed`. Unresolved attempts (block a new attempt): `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`.
- Payment intent: `created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `unresolved`, `captured`, `failed`, `expired`, `cancelled`. `captured` means one attempt is `captured`. `authorized` is not a stored state; Zarinpal verify captures funds, so there is no separate authorization-hold state.
- Reconciliation issue: `open`, `investigating`, `resolved_not_paid`, `resolved_captured`, `resolved_refunded`, `closed`. An issue is non-terminal while `open` or `investigating`.
- Events align as follows: `payment.captured` and `order.paid` are written in step 3a (order financial status becomes `paid`); `order.paid` has the sole meaning "successful financial payment receipt"; `inventory.stock_committed` is written by inventory in step 3b when commitment succeeds; `order.needs_stock_resolution` is written by orders in step 3b when `stock_status` becomes `needs_stock_resolution`; `inventory.dispatched` is written by inventory when physical stock leaves at dispatch; `shipment.created`, `shipment.status_changed`, and `shipment.delivered` follow the shipment lifecycle.
- `OrderLine` stores product snapshot (name, sku, unit price in integer Rial + `currency_code = 'IRR'`, discount share, quantity, shipping class) so history is stable.

**Checkout transaction (short; no provider call inside):** validate user and address → re-price cart → check availability in `ready_for_sale` pools/`available` units → reserve stock for the whole cart (group + rows under row locks in deterministic order; submission key is the idempotency key) → compute package plan and shipping quote → apply promotion with lock → create order (`financial_status = unpaid`, `stock_status = reserved`) and lines (totals snapshot, integer Rial) → create payment intent (`status = created`, no attempt) → write outbox `order.created` → **commit**. Any failure rolls back the whole transaction. **Checkout creates no PaymentAttempt.** After commit, checkout calls `payments.services.initiate(intent_id, request_id)`; initiation claims/creates exactly one attempt (`initiated`, intent `initiation_pending`), calls `inventory.protect_reservation(order_ref)`, emits `payment.initiated`, and commits. The provider request then runs **outside any database transaction** with explicit connect/read timeouts (default 3 s connect, 8 s read, 15 s total deadline); its result is stored in a second short transaction on the correct attempt (authority/redirect, explicit failure, or `unknown` on timeout/ambiguity). A timeout is never recorded as a failed payment; while the attempt is unresolved no new attempt is allowed, the result page says "payment status is being confirmed", reconciliation runs, and the reservation is held within the bounded grace window.

**Payment result (callback, steps 1, 2, 3a, 3b):** (1) a short claim transaction correlates the callback `Authority` with a stored attempt and claims verification with a row lock/token (PaymentIntent → PaymentAttempt), then commits; `Status=NOK` and `Status=OK` are both triggers only, never proof; (2) server-to-server verify/inquiry runs **outside any transaction and without order/inventory locks**, with connect/read timeouts; (3a) a short transaction applies the result once and records the provider-confirmed payment fact: verify authority, amount, and currency match, map positive codes (including Zarinpal code 101 only after authority/amount/state correlation), mark the attempt `captured` and intent `captured`, call `inventory.services.mark_captured(order_ref)` to set a no-expiry hold, call `orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)` to set `financial_status = paid` and write `order.paid`, write `payment.captured` to outbox, **commit**. The capture/order-paid fact is independent of stock and cannot be rolled back by a later inventory failure; (3b) a separate short transaction locks Order → StockReservationGroup → StockReservation → StockPool/StockUnit and calls `inventory.commit_reservation(order_ref)` and `orders.mark_stock_outcome(order_ref, outcome)`. If stock is present and the group is active/captured-held, reserved q becomes committed q (`on_hand` unchanged), `inventory.stock_committed` is written, and `stock_status = committed`. If stock is gone or the reservation expired, `InventoryShortfall` is recorded, `stock_status = needs_stock_resolution`, `order.needs_stock_resolution` is written, no stock goes negative, and `financial_status` stays `paid`. Repeated and concurrent callbacks are no-ops that return the stored result; a timeout leaves the attempt `unknown` for reconciliation. A `NOK` callback is verified via verify/inquiry: documented not-paid becomes `failed`; a late contradictory success is accepted only with authority/amount/state correlation and opens a reconciliation issue; verification timeout stays `unknown`. A verify result of `-50` (amount mismatch) sets the attempt to unresolved `amount_mismatch`, keeps the reservation held, opens a reconciliation issue, and never terminates reconciliation or allows a new attempt by itself. **Crash recovery:** if the process crashes or step 3b fails after 3a committed, the outbox `payment.captured` handler and the every-minute `payments.fulfil_captured(order_ref)` sweep retry inventory commitment idempotently until the order is committed or a shortfall is recorded. The capture fact is never lost and physical stock is never decremented twice. **Lock/external-call rule:** no provider call runs inside a transaction or lock; lock order is SYSTEM_ARCHITECTURE section 7.5 and ADR-011.
- **Unresolved payment blocks retry (safe retry rule, ADR-011):** a new independent payment attempt is not created while any earlier attempt of the intent is `initiated`, `redirected`, `verification_pending`, `unknown`, or `amount_mismatch`. An uncertain initiation (timeout before authority is stored) creates an authority-less `unknown` attempt; it blocks retry and is resolved by an operator with provider evidence (no automatic second session). `amount_mismatch` blocks retry and keeps a reconciliation issue open until an operator resolves it with provider evidence as `resolved_not_paid` (attempt `failed`), `resolved_captured` (attempt `captured`, with actual captured amount recorded and fulfilment or refund chosen), or `resolved_refunded`. New attempts are allowed only after a terminal `failed`/`expired` attempt with no unresolved attempt remaining and no captured attempt. The customer can resume an existing `redirected` session or wait for expiry/reconciliation.
- **Checkout/order creation is not revenue; payment capture is also not automatic revenue.** Verified capture records the receipt (default ledger: clearing vs customer advances/liability). Revenue recognition and COGS are posted when the policy trigger decided in ODD-23 occurs (canonical events `shipment.delivered` or `order.completed`, or `payment.captured` if the owner chooses that policy), and inventory valuation follows ODD-24. Accounting posting is a separate outbox-driven event, not part of the payment transaction. `order.delivered` is not a canonical event. `payments` owns provider `PaymentSettlement` facts and emits `settlement.recorded`; `accounting` posts the settlement ledger effect from that event.
- **Packing, dispatch, delivery:** `shipping.create_shipments` may create shipments after the order is paid and its stock is `committed`. `shipping.pack_shipment` calls `inventory.pack_order_lines` (zero-delta `packing`; unit `committed -> packed`) and sets shipment/order `packed`/`processing`. `shipping.dispatch_shipment` calls `inventory.dispatch_order_lines` in the same short transaction as the shipment handover: this writes `dispatch` (`on_hand -q, committed -q`; unit `packed -> dispatched`), sets order `stock_status = partially_dispatched` or `dispatched` and fulfilment `partially_shipped` or `shipped`, and emits `inventory.dispatched` plus `shipment.status_changed`. `shipping.mark_delivered` calls `inventory.record_delivery` (zero-delta `delivery`; unit `dispatched -> delivered`) and updates shipment/order fulfilment; `order.completed` is emitted when all lines are delivered. Delivery never reduces stock a second time.
- **Cancellation and refund:** before payment, cancellation releases reservations and cancels the intent. After payment but before dispatch, cancellation/refund calls `inventory.release_commitment(order_ref, reason)` after the order/payment decision; committed stock returns to available (staged committed stock is first reclassified to `ready_for_sale` while still committed), and `on_hand` is unchanged. After dispatch, cancellation does not return stock; a customer return creates a new `customer_return` movement into a new quarantine pool / returned unit and never rewrites dispatch. Refunds follow the payments refund lifecycle; returned stock depends on owner policy (ODD-03).
- **Partial shipment:** the package plan may split an order into multiple `Shipment` rows; each has its own packing, dispatch, and delivery status. Order `stock_status` is `partially_dispatched` until all committed quantities are dispatched, then `dispatched`; `fulfilment_status` is derived from shipment states.
- **Diagram:** [05-order-payment-workflow.mmd](diagrams/05-order-payment-workflow.mmd).

**Payments module boundaries:** adapter interface, intent and attempt records, single attempt creation by `payments.services.initiate`, external calls outside database locks with explicit timeouts, server-side verification, idempotency, safe retry blocking while unresolved, duplicate and concurrent callback protection, `unknown` outcome reconciliation, capture-before-commitment, provider settlement facts, and refund lifecycle follow ADR-011. Provider details (Zarinpal documented behavior including code 101 correlation, Rial/IRT amount semantics, auto-verify, inquiry/refund, sandbox tests; BalePay unverified) are in ADR-011. Enabling or disabling a provider only affects new initiations. The global lock order is section 7.5.

### 9.6 Shipping architecture

- **Classification:** `shipping` owns `ProductShippingClass` and `ProductShippingAssignment(product_id, shipping_class_id)` keyed by catalog product ID (section 5.3). `catalog` has no shipping field; checkout copies the class code into the order-line snapshot.
- **Readiness at packing:** live stock is packed from committed pool stock staged as `ready_for_shipping` or a committed unit; `shipping.pack_shipment` calls `inventory.pack_order_lines`. `ready_for_shipping` never enters cart availability. Packing changes fulfilment state, not physical quantity.
- **Methods:** admin-configurable `ShippingMethod` with code, translated label, type (courier, pickup, dedicated delivery, equipment delivery), zone, base price and rules, delivery days/times, seasonal availability, priority, packaging requirements.
- **Eligibility:** rules match on the product's shipping class assignment, specific product or category whitelist/blacklist, weight and dimension limits, postcode/city zone, cart subtotal (free-shipping thresholds), and readiness state (live animals need `ready_for_shipping`/`packed` at dispatch, not at order time).
- **Quote:** `shipping.quote(lines, address)` returns available methods with prices and reasons for unavailable methods.
- **Shipping Compatibility Matrix:** each shipping class declares compatible classes in a matrix table (for example live animals cannot share a package with equipment that could crush or contaminate). `shipping.plan_packages(lines, address)` groups lines into packages using the matrix and limits (max packages, max live animals per package, weight/size). If two items are incompatible, they are placed in separate packages; each package selects its own method in checkout. If no method covers a package, checkout blocks with a clear message.
- **Shipments:** created after verified payment and inventory commitment (order `financial_status = paid`, `stock_status = committed`), or on admin action for cash-like manual flows if the owner enables them later. Each shipment references its items and chosen method; `pack_shipment` calls `inventory.pack_order_lines`; `dispatch_shipment` calls `inventory.dispatch_order_lines` in the same short transaction as the handover status change; this is the physical stock exit. `mark_delivered` calls `inventory.record_delivery` and updates shipment/order fulfilment only. Tracking updates write history and events.
- **Cancellation before dispatch:** `shipping.cancel_unshipped(shipment_id)` cancels the shipment and, under the recorded order cancellation/refund decision, calls `inventory.release_commitment` so committed stock returns to available without changing `on_hand`. After dispatch, cancellation is not a stock event; customer returns use `customer_return`.
- **Open business data:** zones, prices, providers, and legal restrictions are data (ODD-02, ODD-12). The engine is not seeded with invented rules.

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
- **Balance enforcement:** only the posting service inserts entries and lines, always in one transaction; the runtime database role has INSERT/SELECT only on journal tables (no UPDATE/DELETE); a `DEFERRABLE INITIALLY DEFERRED` constraint trigger on `JournalLine` asserts at COMMIT that each entry has at least two lines, `SUM(debit_amount_rial) = SUM(credit_amount_rial)`, `SUM(debit_amount_rial) > 0`, and all lines share the entry currency; a deferred trigger on `JournalEntry` rejects an entry with no lines; a BEFORE INSERT trigger on `JournalEntry`/`JournalLine` reads `LedgerConfig.functional_currency` with `FOR SHARE` and rejects a mismatch (a row CHECK cannot read another table). `LedgerConfig` is a single row (`id = 1`); its `functional_currency` is immutable while any `JournalEntry` exists, and a concurrent update blocks on the shared lock, so the trigger cannot race a currency change. Reversal integrity is enforced by a CHECK, a partial unique index on `reverses_entry_id`, and triggers that reject reversing a reversal and verify the swapped-line equality. A committed `JournalEntry` is always complete and posted; there is no draft state and no editable status in ledger tables. A reversal is a new entry, not an editable version of the original.
- **Capture versus revenue recognition:** authorization is not a stored payment state and has no journal entry; provider-confirmed capture (`attempt.status = captured`, `intent.status = captured`) records cash/clearing against a customer-advance/liability account by default (`payment.captured:<attempt_uuid>`); revenue recognition is a separate posting when the policy trigger in **ODD-23** occurs, using canonical event `shipment.delivered` or `order.completed` (or `payment.captured` if the owner chooses that policy); COGS follows the recognition rule and valuation method **ODD-24**; gateway fees post from `payment.fee_recorded`; **`payments` owns `PaymentSettlement` and is the only producer of `settlement.recorded`; `accounting` consumes the event and posts the settlement ledger effect idempotently**; refunds and reversals are new entries. `order.delivered` is not a canonical event. The exact recognition trigger is owned by the owner and accounting reviewer and is not invented here.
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
- **Stage 1 (actual design now):** the application process family connects to `aip` with per-component narrow roles. **Only the `web` process holds the `aip_private` credential** (it serves `/owner/ledger/`); `worker` and `scheduler` have no private DB credential and no private connection alias. The private connection is opened lazily only inside the owner route/service. Backup and migration steps use separate credentials and encryption keys. The separate database stops business-role SQL, cross-module ORM queries, ordinary business-credential leaks, and business-only dump restores from reaching private data, and the credential split keeps private access out of worker/scheduler. It does **not** stop a full `web`-process compromise (RCE) or a deployment shell/host compromise, because those hold both credentials. The owner accepts this residual risk in **ODD-27**.
- **Stage 2 (not built now):** a separate owner-ledger process/service with independent credentials and a restrictive network/security boundary; the business `web`, `worker`, and `scheduler` lose private DB credentials. ODD-27 decides whether and when to build it.
- Owner routes require TOTP MFA on the owner session and password re-authentication valid for 15 minutes; no JSON API, no AI tool, no export from business modules. No module imports `private_ledger`; its routes are mounted from its own app and `admin_console` only renders a link.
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
| A-03 | Reservation TTL default is 20 minutes, grace window 30 minutes after expiry, and max hold 60 minutes from group creation, all configurable; one reservation group covers a checkout submission and one reservation row is one order-line allocation to one pool/unit; payments sets a bounded hold through `inventory.services.protect_reservation` while an attempt is unresolved and a no-expiry hold through `mark_captured` when captured; inventory never reads payments | Checkout, inventory expiry, payments | `inventory`/`payments` implementation |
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
| A-16 | Payment retry is blocked while any attempt is unresolved (`initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`); escalation at 10 minutes (15 for stuck verification); provider timeouts 3 s connect / 8 s read / 15 s total | Payments, checkout, operations | ADR-011 / `payments` implementation |
| A-17 | Payment capture and order-paid are recorded in step 3a (attempt and intent `captured`, reservation capture hold marked, order `financial_status = paid`, `order.paid` emitted) before inventory commitment in step 3b; a crash is recovered by an idempotent commitment sweep; a shortfall leaves `financial_status = paid` and `stock_status = needs_stock_resolution`; physical stock remains until dispatch | Payments, orders, inventory, accounting | ADR-011/ADR-010 implementation |
| A-18 | `InventoryItem.tracking_mode` is fixed at creation (`pool` or `unit`); one `IndividualAnimal` maps to one `StockUnit` by unique `animal_ref`; a breeding batch intake creates one `StockPool` per readiness class in one idempotent call | Inventory, livestock, breeding | `inventory`/`livestock`/`breeding` implementation |
| A-19 | Checkout creates Order and PaymentIntent only; `payments.services.initiate` is the only creator/claimer of PaymentAttempt. Each StockPool stores `on_hand`, `reserved`, and `committed`; packing and delivery have zero bucket deltas; dispatch decreases `on_hand` and `committed` once; `lost_total` and `dispatched_total` are historical counters | Checkout, payments, orders, inventory, shipping | ADR-010/ADR-011 implementation |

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
| A1 — Foundation | Repository code skeleton, settings by environment, Docker Compose dev, CI with import-linter and tests, `identity` (custom user first), `core`, `audit`, `jobs` outbox (`OutboxEvent`, `jobs_outbox_event`, financial dedupe retention), `observability`, `media` base, per-process DB roles (worker/scheduler without private credential) | A | ADR-000 accepted; ODD-08 accepted. **ODD-23..28 do not block A1** |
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

**Verdict: READY FOR INDEPENDENT APPROVAL**

This verdict means the architecture is ready for independent review. It is not approval. Only independent review (ChatGPT) can authorize Mission A1.

What is ready after Mission A0.5:
- One authoritative dependency graph: layers L5 → L0, one dependency table, one same-layer exception table, one layer diagram, and explicit identifier types. `inventory` never imports or reads `payments`; `payments` calls inventory hold/mark/release/commit services; `shipping` calls inventory packing/dispatch/delivery services; `private_ledger` is imported by no module; `checkout→cart`, `seo→cms→reviews`, `assistant→seo/aquariums`, `promotions→catalog`, `shipping→inventory`, `shipping→orders`, `payments→inventory`, `payments→orders`, and `aquariums→compatibility` are explicit acyclic exceptions.
- Canonical ownership is fixed: `catalog` owns `Product`; `shipping` owns `ProductShippingAssignment`; `species` owns `SpeciesProfile`; `livestock` owns `LivestockBatch` and `IndividualAnimal`; `breeding` owns `BreedingBatch`; `inventory` owns `InventoryItem`, `StockPool`, and `StockUnit`; `payments` owns `PaymentAttempt` and provider `PaymentSettlement` facts and emits `settlement.recorded`; `accounting` owns settlement ledger postings and `JournalEntry`; `jobs` owns `OutboxEvent` (`jobs_outbox_event`); `private_ledger` owns personal records in a separate database.
- Livestock/inventory identity is coherent: `IndividualAnimal.public_id` ↔ unique `StockUnit.animal_ref` is one-to-one; `InventoryItem.tracking_mode` (`pool`/`unit`) is immutable; one breeding batch intake creates one `StockPool` per readiness class under one idempotency key; livestock owns biology/passport and inventory owns current commercial state.
- Physical inventory is correct: `StockPool` stores `on_hand`, `reserved`, and `committed`; `available = on_hand - reserved - committed` only for `ready_for_sale`; capture and order commitment keep stock on hand; packing is zero-delta; **dispatch is the physical stock-exit event** (`on_hand -q`, `committed -q`); delivery is zero-delta; damage preserves total stock; customer returns add a new movement without rewriting dispatch; `lost_total` and `dispatched_total` are historical counters, never buckets. The movement table is complete for intake, reservation, release, expiry, commitment, commit release, packing, dispatch, delivery, reclassification, damage, damage-to-loss, mortality, loss, customer return, supplier return, reconciliation gain/loss, and manual adjustment.
- Payment/order/fulfilment states are separate: Checkout creates Order and PaymentIntent only; `payments.services.initiate` is the single PaymentAttempt owner; `order.paid` means successful financial payment receipt and is emitted in step 3a together with the capture fact and order `financial_status = paid`; step 3b commits inventory only (`reserved -> committed`) or records a shortfall while financial status stays paid; a crash between 3a and 3b is recovered by an idempotent fulfilment sweep; unresolved attempts (including authority-less `unknown` and `amount_mismatch`) block new attempts; `NOK` and code 101 are verified and correlated; the state tables include current state, trigger, preconditions, new state, database, outbox, inventory, financial, customer-visible, and recovery columns; the lock order covers PaymentIntent through ShipmentItem and no provider call runs under a transaction or lock.
- Financial integrity is closed: all money is non-negative integer Rial with explicit `currency_code = 'IRR'`; Toman is display only via one exact factor-10 formatter; posted journal entries are complete, balanced, and immutable; reversal is a new linked entry that cannot be reversed; deferred triggers and runtime/migration privilege separation are specified; functional currency uses `FOR SHARE` on immutable single-row `LedgerConfig`; `payments` owns provider `PaymentSettlement` facts and emits `settlement.recorded`, `accounting` consumes the event and owns the settlement posting; ODD-23/24/25/26 remain open.
- Outbox/event consistency is closed: one `OutboxEvent` model/table, at-least-once delivery with idempotent consumers, schema versioning, retry, dead letter, replay, 30-day outbox archival, and permanent financial dedupe evidence (`ProcessedEvent` retained indefinitely plus domain unique keys including `settlement.recorded:<settlement_uuid>`). No exactly-once claim exists.
- Private-ledger privileges match the threat boundary: separate database and role; only `web` holds the private DB credential; `worker` and `scheduler` have none; backup and migration use separate restricted credentials and keys; staff cannot access owner routes; private records are excluded from AI, reporting, search, demo data, exports, logs, and analytics; Stage 1 web-process/RCE or host compromise can still expose private data, and ODD-27 remains open until owner acceptance.
- Mobile is first-class and measurable (PRD-UX-04): purpose-designed navigation, galleries, search/filter sheets, sticky purchase controls, cart/checkout/payment result, account/orders, knowledge center, AI assistant, RTL/LTR, dark/light, 44×44 touch targets with listed exceptions ≥ 24×24, WCAG 2.2 AA practices, visual regression, real-device checks, the 320/360/375/390/430/768/1024/1280/1440 matrix, and separate mobile/desktop Core Web Vitals and resource budgets.
- Critical business invariants are list as **test obligations** (TEST_STRATEGY INV-01..INV-33); no application test has been executed.

Limitations stated honestly: the validator is regex-based, Mermaid sources were checked structurally but not rendered (`mmdc` absent), trigger SQL is described but not compiled, no SQL/database, application, provider, LLM, browser, mobile, or performance test has been run, and no runtime behavior has been observed.

Conditions for later implementation milestones (not conditions for this review):
1. **Accept revised ADR-000** and run the dependency compatibility check in Mission A1 (ODD-08).
2. **Resolve release-blocking business decisions before their feature slice ships:** ODD-01, ODD-02, ODD-04, ODD-12, ODD-17, ODD-19, ODD-23. They do not block the architecture or Mission A1; they block the related Priority A/B feature release.
3. **Resolve operational decisions before production provisioning:** ODD-05, ODD-06, ODD-07, ODD-20, ODD-27.
4. **Priority B gates:** ODD-04, ODD-11, ODD-23, ODD-24, ODD-25, ODD-26, ODD-09, ODD-10, ODD-03, ODD-14.
5. **Payment gate:** ODD-28 before any IRT request or auto-verify assumption; ODD-18 before BalePay adapter work.
6. Provide an owner-confirmed backup retention schedule and restore-test owner at deployment planning.

Open decisions that remain intentionally unresolved and the modules they block:
- **ODD-23 revenue recognition:** blocks `accounting` revenue/COGS posting and `reporting` revenue/profitability (Priority B, A7); does not block `payments` capture or Mission A1.
- **ODD-24 inventory valuation:** blocks `accounting` COGS/valuation posting and `reporting` stock value/margin (A7); cost facts are stored from day one.
- **ODD-25 breeding cost allocation:** blocks `breeding` profitability costing, `inventory` intake cost capitalization, `accounting` breeding/mortality postings (A7).
- **ODD-26 functional currency/multi-currency:** blocks foreign-currency postings and A7 accounting schema design; single `IRR` functional currency is safe now.
- **ODD-27 private ledger isolation:** blocks `private_ledger` production use/release (Priority B) until the owner accepts the Stage 1 residual risk; does not block Mission A1 or the credential matrix.
- **ODD-28 Zarinpal IRT/auto-verify:** blocks IRT requests and any auto-verify assumption; Rial-only boundary is safe now and does not block Mission A1.
- Other open decisions that block Priority A feature slices: ODD-01, ODD-02, ODD-04, ODD-12, ODD-17, ODD-19; operational gates ODD-05, ODD-06, ODD-07, ODD-20. None of these block the technical Foundation mission A1 except ODD-08 (version acceptance).

Other honest limits: provider behavior (Zarinpal IRT verify unit and auto-verify, BalePay capabilities) is unverified; legal/tax/DOA policies are owner decisions; no runtime test or rendered diagram exists yet.

Mission A0.5 delivers corrected architecture documents only. No application code, models, migrations, dependencies, or infrastructure were created, and no application test was run. Implementation must not start until independent review accepts this architecture; Mission A1 has not been started. The final report with full evidence is `docs/reports/MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md`.
