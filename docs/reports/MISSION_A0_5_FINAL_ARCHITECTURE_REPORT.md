# Mission A0.5 — Final Architecture Consistency Closure Report

- **Repository:** `D:/GitHub Desktop/aquatic-intelligence-platform`
- **Date:** 2026-12-16
- **Status:** Architecture proposal for independent review. **Not approved. Mission A1 not started.**
- **Verdict:** **READY FOR INDEPENDENT APPROVAL** (ready for ChatGPT review; not approval)
- **Scope:** Final one-pass correction of known architecture contradictions and full documentation validation. Documentation only; no application code, dependencies, commits, or pushes.

---

## 1. Repository verification

| Item | Verified value |
| --- | --- |
| Absolute path | `D:/GitHub Desktop/aquatic-intelligence-platform` |
| Repository name | `aquatic-intelligence-platform` |
| Branch | `main` |
| HEAD commit | `9f685435b9915d6788eb852b43fe45023f438ab1` |
| Remote URL | `origin` → `https://github.com/Niknam1382/aquatic-intelligence-platform.git` (fetch/push) |
| Git status (`git status --porcelain=v1`) | ` M README.md`, `?? .gitignore`, `?? docs/`, `?? tools/` |
| Documentation tree | `docs/product/PRODUCT_BASELINE.md`; `docs/architecture/{SYSTEM_ARCHITECTURE,ADR_INDEX,OPEN_DECISIONS,TEST_STRATEGY,THREAT_MODEL,TRACEABILITY_MATRIX}.md`; `docs/architecture/ADRs/ADR-000..020`; `docs/architecture/diagrams/01..07.mmd`; `docs/reports/MISSION_A0*.md` |
| Mission A1 started | **No.** No `manage.py`, `package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, Compose file, Django project, app, model, migration, API, or template exists. |
| Smart Business | Not inspected or modified. |
| Commits / pushes / deployment / GitHub settings | None made. Working tree remains uncommitted, including all Mission A0.5 changes. |

---

## 2. Exact files changed

| File | Change in Mission A0.5 |
| --- | --- |
| `docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md` | Rewritten: three pool buckets, committed/packed/dispatched/delivered/returned unit states, complete movement table, dispatch as physical stock exit, reserved-stock reclassification prohibition, updated constraints and equations. |
| `docs/architecture/ADRs/ADR-011-payment-boundaries.md` | Rewritten: single PaymentAttempt owner, order-paid at capture, separate inventory commitment, full state tables with financial/inventory/outbox/recovery columns, lock order through Shipment/ShipmentItem, provider settlement ownership. |
| `docs/architecture/ADRs/ADR-012-financial-ledger.md` | Settlement ownership updated (`payments` owns `PaymentSettlement` facts and emits `settlement.recorded`; `accounting` consumes and posts); cost snapshot wording aligned to new movements; journal/currency/reversal rules unchanged. |
| `docs/architecture/ADRs/ADR-013-owner-private-ledger-isolation.md` | Data-hygiene wording aligned: private records excluded from AI, reporting, public search, demo data, general exports, logs, and analytics; Stage 1/Stage 2 matrix and ODD-27 boundary unchanged. |
| `docs/architecture/ADRs/ADR-004-module-communication.md` | Durable domain keys for financial dedupe added; outbox retention wording aligned with settlement ownership. |
| `docs/architecture/SYSTEM_ARCHITECTURE.md` | Version 1.4; dependencies/exceptions (`shipping→inventory`, accounting no-import), ownership table, event catalogue, module entries, consistency/lock rules, rewritten sections 9.2/9.5/9.6, assumptions A-17..A-19, section 24 verdict. |
| `docs/architecture/ADR_INDEX.md` | Mission A0.5 revision notes; superseded A0.4 statements corrected (reserved reclassification, settlement producer). |
| `docs/architecture/OPEN_DECISIONS.md` | Header and ODD-23 wording only; ODD-23..ODD-28 remain Open; no business policy invented. |
| `docs/architecture/TEST_STRATEGY.md` | INV-02/03/11/21/23/26/27/28 aligned; INV-30..INV-33 added (33 invariants). |
| `docs/architecture/THREAT_MODEL.md` | T-05, T-07, T-32 and header aligned with committed stock, dispatch exit, order-paid at capture, settlement ownership. |
| `docs/architecture/TRACEABILITY_MATRIX.md` | INV rows updated for PRD-INV-02/03/04/06, PRD-ORD-01/02, PRD-PAY-05, PRD-ACC-05/06; new invariant references added; 84 IDs preserved. |
| `docs/product/PRODUCT_BASELINE.md` | PRD-INV-02/03/04/06, PRD-ORD-01, PRD-PAY-05, PRD-ACC-05/06 clarified; no new requirement IDs; no business policy added. |
| `docs/architecture/diagrams/03-module-architecture.mmd` | Explicit exception list adds `shipping→inventory`. |
| `docs/architecture/diagrams/04-data-relationships.mmd` | Pool buckets, committed unit states, movement links, PaymentSettlement/ledger and shipment/dispatch relationships updated. |
| `docs/architecture/diagrams/05-order-payment-workflow.mmd` | Checkout creates no attempt; initiation owns attempt; step 3a marks order paid; step 3b commits stock; packing/dispatch/delivery flow added. |
| `README.md` | Status, documentation links, current stage, and project status updated to Mission A0.5 / version 1.4. |
| `tools/validate_docs_a05.py` | New persistent read-only validator for the complete A0.5 document set. |
| `docs/reports/MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md` | New final report (this file). |

Preserved historical reports and earlier validators are not rewritten. They are evidence of earlier missions, not current architecture.

---

## 3. Final module dependency graph and ownership

### 3.1 Authoritative graph

The single authoritative graph is `SYSTEM_ARCHITECTURE.md` section 5.1 plus its same-layer exception table; section 6, the ownership table, and diagram 03 derive from it. Direction is **L5 → L0**. Same-layer edges are denied by default and are acyclic.

**Explicit same-layer exceptions (complete):**

| Layer | Edge | Mechanism |
| --- | --- | --- |
| L0 | `media → audit` | audit record write |
| L2 | `inventory → catalog` | validate product UUID at service boundary |
| L2 | `promotions → catalog` | read eligibility for discounts |
| L2 | `shipping → catalog` | read product references/state |
| L2 | `shipping → orders` | read order status through queries |
| L2 | `shipping → inventory` | call packing, dispatch, delivery services; no table access |
| L2 | `payments → orders` | read order total; call `mark_paid_financial` / `mark_refunded` |
| L2 | `payments → inventory` | call hold/commit/release/settle-service methods; inventory never reads payments |
| L2 | `livestock → inventory` | intake/readiness service calls |
| L2 | `livestock → catalog` | product references |
| L2 | `livestock → species` | read species profile |
| L2 | `breeding → inventory` | intake/reclassify service calls |
| L2 | `breeding → species` | read species profile |
| L2 | `knowledge → species` | read species profile |
| L2 | `orders → catalog` | read product snapshot at order creation |
| L3 | `checkout → cart` | orchestrate cart read/clear |
| L3 | `seo → cms` | read pages; approval-gated updates |
| L3 | `cms → reviews` | read approved review blocks |
| L3 | `assistant → seo` | read public URLs/metadata |
| L3 | `assistant → aquariums` | read requesting user's own profiles |
| L3 | `aquariums → compatibility` | deterministic `evaluate(input)` call |

**Forbidden or replaced edges:**

- `inventory → payments`: prohibited and absent. Inventory stores only local `payment_hold_reason`/`payment_hold_until`.
- `payments → inventory`: allowed same-layer exception using `protect_reservation`, `mark_captured`, `release_reservation`, `commit_reservation`.
- `private_ledger → admin_console`: prohibited. No module imports `private_ledger`; its routes are mounted from its own app and `admin_console` renders only a plain link to `/owner/ledger/`.
- `accounting → commerce modules`: no import; accounting consumes outbox events and read-only UUID references only.
- `shipping → inventory`: explicit exception; inventory never imports shipping.

### 3.2 Canonical ownership

| Entity | Owner | Boundary rule |
| --- | --- | --- |
| `Product` | `catalog` | `public_id` UUID crosses boundaries; internal bigint id does not |
| `ProductShippingAssignment` | `shipping` | keyed by catalog product UUID; catalog has no shipping field |
| `SpeciesProfile` | `species` | read by queries/opaque UUID; no copied biological ranges |
| `LivestockBatch`, `IndividualAnimal` | `livestock` | biology, origin, photos, health, parentage, passport |
| `BreedingBatch` | `breeding` | biological batch identity; no stock quantity |
| `InventoryItem`, `StockPool`, `StockUnit` | `inventory` | current commercial state, buckets, reservations, movements |
| `PaymentAttempt` | `payments` | created/claimed only by `payments.services.initiate` |
| `PaymentSettlement` (provider settlement facts) | `payments` | settlement import/reconciliation; emits `settlement.recorded` |
| Settlement ledger posting | `accounting` | consumes `settlement.recorded`; writes journal tables only |
| `OutboxEvent` / table `jobs_outbox_event` | `jobs` | written only through `jobs.outbox.publish` |
| `JournalEntry`, `JournalLine` | `accounting` | append-only; reversal creates new linked entry |
| Private personal records | `private_ledger` | separate database `aip_private`, separate role, owner-only |

---

## 4. Final livestock/inventory identity model

- `InventoryItem.tracking_mode` is immutable: `pool` or `unit`. A pool-mode item never has `StockUnit` rows; a unit-mode item never has `StockPool` rows. A trigger and service guard enforce this.
- `livestock` owns `IndividualAnimal` identity, photos, health history, parentage, and passport. `inventory` owns the one matching `StockUnit` and its current commercial state.
- `IndividualAnimal.public_id` is a UUID. `StockUnit.animal_ref` is a UUID, UNIQUE, opaque, with no FK. One animal maps to exactly one unit. `inventory.services.intake_unit(product_id, animal_ref, ...)` is idempotent on `animal_ref`; a retry returns the existing unit.
- `BreedingBatch.public_id` is a UUID; `StockPool.batch_ref` is an opaque UUID. One breeding batch intake creates one `StockPool` per readiness class with the same `batch_ref` under `idempotency_key='breeding-intake:<batch_uuid>'`. Retry returns the existing pool set; later changes use `reclassify`; no second intake.
- `StockPool.id`, `StockUnit.id`, `InventoryItem.id` are internal bigint values and never cross a module boundary. `order_ref`, `order_line_ref`, `shipment_ref`, `animal_ref`, `batch_ref` are opaque UUIDs.
- `StockUnit` has one exclusive state: `quarantined`, `acclimating`, `unavailable`, `damaged`, `available`, `reserved`, `committed`, `packed`, `dispatched`, `delivered`, `lost`, `returned`, `supplier_returned`. Present states are the first nine except non-present `dispatched`, `delivered`, `lost`, `supplier_returned`.

---

## 5. Final stock equations and movement deltas

### 5.1 Pool buckets and constraints

Each `StockPool` stores `on_hand` (physical present), `reserved` (active checkout hold), and `committed` (present stock committed to a paid order). `available` is computed, never stored:

`available(pool) = CASE WHEN readiness_class = 'ready_for_sale' THEN on_hand - reserved - committed ELSE 0 END`

Constraints:

- `on_hand >= 0`, `reserved >= 0`, `committed >= 0`, `reserved + committed <= on_hand`.
- `reserved = 0` unless `readiness_class = 'ready_for_sale'`.
- `committed = 0` unless `readiness_class IN ('ready_for_sale','ready_for_shipping')`.
- `readiness_class = 'ready_for_shipping'` requires `reserved = 0 AND committed = on_hand`.
- Other readiness classes (`in_quarantine`, `acclimating`, `temporarily_unavailable`, `damaged`) require `reserved = 0 AND committed = 0`.

### 5.2 Equations

1. `on_hand(pool) = SUM(on_hand_delta)`
2. `reserved(pool) = SUM(reserved_delta)`
3. `committed(pool) = SUM(committed_delta)`
4. `available(pool)` as above; 0 for every other class.
5. `lost_total(item) = SUM(quantity)` over `mortality`, `loss`, `damage_to_loss`, `reconciliation_loss` — historical counter, never a bucket.
6. `dispatched_total(item) = SUM(quantity)` over `dispatch` — historical counter, never a bucket.
7. `physical_stock(product) = SUM(on_hand over pool-mode pools) + COUNT(unit-mode units in present states)`.
8. `saleable_stock(product) = SUM(available over ready_for_sale pools) + COUNT(units with state = 'available')`.

### 5.3 Movement table (exact deltas)

| Kind | `on_hand_delta` | `reserved_delta` | `committed_delta` | Unit / pool transition | Historical effect |
| --- | --- | --- | --- | --- | --- |
| `intake` | +q | 0 | 0 | new unit or target pool | — |
| `reservation` | 0 | +q | 0 | `available → reserved` | — |
| `reservation_release` | 0 | −q | 0 | `reserved → available` | — |
| `reservation_expire` | 0 | −q | 0 | `reserved → available` | — |
| `commitment` | 0 | −q | +q | `reserved → committed` | — |
| `commit_release` | 0 | 0 | −q | `committed → available` (staged stock first reclassed to `ready_for_sale`) | — |
| `packing` | 0 | 0 | 0 | `committed → packed`; pool records shipment reference | — |
| `dispatch` | −q | 0 | −q | `packed → dispatched`; **physical exit** | `dispatched_total +q` |
| `delivery` | 0 | 0 | 0 | `dispatched → delivered` | — |
| `reclassify` | −q/+q net 0 | 0 | 0 for available; −q/+q net 0 for committed staging | source→target pool; allowed present state | — |
| `damage` | −q/+q net 0 | 0 | 0 | source→`damaged` pool; unit→`damaged` | — |
| `damage_to_loss` | −q | 0 | 0 | damaged pool/unit → `lost` | `lost_total +q` |
| `mortality` | −q | 0 | 0 | present unreserved/uncommitted → `lost` | `lost_total +q` |
| `loss` | −q | 0 | 0 | present unreserved/uncommitted → `lost` | `lost_total +q` |
| `customer_return` | +q | 0 | 0 | new `in_quarantine` pool or unit→`returned` | — |
| `supplier_return` | −q | 0 | 0 | unreserved/uncommitted → `supplier_returned` | — |
| `reconciliation_gain` | +q | 0 | 0 | counted present pool/unit | — |
| `reconciliation_loss` | −q | 0 | 0 | counted present pool/unit → `lost` | `lost_total +q` |
| `manual_adjustment` | +q or −q | 0 | 0 | unreserved/uncommitted present pool/unit | — |

Rules: paired `reclassify`/`damage` rows share one transfer UUID and sum to zero per item. Reserved stock is never reclassified. Committed stock moves only between `ready_for_sale` and `ready_for_shipping` while preserving `committed`. Dispatched, delivered, lost, and supplier-returned stock is never reclassified. `commitment` and capture never reduce `on_hand`; packing never reduces `on_hand`; dispatch is the only customer-shipment physical exit; delivery never decrements again; customer return is a new movement and never rewrites dispatch. Movements are append-only.

### 5.4 Reservation rules

`StockReservationGroup` is per submission (`submission_key` UNIQUE), with status `{active, committed, partially_dispatched, dispatched, released, expired}` and local hold fields. `StockReservation` is per order line per pool/unit with `quantity`, `committed_quantity`, `dispatched_quantity`, CHECK `0 <= dispatched_quantity <= committed_quantity <= quantity`. A line can span `ready_for_sale` pools in ascending pool ID order. Full-cart atomicity: all lines or none. Retry returns the existing group and never re-plans. Expired/released groups are never reactivated. Expiry reads only local holds; captured-held groups never expire.

---

## 6. Final payment/order/fulfilment state models

### 6.1 Owners and separate fields

- `payments` owns `PaymentProvider`, `PaymentIntent`, `PaymentAttempt`, `Refund`, `PaymentSettlement`, `PaymentReconciliationIssue`, `ProviderCallbackLog`. `payments.services.initiate` is the single creator/claimer of `PaymentAttempt`. Checkout creates `Order` + `PaymentIntent` only.
- `orders` owns three independent fields: `financial_status` (`unpaid`, `paid`, `partially_refunded`, `refunded`), `fulfilment_status` (`unfulfilled`, `processing`, `partially_shipped`, `shipped`, `delivered`, `completed`), `stock_status` (`reserved`, `committed`, `packed`, `partially_dispatched`, `dispatched`, `needs_stock_resolution`, `shortfall_resolved`, `released`).

### 6.2 PaymentAttempt states

States: `initiated`, `redirected`, `verification_pending`, `unknown`, `captured`, `failed`, `expired`, `amount_mismatch`, `reversed`.
Terminal: `failed`, `expired`, `reversed`; `captured` can later become `reversed` by a full provider reversal (partial refunds are `Refund` rows). **`amount_mismatch` is not terminal.** Unresolved (block new attempts): `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`. `authorized` is not a stored state.

Key transitions (full 22-row table with database, outbox, inventory, financial, customer-visible, and recovery columns is in ADR-011):

| Current → new | Trigger | Guarantee |
| --- | --- | --- |
| none → `initiated` | `payments.services.initiate` after checkout | one attempt per request; intent `initiation_pending`; bounded hold; no provider call inside transaction |
| `initiated` → `redirected` / `failed` / `unknown` | provider accept / explicit reject / timeout or ambiguity | timeout is unknown, never failed |
| `redirected` or `verification_pending` → `verification_pending` | callback OK or NOK with matching authority | callback is trigger only; claim token; verify outside transaction |
| `verification_pending` → `captured` (step 3a) | verify 100 or correlated 101 | intent captured, capture hold, order financial paid, `order.paid`, `payment.captured`; no stock quantity change |
| `verification_pending` → `amount_mismatch` | verify -50 | unresolved; issue open; hold kept; retry blocked |
| `verification_pending` → `failed` | verified not-paid or authoritative inquiry FAILED | terminal; release/expiry rules apply |
| `verification_pending` → `unknown` | timeout/unreadable | retry blocked; reconciliation continues |
| `unknown` → `captured` / `failed` | inquiry/verify or operator evidence | recovery follows same step 3a rules |
| `amount_mismatch` → `captured` / `failed` | operator evidence (`resolved_captured`, `resolved_not_paid`, `resolved_refunded`) | recorded actor/reason/evidence; never automatic |
| `captured` → `reversed` | full provider reversal | capture fact retained; refund linked |

### 6.3 PaymentIntent states

States: `created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `unresolved`, `captured`, `failed`, `expired`, `cancelled`. `captured` means one attempt is captured; never retried. Full 12-row table with all effect columns is in ADR-011. A `cancelled` intent releases reservations through inventory; a late verified capture after release/expiry is still recorded as `captured` with order `financial_status = paid` and `stock_status = needs_stock_resolution`.

