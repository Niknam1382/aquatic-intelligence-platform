# ADR-012 — Business financial ledger, immutability, and accounting semantics

- **Status:** Proposed (revised in Mission A0.5: `payments` owns provider `PaymentSettlement` facts and emits `settlement.recorded`; `accounting` owns ledger postings derived from settlement facts; immutable journal and integer-Rial rules unchanged)
- **Date:** 2026-12-16
- **Verified on:** 2026-12-16 (PostgreSQL behavior described from documentation; no database or application was run)

## Context

Business accounting must be deterministic, auditable, and traceable. It covers revenue, expenses, COGS, inventory valuation, mortality and wastage, breeding costs, gateway fees, settlements, AP/AR, cash flow, reports, batch profitability, and capital tied up in inventory. No tax or regulatory rules are invented (ODD-04, ODD-11).

Mission A0.1 fixed the mutable `reversed` status, separated capture from revenue recognition, and introduced deferred balance enforcement. Mission A0.2 closes these remaining defects:

1. "A CHECK against the configured functional currency is applied at posting" is not implementable: a PostgreSQL row CHECK cannot read another table. The mechanism is corrected to a trigger plus a posting-service check.
2. Monetary units ("minor units", Rial/Toman) were inconsistent across documents. One canonical representation is defined here and in SYSTEM_ARCHITECTURE section 8.1.
3. The accounting event list used `order.delivered`, which is not a canonical event. Canonical event names and payload identity are defined.
4. Reversal rules, concurrent posting, runtime privileges, and committed-entry status needed exact detail.
5. Data that must be captured from day one for ODD-24/ODD-25 was not listed.
6. Mission A0.5 aligns the accounting model with the physical-stock model: dispatch is the physical stock exit and the delivery/recognition facts remain separate; provider settlement facts are owned by `payments`, not `accounting`.

## Decision

Use a **double-entry general ledger** inside the `accounting` module, with append-only journals.

### Journal model and immutability

- `Account` (code, name, type: asset, liability, equity, revenue, expense; parent hierarchy; currency; active flag). Initial chart of accounts is seeded as configurable data: payment gateway clearing, cash/bank, customer advances / unearned revenue (liability), accounts receivable, inventory (live animals, aquariums, equipment), accounts payable, owner's equity, sales revenue, sales returns/refunds (contra-revenue), cost of goods sold, gateway fees, mortality/wastage expense, breeding costs, operating expenses. Tax accounts may exist with zero activity until ODD-04 decides.
- `LedgerConfig` (single-row table enforced by `CHECK (id = 1)`): `functional_currency` (ISO 4217 code, initially `IRR`), `updated_at`, `updated_by`. A BEFORE UPDATE trigger rejects any change to `functional_currency` while any `JournalEntry` exists; the service exposes no edit path after first posting. The row is seed data, not a runtime-editable setting.
- `JournalEntry`: `id`, `entry_no` (sequence, unique), `accounting_date`, `posted_at`, `memo`, `source_type`, `source_id` (UUID string), `external_key`, `entry_type` in `{original, reversal}`, `reverses_entry_id` (nullable FK `JournalEntry`), `currency_code` (ISO 4217, initially `IRR`), `created_by`. There is **no mutable `status` field and no `reversed` status**.
  - `UNIQUE (source_type, source_id, external_key)` for idempotent posting.
  - `CHECK ((entry_type = 'original' AND reverses_entry_id IS NULL) OR (entry_type = 'reversal' AND reverses_entry_id IS NOT NULL))`.
  - Partial unique index on `reverses_entry_id WHERE reverses_entry_id IS NOT NULL`: at most one reversal per original entry.
  - **Committed means posted:** a row in `JournalEntry` exists only as a complete posted entry. There is no draft state in ledger tables. If drafts are ever needed, they live in a separate non-ledger table (`JournalDraft`, not part of the ledger, never visible in reports) and are converted into a complete entry by the posting service. No incomplete entry can be visible as posted.
- `JournalLine`: `id`, `entry_id` FK, `line_no`, `account_id` FK, `debit_amount_rial` (bigint), `credit_amount_rial` (bigint), `currency_code`, `batch_ref` (opaque UUID, nullable), `product_ref` (opaque UUID, nullable), `memo`.
  - Amounts are **non-negative integer Rial (IRR)** under the initial functional currency (section "Currency and denomination"; no "minor unit" wording for IRR).
  - `CHECK (debit_amount_rial >= 0 AND credit_amount_rial >= 0 AND ((debit_amount_rial > 0 AND credit_amount_rial = 0) OR (credit_amount_rial > 0 AND debit_amount_rial = 0)))`.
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
   - `SUM(debit_amount_rial) = SUM(credit_amount_rial)`;
   - `SUM(debit_amount_rial) > 0`;
   - every line has exactly one positive side (also a row-local CHECK);
   - every line has `currency_code = entry.currency_code`;
   - `entry.currency_code` equals `LedgerConfig.functional_currency`.