### 6.4 Lock order and external-call boundary

One lock order: `PaymentIntent` → `PaymentAttempt` → `Order` → `OrderLine` → `Coupon` → `StockReservationGroup` → `StockReservation` → `StockPool`/`StockUnit` → `Shipment` → `ShipmentItem`. External HTTP calls (payment, LLM, SMS, email, storage) never run inside a transaction or row lock. Checkout: Coupon → stock group/rows/stock; no attempt. Initiation: intent → attempt → inventory hold update; provider call after commit. Step 3a: intent → attempt → order → inventory capture hold. Step 3b: order → reservation group → reservations → stock. Packing/dispatch: order → stock → shipment. Delivery: order → stock → shipment. Expiry never locks payment rows.

---

## 7. Capture and inventory failure-recovery workflow

**Checkout transaction:** validate user/address → re-price → check availability → reserve whole cart → package plan/shipping quote → promotion lock → create order (`unpaid`, `reserved`) and lines → create `PaymentIntent` (`created`, no attempt) → outbox `order.created` → commit.

**Payment initiation:** after checkout commit, `payments.services.initiate(intent_id, request_id)` locks intent, returns an existing attempt for the same request ID, rejects new attempt if any unresolved attempt or captured intent, otherwise inserts one attempt `initiated`, sets intent `initiation_pending`, calls `inventory.protect_reservation(order_ref)`, emits `payment.initiated`, commits. Provider `create_payment` runs outside transaction with 3 s connect / 8 s read / 15 s total defaults. Accept → `redirected`/`awaiting_payment`; explicit reject → `failed`; timeout/ambiguity → `unknown` with no authority, still blocking retry.

**Callback:** step 1 correlates authority, locks intent then attempt, claims verification with token; `Status=NOK` and `Status=OK` are triggers only. Step 2 verify/inquiry runs outside any transaction; `-50` → `amount_mismatch`; not-paid → `failed`; timeout → `unknown`; code 101 requires matching authority, expected amount/currency, and state `verification_pending` or already `captured`.

**Step 3a (capture and order-paid fact, no stock dependency):** lock intent → attempt → call `orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)` (sets order `financial_status = paid`, emits `order.paid`) → call `inventory.mark_captured(order_ref)` (sets `payment_hold_reason = captured_awaiting_commit`, no stock change) → write attempt/intent `captured`, `payment.captured` → commit. This is the only point where `order.paid` means financial receipt. If local commit fails, provider inquiry/verify and the idempotent apply path recover the external fact.

**Step 3b (inventory commitment, separate transaction):** lock order → reservation group → reservations → stock. Call `inventory.commit_reservation(order_ref)` and `orders.mark_stock_outcome(order_ref, outcome)`.
- Group active/captured-held and stock present: `reserved −q`, `committed +q`, `on_hand` unchanged; reservation/group `committed`; emit `inventory.stock_committed`; set `stock_status = committed`.
- Group expired/released or stock unavailable: no negative stock; record `InventoryShortfall` and reconciliation issue; set `stock_status = needs_stock_resolution`; emit `order.needs_stock_resolution`; `financial_status` stays `paid`; payment remains `captured`; owner alerted for refund or reallocation after fresh availability check.