3. **Deferred constraint trigger on `JournalEntry`:** `CREATE CONSTRAINT TRIGGER accounting_journalentry_has_lines AFTER INSERT OR UPDATE ON accounting_journalentry DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION accounting_assert_entry_has_lines()`. At COMMIT it asserts the entry has lines. (An entry inserted without lines fails the commit.)
4. **Immediate BEFORE INSERT trigger for functional currency:** `accounting_assert_functional_currency` on `JournalEntry` and `JournalLine` reads `SELECT functional_currency FROM accounting_ledgerconfig WHERE id = 1 FOR SHARE` in the same transaction and raises `check_violation` when `NEW.currency_code` differs. This is implementable; there is no cross-table CHECK. `FOR SHARE` serializes the insert against a concurrent `LedgerConfig` update; the update itself is rejected while any journal entry exists, so the two operations cannot race. The posting service also validates the configured currency in memory so the user gets a clear domain error before insert.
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
- `payment.fee_recorded` — `payment.fee_recorded:<attempt_uuid>:<fee_ref>`; `settlement.recorded` — `settlement.recorded:<settlement_uuid>` (producer is `payments`, which owns provider `PaymentSettlement` facts and settlement import/reconciliation; `accounting` consumes the event and owns the ledger posting); `inventory.mortality_recorded` — `inventory.mortality_recorded:<movement_uuid>`; `breeding.cost_recorded` — `breeding.cost_recorded:<cost_uuid>`.

Why `shipment.delivered` (not `order.completed` alone): ODD-23 may recognize revenue on delivery, and deliveries can be partial. A per-shipment event with delivered line quantities supports per-shipment/line recognition, while `order.completed` supports an order-completion policy. The posting handler selects the event according to the ODD-23 policy; both are canonical and both carry idempotency keys. `order_line.delivered` is not a separate event; line detail is inside `shipment.delivered`.

### Accounting event map (capture is not revenue recognition)

Exact recognition policy is **not invented**; ODD-23 records the decision for the owner and accounting reviewer.

| Accounting event | Trigger (business fact) | Ledger effect (initial default, before ODD-23 policy) | Source event / key |
| --- | --- | --- | --- |
| Payment authorization | Provider authorization step (not a stored payment state; Zarinpal verify captures funds) | No journal entry; no `authorized` state stored | — |
| Payment capture or confirmed receipt | Verified provider capture | Dr payment gateway clearing (asset), Cr customer advances / unearned revenue (liability) | `payment.captured:<attempt_uuid>` |
| Customer advance / liability | Same as capture, or manual advance | Recognized as a liability, not revenue | capture key or `manual.advance:<uuid>` |
| Revenue recognition | Policy trigger decided in ODD-23 (`shipment.delivered`, `order.completed`, or `payment.captured`) | Dr customer advances / unearned revenue or accounts receivable, Cr sales revenue | `shipment.delivered:<shipment_uuid>` or `order.completed:<order_uuid>` per policy |
| Cost of goods sold | When revenue is recognized or goods are delivered, per ODD-23 and valuation method ODD-24 | Dr COGS, Cr inventory at recorded cost | Same delivery/completion key with a distinct `external_key` suffix `cogs` |
| Refund | Verified refund completion | Dr sales returns/refunds (contra-revenue) or customer advances as applicable, Cr cash/clearing; reverse related COGS/inventory when goods return | `refund.completed:<refund_uuid>` |
| Gateway fee | Fee known from verify response or settlement record | Dr gateway fee expense, Cr gateway clearing or cash | `payment.fee_recorded:<attempt_uuid>:<fee_ref>` |
| Settlement | Provider transfers funds to the business bank; `payments` records the `PaymentSettlement` fact and emits `settlement.recorded`; `accounting` consumes the event and posts the financial effect idempotently | Dr cash/bank, Cr payment gateway clearing | `settlement.recorded:<settlement_uuid>` |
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
| Historical price/cost snapshots | `OrderLine` price snapshot; `StockMovement.unit_cost_rial` on intake, commitment, dispatch, mortality, loss, and return movements; no recomputation from current catalog cost | `orders` / `inventory` | Historical reports use recorded values |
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
| Reconciliation mismatch | Daily job compares posted debits/credits, verified payment totals with cash/advance postings net of reversals, provider `PaymentSettlement` facts with settlement postings, stock movement value totals (including dispatch and lost counters) with inventory balances, and revenue recognition state with ODD-23 rule; mismatch opens `AccountingReconciliationIssue` and alerts; no automatic journal mutation |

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
- Capture, receipt, revenue recognition, COGS, fees, and settlements are distinct postings. Provider settlement facts belong to `payments`; settlement ledger postings belong to `accounting`.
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

- `accounting` owns all journal tables, accounts, expenses, supplier invoices, accounting reconciliation issues, period snapshots, and alerts; no other module writes them. `payments` owns provider `PaymentSettlement` facts, settlement import, and settlement reconciliation; `payments` is the only producer of `settlement.recorded`; `accounting` is the only writer of settlement journal postings.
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