**Failure recovery:** a crash after 3a before 3b is retried by the outbox `payment.captured` handler and the every-minute `payments.fulfil_captured(order_ref)` sweep. The commitment movement has a unique idempotency key; physical stock stays on hand; no double decrement. A capture is never rolled back by inventory failure. Only dispatch (after packing) reduces `on_hand` and `committed`; delivery is zero-delta.

**Fulfilment:** shipment creation requires order paid and stock committed. `pack_shipment` calls `inventory.pack_order_lines` (zero-delta; unit `committed → packed`). `dispatch_shipment` calls `inventory.dispatch_order_lines` in the same transaction as handover (`on_hand −q`, `committed −q`; unit `packed → dispatched`; `inventory.dispatched`). `mark_delivered` calls `inventory.record_delivery` (zero-delta; unit `dispatched → delivered`) and updates fulfilment. Cancellation/refund before dispatch uses `release_commitment`; after dispatch only `customer_return` applies.

---

## 8. Final monetary and financial ledger design

- **Money:** non-negative integer Rial in every amount column, named with `_rial` suffix, with explicit `currency_code = 'IRR'`. No decimal, float, or generic "minor unit". Toman is display only: `1 Toman = 10 Rial`, applied by one shared formatter; non-multiple amounts show exact decimal Toman or Rial; prices and customer-facing amounts must be whole-Toman multiples (divisible by 10 Rial); accounting may hold exact integer-Rial fees. No silent conversion in catalog → cart → order snapshot → payment intent → provider request/verify → refund → journal → report/export. Provider boundary sends `currency: "IRR"` and integer Rial, stores exact `provider_amount`/`provider_currency`; IRT requires ODD-28 sandbox proof. ODD-17 and ODD-26 remain open.
- **Revenue recognition:** ODD-23 remains open. Capture posts clearing vs customer advance/liability by default; recognition uses `shipment.delivered` or `order.completed` (or `payment.captured` only if ODD-23 selects it). `order.delivered` is not canonical. Dispatch and delivery are inventory/fulfilment facts and do not decide revenue by themselves.
- **Inventory cost evidence:** ODD-24 and ODD-25 remain open. Day-one facts are captured: intake and movement `unit_cost_rial`/`cost_total_rial`, `cost_source`, supplier/invoice refs; `BreedingCost` direct/shared, category, amount Rial, allocation basis placeholder, evidence, batch/cycle refs; mortality quantity and copied cost evidence; batch association; historical price/cost snapshots; cost provenance. No valuation, COGS method, or allocation is computed before the decisions.
- **Journal model:** `JournalEntry` has no mutable status and no draft state in ledger tables; committed means complete and posted. `JournalLine` uses `debit_amount_rial`/`credit_amount_rial` with row-local one-side-positive CHECK. `UNIQUE (source_type, source_id, external_key)` gives idempotent posting. Deferred constraint triggers at COMMIT enforce at least two lines, balanced sums, positive total, shared currency, and entry-has-lines. BEFORE INSERT triggers on entry/line read `LedgerConfig` with `FOR SHARE`; `LedgerConfig` is single-row (`id = 1`) and immutable while entries exist. Reversal is a new linked entry with swapped lines and a partial unique index allowing one reversal; reversal of a reversal is rejected; original never changes. Runtime role has INSERT/SELECT only, USAGE on sequences, no UPDATE/DELETE, plus defense-in-depth triggers; migration role owns schema and is separate.
- **Settlement boundary:** `payments` owns provider `PaymentSettlement` facts, settlement import, and settlement reconciliation, and emits `settlement.recorded:<settlement_uuid>`. `accounting` consumes the event and owns the settlement journal posting (Dr cash/bank, Cr payment gateway clearing). `payments` never writes journal tables; `accounting` never edits provider settlement records.
- **Open policy gates:** ODD-23 (revenue), ODD-24 (valuation), ODD-25 (breeding/mortality allocation), ODD-26 (multi-currency), ODD-04 (tax), ODD-11 (retention). No policy invented.

---

## 9. Outbox/event ownership and idempotency

- **Owner:** `jobs` owns `OutboxEvent` (table `jobs_outbox_event`), `ProcessedEvent` (table `jobs_processed_event`), `DeadLetter`, `JobRun`, `WorkerHeartbeat`. Producers write only through `jobs.outbox.publish(...)` inside their own transaction.
- **Delivery:** at-least-once; no exactly-once claim; consumer dedupe on `(event_id, handler_name)` in the same transaction as the domain effect.
- **Schema version:** `schema_version` integer; additive optional fields do not bump it; breaking payload change uses a new event type or incremented version consumed side by side.
- **Retry/dead letter/replay:** exponential backoff with jitter, default max 8 attempts, then `dead_letter` plus alert; operator replay uses the same `event_id`; re-running one handler requires a separate audited admin action.
- **Ordering:** no global ordering guarantee; handlers compare aggregate current state or monotonic fields and use row/advisory locks where order matters.
- **Archival and retention:** processed outbox rows archive after default 30 days only after archive copy is recorded. Financial/stock `ProcessedEvent` rows are retained indefinitely. Durable domain keys include `payment.captured:<attempt_uuid>`, `order.paid:<order_uuid>`, `refund.completed:<refund_uuid>`, `settlement.recorded:<settlement_uuid>`, unique movement idempotency keys, and `JournalEntry (source_type, source_id, external_key)`. Replay after outbox archive remains a no-op; no 30-day-archive deletion can erase the only financial dedupe evidence.
- **PII:** payloads carry identifiers and minimal value snapshots; no secrets, card data, passwords, tokens, or private ledger data, and no unnecessary personal data.
- **Settlement ownership:** `payments` owns provider settlement facts and is the sole producer of `settlement.recorded`; `accounting` is the sole consumer/posting writer for that event. Event producers/consumers agree with module contracts and the section 5.4 catalogue (81 module-produced event names; 0 missing).

---

## 10. Private-ledger privilege matrix and threat boundary

| Process / role | Business DB `aip` | Private DB `aip_private` | Rule |
| --- | --- | --- | --- |
| `web` | `aip_app` (business read/write only) | `aip_private_app` (SELECT/INSERT/UPDATE on private tables only) | Only process that serves `/owner/ledger/`; private connection opened lazily only inside owner route/service |
| `worker` | `aip_worker` | **No credential, no connection alias** | No worker task reads/writes private ledger; no cross-database events |
| `scheduler` | `aip_scheduler` | **No credential** | Periodic jobs never touch private ledger |
| backup job | `aip_backup` | `aip_private_backup` | Separate restricted read-only credentials and independent encryption keys |
| migration step | `aip_migrate` | `aip_private_migrate` | Deploy-time only; not available to runtime containers |

- Access gate: owner flag + `private_ledger.access` capability + TOTP MFA + recent password re-authentication (15-minute window); middleware denies all non-owner accounts.
- No module imports `private_ledger`; `admin_console` only links to `/owner/ledger/`. Staff cannot access owner routes.
- Private records are excluded from assistant/RAG, reporting, public search, demo data, general exports, logs, and analytics; audit events contain no amounts.
- **Stage 1 residual risk (ODD-27 remains Open):** a full `web`-process compromise/RCE or host/deployment-shell compromise can read both DB credentials and expose Stage 1 private data. Worker/scheduler compromise cannot directly reach `aip_private`, but this is not complete process isolation. Stage 2 (separate owner-ledger process with independent credentials and network policy) is defined but not built. The owner must accept ODD-27 before private-ledger production use.

---

## 11. Mobile acceptance requirements and budgets

PRD-UX-04 is mandatory and first-class across PRODUCT_BASELINE, SYSTEM_ARCHITECTURE section 16.4, TRACEABILITY_MATRIX, and TEST_STRATEGY section 8. Mobile is purpose-designed with Hybrid Cinematic + Natural visual identity, not a reduced desktop layout.

**Coverage:** homepage; navigation (bottom bar, drawer, contextual actions); category discovery; search and filters (full-screen search, bottom sheets); product details and galleries (swipe plus buttons, full-screen viewer); purchase controls (sticky thumb-reachable bar, quantity stepper); cart; login/registration; checkout; payment result (success/confirming/failed/needs review, no false state); account and orders; order tracking; knowledge center; AI assistant; RTL/LTR; dark/light; touch targets; accessibility; visual regression; real-device checks.

**Viewports (CSS px):** 320, 360, 375, 390, 430, 768, 1024, 1280, 1440; reference devices 360×640 and 390×844; no unintended horizontal scroll except contained carousels/gallery.

**Named criteria:** MOB-01..MOB-16 in TEST_STRATEGY section 8.1a: navigation, category discovery, search, filtering, gallery, product purchase, cart, auth, checkout, payment result, order tracking, AI assistant, RTL/LTR, accessibility, performance, visual regression. Touch targets ≥ 44×44 CSS px with justified exceptions ≥ 24×24 listed in the frontend checklist; WCAG 2.2 AA practices; keyboard and screen-reader checks; both themes contrast; reduced motion; RTL/LTR logical properties and bidi isolation.

**Independent budgets:** Core Web Vitals mobile and desktop separately both target LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 (p75 field or lab). Separate mobile/desktop resource budgets in section 19.1: JS ≤ 60/80 KB, CSS ≤ 35/35 KB, hero ≤ 150/250 KB, in-content ≤ 100/150 KB, fonts ≤ 100/100 KB, requests ≤ 25/35, gallery first image ≤ 150/250 KB, third-party initial requests 0, TBT ≤ 200 ms, API/HTMX p95 ≤ 300 ms, storefront SSR p95 ≤ 400 ms, checkout POST p95 ≤ 800 ms, DB queries ≤ 15/30, outbox lag alert > 60 s. Mobile tests include Slow 4G/Fast 3G and constrained CPU/memory, never inferred from desktop.

**Real-device checks:** mandatory documented pass on at least one iPhone (iOS Safari) and one Android phone (Android Chrome) before public release; if unavailable, the release record states that and never claims real-device verification. No UI or test has been implemented or run in this mission.

---

## 12. Complete open-decision register and feature-specific blockers

All 28 decisions remain in `OPEN_DECISIONS.md`. **Only ODD-08 blocks Mission A1 start. ODD-23..ODD-28 do not block the technical Foundation mission A1.**

| ID | Topic | Status | Blocked feature/module (if open) |
| --- | --- | --- | --- |
| ODD-01 | Retail vs wholesale | Open | Catalog pricing detail (release) |
| ODD-02 | Shipping methods/coverage | Open | Shipping engine live config, checkout release |
| ODD-03 | DOA/compensation policy | Open | DOA compensation automation, refund-to-claim (Priority B; deferrable) |
| ODD-04 | Tax/charges | Open | Checkout totals, invoice, accounting tax postings (release) |
| ODD-05 | Auth/SMS provider | Open | Phone verification release; identity flows beyond email/password |
| ODD-06 | Media storage/CDN | Open | Production media config and performance sign-off (release); module uses abstraction |
| ODD-07 | VPS budget/specs | Open | Production provisioning (release); smaller host usable for dev/staging |
| ODD-08 | Django/Python/dependency versions | Open | **Mission A1 start** (recommendation exists; must be accepted) |
| ODD-09 | Scientific review/sources | Open | Reviewed knowledge/species publication (Priority B) |
| ODD-10 | AI conversation retention/deletion | Open | AI production release; configurable purge job ready |
| ODD-11 | Accounting retention | Open | Accounting archival tooling (Priority B/deferrable) |
| ODD-12 | Legal live-species rules | Open | Live-animal public release (release) |
| ODD-13 | License/media rights | Open | External contributions (deferrable) |
| ODD-14 | Private ledger reports | Open | Private ledger implementation (Priority B; isolation fixed) |
| ODD-15 | Demo/staging payment mode | Open | Payment test strategy detail; not blocking architecture |
| ODD-16 | Brand/domain | Open | Final public launch (release) |
| ODD-17 | Store currency display/confirmation | Open | Catalog pricing/payment formatter release; canonical Rial safe now |
| ODD-18 | BalePay capabilities | Open | BalePay adapter only; Zarinpal not blocked |
| ODD-19 | Missing-translation fallback | Open | English catalog publication (release); data model not blocked |
| ODD-20 | Email/notification provider | Open | Transactional email go-live (release); interface provider-neutral |
| ODD-21 | Search implementation | Open | Search quality acceptance; PostgreSQL FTS assumption A-06 |
| ODD-22 | Audit retention/access | Open | Audit export/UI policy (deferrable); writing starts with implementation |
| ODD-23 | Revenue recognition trigger/policy | Open | `accounting` revenue/COGS posting, `reporting` revenue/profitability, breeding profitability (A7); capture allowed |
| ODD-24 | Inventory valuation/COGS method | Open | `inventory` cost-layer calculation, `accounting` COGS/valuation, `reporting` stock value/margin (A7); cost facts stored day one |
| ODD-25 | Breeding cost/mortality allocation | Open | `breeding` profitability costing, `inventory` cost capitalization, `accounting` breeding/mortality postings (A7); facts stored day one |
| ODD-26 | Functional currency/multi-currency | Open | Foreign-currency postings and A7 accounting schema/reports; single-IRR boundary safe now |
| ODD-27 | Private ledger isolation stage/residual risk | Open | `private_ledger` production implementation/release (Priority B) until owner accepts Stage 1 residual risk; Stage 1 matrix and A1 not blocked |
| ODD-28 | Zarinpal IRT verify unit/auto-verify | Open | Zarinpal IRT configuration and auto-verify assumptions; Rial-only boundary safe now |

No business, legal, scientific, tax, or provider policy was invented.

---

## 13. Cross-document consistency matrix

| Topic | SYSTEM_ARCHITECTURE | ADR-010 | ADR-011 | ADR-012/013 | Baseline / traceability | Test / threat | Diagrams |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Dependency graph / ownership | authoritative 5.1 + exceptions | inventory no payments | payments→orders/inventory | accounting no import; settlement owners | PRD-ID-03, ACC-05 | INV-23/30/33 | 03 updated |
| Livestock/inventory identity | section 9.2 | pool/unit tracking_mode, animal_ref | — | — | PRD-INV-01/06 | INV-26 | 04 updated |
| Pool buckets and movement table | 9.2, 7.3 | sections 2, 4, 5 | hold/commit services | cost snapshots | PRD-INV-02/04/06 | INV-21/26/32 | 04 updated |
| PaymentAttempt single owner | 6.3, 9.5 | — | initiation section + state rows | — | PRD-PAY-05 | INV-30 | 05 updated |
| order.paid / capture vs commitment | 5.4, 6.3, 7.2, 9.5 | section 8 | step 3a/3b + tables | ADR-012 capture vs revenue | PRD-ORD-01/02, PAY-05, ACC-05 | INV-02/03/11/27/31 | 05 updated |
| Dispatch is stock exit | 9.2, 9.5, 9.6 | section 3, 8 | — | ADR-012 cost evidence | PRD-INV-02/03/04/06 | INV-21/26/32 | 04/05 updated |
| Lock order / no external call in lock | 7.5 | section 9 | authoritative lock table | — | PRD-PAY-05 | INV-23 | 05 updated |
| Money and ledger integrity | 8.1, 13.1 | — | amounts | ADR-012 full | PRD-ACC-06 | INV-12/13/29 | 04 updated |
| Settlement ownership | 5.4, 6.3, 6.6, 13.1 | — | payments owns facts | ADR-012 event map | PRD-ACC-05/06 | INV-33 | 04 updated |
| Outbox dedupe survives archive | 5.4, 7.4 | — | recovery/fulfil sweep | ADR-004 | PRD-REL-04 | INV-29 | 05 updated |
| Private-ledger privilege boundary | 13.2, 17 | — | — | ADR-013 | PRD-PRL-03 | INV-06/24, T-02/24/26/28 | — |
| Mobile PRD-UX-04 | 16.4, 19.1 | — | — | — | PRD-UX-04 | INV-25, MOB-01..16 | — |
| Open decisions ODD-23..28 | section 24 | — | ODD-28 | ODD-23/24/25/26/27 | traceability open items | — | — |

All listed rules were searched for stale conflicts in current (non-historical) documents; zero stale-term hits remain in current docs.

---

## 14. Validation commands actually executed and their real outputs

Commands run from repository root on 2026-12-16. Historical Mission A0.4 validator is preserved but superseded for current-state validation; it is not claimed to pass against A0.5 renamed concepts.

```text
$ python tools/validate_docs_a05.py
Baseline requirement IDs: 84 (unique 84)
Traceability rows: 84 (unique 84)
Open decisions: 28 (ODD-01..ODD-28)
ADR files: 21
Critical invariants: 33 (INV-01..INV-33)
Mermaid sources: 7
Dependency graph checks:
- inventory does not depend on payments: PASS
- payments calls inventory services: PASS
- shipping calls inventory services: PASS
- checkout->cart: PASS
- seo->cms: PASS
- cms->reviews: PASS
- assistant->seo: PASS
- assistant->aquariums: PASS
- promotions->catalog: PASS
- orders->catalog: PASS
- accounting does not import payments module: PASS
- admin_console never private_ledger: PASS
Inventory model checks:
Payment/order checks:
Financial checks:
Outbox/event checks:
Module-produced event names: 81; not in catalogue: 0
Private ledger checks:
Mobile checks:
Stale-term scan:
- stale event name: PASS
- stale sale movement: PASS
- stale sale commit wording: PASS
- stale availability rule: PASS
- stale settlement owner: PASS
- stale inventory->payments query: PASS
- stale outbox name: PASS
- stale payment entity name: PASS
- stale checkout attempt creator: PASS
Final report checks:
- required sections checked: 16 (plus section 5 stock equations checked by presence of section heading)

Structural errors: 0
Warnings: 0

A0.5 key checks:
- module dependency graph and ownership: PASS
- livestock/inventory identity and buckets: PASS
- stock equations/movement deltas: PASS
- payment/order/attempt ownership: PASS
- financial/settlement ownership: PASS
- outbox/event consistency: PASS
- private ledger boundary: PASS
- mobile acceptance and budgets: PASS
- final report completeness: PASS
A05_EXIT=0

$ python tools/validate_docs_a02.py
Baseline requirement IDs: 84 (unique 84)
Traceability matrix rows: 84 (unique 84)
Open decisions: 28 (ODD-01..ODD-28)
ADR files: 21
Critial invariants: 33 (INV-01..INV-33)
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
A02_EXIT=0
```

---

## 15. Mermaid validation and rendering limitations

- Seven Mermaid source files exist (`01-system-context`, `02-container-runtime`, `03-module-architecture`, `04-data-relationships`, `05-order-payment-workflow`, `06-deployment-topology`, `07-ai-rag-flow`).
- Validation performed: header check (`flowchart`, `sequenceDiagram`, `erDiagram`), balanced square brackets and parentheses, and stale-term scan. These are structural text checks only.
- **`mmdc` (Mermaid CLI) is not installed in this environment; no diagram was rendered to SVG/PNG or visually inspected.** Syntax beyond the structural checks, layout, and rendering behavior are unverified. Implementation/CI must render diagrams and fail on syntax errors before relying on them.

---

## 16. Remaining risks and ambiguities

1. **No runtime evidence.** No SQL/DDL trigger was compiled against PostgreSQL; trigger functions, deferred constraint behavior, CHECK constraints, migration grants, and lock-order concurrency were not executed. They must be verified by automated PostgreSQL tests during implementation (INV-01..INV-33).
2. **Mermaid rendering not checked.** Only structural text checks ran; `mmdc` unavailable.
3. **Provider contracts unverified.** Zarinpal IRT verify unit and auto-verify behavior remain ODD-28; BalePay capabilities remain ODD-18. Rial-only boundary is safe but live sandbox behavior is untested.
4. **Open business policies.** ODD-23 (revenue recognition), ODD-24 (valuation), ODD-25 (breeding cost allocation), ODD-26 (multi-currency), ODD-04 (tax), ODD-11 (retention), ODD-12 (legal live-species rules), and DOA policy ODD-03 remain open; affected Priority B/Priority A release features stay blocked. No policy was invented.
5. **Stage 1 private-ledger residual risk.** A full `web`-process or host compromise can expose private data. ODD-27 remains open until explicit owner acceptance; Stage 2 is not built.
6. **Dispatch/commitment operational complexity.** Committed stock stays in `on_hand`; operators must distinguish `reserved`, `committed`, `packed`, `dispatched`, `delivered`, and `returned`. UI and runbooks must expose these states clearly; stock counts must be tested at each transition.
7. **Cancellation after payment before dispatch.** `release_commitment` returns stock to available only after a recorded cancellation/refund decision; staged committed stock must first be reclassified back to `ready_for_sale`. This path requires explicit tests; partial dispatch combined with cancellation needs operator clarity.
8. **Reconciliation/archival assumptions.** Outbox archive after 30 days and permanent `ProcessedEvent` retention plus unique domain keys are design controls; purge tooling and replay tests are required in implementation.
9. **Mobile and performance claims.** No browser, real-device, accessibility, visual, or performance measurement was run; budgets are targets, not measured results.
10. **Search, email/SMS, media/CDN, VPS, brand, legal, and pricing details** remain open decisions and are isolated from Mission A1 where stated in section 12.

---

## 17. Final recommendation on architecture readiness

**Verdict: READY FOR INDEPENDENT APPROVAL.**

Ready for independent review: the authoritative dependency graph and ownership rules are explicit and acyclic; livestock/inventory identity prevents double counting; pool buckets and the full movement table make physical stock remain present through capture, commitment, and packing, with dispatch as the single physical stock-exit event; payment attempt creation has one owner; `order.paid` means financial receipt and agrees with step 3a capture; an unknown payment cannot cause unsafe independent retries; `NOK` and code 101 recovery are explicit; a confirmed capture survives inventory/worker failure; expiry cannot release a captured-but-uncommitted reservation without resolution; the ledger, integer-Rial representation, reversal/currency triggers, outbox dedupe retention, settlement ownership, private-ledger privilege matrix, and mobile acceptance matrix agree across the document set.

This verdict is for ChatGPT's independent architecture review and does not authorize implementation. The conditions for later milestones are listed in SYSTEM_ARCHITECTURE section 24. Mission A1 has not started. No application code, dependencies, commits, pushes, or deployments were made.
