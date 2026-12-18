# Mission A0.4 — Final Architecture Approval Package

- **Repository:** `aquatic-intelligence-platform`
- **Date:** 2026-12-16
- **Status:** Architecture proposal for independent review. **Not approved. Mission A1 not started.**
- **Verdict:** **READY FOR INDEPENDENT APPROVAL** (this means ready to be reviewed, not already approved)
- **Source of truth:** the current working-tree files. This package summarizes and points to the corrected documents; it does not replace them.
- **Related:** [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md), [PRODUCT_BASELINE.md](../product/PRODUCT_BASELINE.md), [ADR_INDEX.md](../architecture/ADR_INDEX.md), [OPEN_DECISIONS.md](../architecture/OPEN_DECISIONS.md), [TRACEABILITY_MATRIX.md](../architecture/TRACEABILITY_MATRIX.md), [THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [TEST_STRATEGY.md](../architecture/TEST_STRATEGY.md)

Only independent approval by ChatGPT authorizes Mission A1. No application code, dependencies, migrations, commits, or pushes were made for this package.

---

## 1. Repository verification

| Item | Verified value |
| --- | --- |
| Active path | `D:/GitHub Desktop/aquatic-intelligence-platform` |
| Repository | `aquatic-intelligence-platform` |
| Branch | `main` |
| HEAD commit | `9f685435b9915d6788eb852b43fe45023f438ab1` |
| Remote | `origin` → `https://github.com/Niknam1382/aquatic-intelligence-platform.git` (fetch/push) |
| Git status (`git status --porcelain=v1`) | ` M README.md`, `?? .gitignore`, `?? docs/`, `?? tools/` |
| Application code | **None.** No `manage.py`, `package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, or Compose file exists. |
| Mission A1 started | **No.** No Django project, app, model, migration, API, template, adapter, or infrastructure exists. |
| Smart Business | Not inspected or modified. |
| Commits / pushes | None made. |

---

## 2. Final module architecture

### 2.1 Layers and authority

- **Direction:** higher layer → lower layer only, **L5 → L0**. Same-layer imports are forbidden unless listed in the exception table.
- **L0 shared kernel:** `core`; `audit`, `jobs`, `observability`, `media` are L0 infrastructure.
- **31 modules** in 6 layers.
- **Authoritative source:** `SYSTEM_ARCHITECTURE.md` section 5.1 plus the same-layer exception table. Section 6 module entries and diagram 03 use the same graph.
- **Cycle rule:** the graph is acyclic; import-linter enforces layers, per-module allowed edges, and cycles in CI.

### 2.2 All 31 modules

| Module | Layer | Data owner (owns) | Allowed dependencies |
| --- | --- | --- | --- |
| core | L0 | PlatformSetting, FeatureFlag | — |
| audit | L0 | AuditEvent | core |
| jobs | L0 | OutboxEvent, ProcessedEvent, JobRun, DeadLetter, WorkerHeartbeat | core |
| observability | L0 | no tables | core |
| media | L0 | MediaAsset, MediaVariant, MediaUsage | core, audit |
| identity | L1 | User, Role, UserRole, MFADevice, RecoveryCode, LoginAttempt | core, audit, jobs |
| customers | L1 | CustomerProfile, Address | core, audit, identity, media |
| catalog | L2 | Category, Product, attributes, ProductImage, RelatedProduct | core, audit, jobs, media, identity |
| inventory | L2 | InventoryItem, StockPool, StockUnit, StockMovement, StockReservationGroup, StockReservation, StockReconciliation, InventoryShortfall | core, audit, jobs, catalog (product UUID), identity |
| orders | L2 | Order, OrderLine, OrderStatusHistory, OrderNote | core, audit, jobs, catalog, identity |
| payments | L2 | PaymentProvider, PaymentIntent, PaymentAttempt, Refund, PaymentReconciliationIssue, ProviderCallbackLog | core, audit, jobs, identity, orders (service), inventory (hold/commit/release services) |
| promotions | L2 | DiscountRule, Coupon, CouponRedemption, Campaign | core, audit, catalog, identity |
| shipping | L2 | ProductShippingClass, ProductShippingAssignment, ShippingMethod/Zone/Rule/MatrixEntry, Shipment, ShipmentItem | core, audit, jobs, media, catalog, orders (status query), customers (address) |
| livestock | L2 | LivestockBatch, IndividualAnimal, HealthObservation, HoldingParameterLog, PassportPublication | core, audit, media, inventory (service/query), catalog (refs), species (read) |
| breeding | L2 | Colony, ParentLink, BreedingCycle, BreedingBatch, SourceRecord, PopulationEstimate, BreedingCost, WaterParameterLog, MortalityRecord | core, audit, inventory (intake/reclassify service), species (read), identity |
| species | L2 | SpeciesProfile, ranges, references, warnings | core, audit, media |
| knowledge | L2 | KnowledgeDomain, KnowledgeArticle, translations, revisions, sources, ReviewRecord | core, audit, media, species (read) |
| cart | L3 | Cart, CartLine | core, catalog (read), inventory (availability query) |
| checkout | L3 | CheckoutSession | cart, catalog, inventory, promotions, shipping, orders, payments, customers, core, audit |
| reviews | L3 | Review, ReviewModerationLog, Wishlist, WishlistItem | core, audit, catalog, orders (purchase check), media, identity |
| cms | L3 | Page, translations, PageBlock, BlockTypeConfig, Menu | core, audit, media, catalog, knowledge, species, reviews (read) |
| seo | L3 | SeoMetadata, SeoRedirect, SitemapSnapshot, SeoAuditFinding, LinkCheckResult, SearchConsole*, SeoSuggestion, SeoIssue | core, audit, media, jobs, catalog, knowledge, cms, species (read via queries) |
| notifications | L3 | NotificationTemplate, NotificationLog, SubscriptionPreference | core, jobs, customers (contact query) |
| support | L3 | SupportTicket, TicketMessage, DoaClaim, DoaEvidence, ClaimDecision | core, audit, orders, shipping, inventory (loss service), media, customers |
| compatibility | L3 | RuleSet, CompatibilityRule, RuleSource, CompatibilityEvaluation | core, audit, species |
| aquariums | L3 | AquariumProfile, items, parameter log, plan snapshots | core, audit, species, compatibility (service), customers, catalog |
| assistant | L3 | AIProviderConfig, Conversation, Message, GuestConversation, UsageRecord, KnowledgeChunk, AssistantFeedback, CircuitBreakerState | core, audit, jobs, media, catalog, species, knowledge, seo (read), orders (own), aquariums (own), customers |
| accounting | L4 | Account, LedgerConfig, JournalEntry, JournalLine, Expense, SupplierInvoice, PaymentSettlement, AccountingReconciliationIssue, PeriodSnapshot, AlertRule, Alert | core, audit, jobs, catalog; commerce facts via events/read refs |
| reporting | L4 | ReportSnapshot, SavedReport, DashboardWidgetConfig | core, audit, accounting, orders, payments, inventory, shipping, breeding, catalog |
| private_ledger | L4 | PersonalAccount, PersonalTransaction, Holding, Liability, Valuation, PrivateReportSnapshot, PrivateAttachment (separate database `aip_private`) | core, audit, identity (owner check only) |
| admin_console | L5 | AdminPreference only | all business modules via services/queries; **never private_ledger** (plain link only) |

### 2.3 Same-layer exceptions (all, acyclic)

| Layer | Edge | Justification | No reverse edge |
| --- | --- | --- | --- |
| L0 | media → audit | media writes audit records | audit imports only core |
| L2 | inventory → catalog | validate product UUID at service boundary | catalog does not import inventory |
| L2 | promotions → catalog | read eligibility for discounts | catalog does not import promotions |
| L2 | shipping → catalog | read product references/state | catalog does not import shipping |
| L2 | shipping → orders | read order status through queries | orders does not import shipping |
| L2 | payments → orders | call `mark_paid` / `mark_refunded` | orders does not import payments |
| L2 | payments → inventory | call reservation hold/commit/release services | inventory never imports or reads payments |
| L2 | livestock → inventory | intake/readiness service calls | inventory does not import livestock |
| L2 | livestock → catalog | product references | catalog does not import livestock |
| L2 | livestock → species | read species profile | species imports no L2 module |
| L2 | breeding → inventory | intake/reclassify service calls | inventory does not import breeding |
| L2 | breeding → species | read species profile | species imports no L2 module |
| L2 | knowledge → species | read species profile | species imports no L2 module |
| L2 | orders → catalog | read product snapshot at creation | catalog does not import orders |
| L3 | checkout → cart | orchestrate cart read/clear | cart imports no L3 module |
| L3 | seo → cms | read page slugs/titles; approval-gated updates | cms does not import seo |
| L3 | cms → reviews | read approved review blocks | reviews does not import cms |
| L3 | assistant → seo | read public URLs/metadata for citations | seo does not import assistant |
| L3 | assistant → aquariums | read requesting user's own profiles | aquariums does not import assistant |
| L3 | aquariums → compatibility | call `evaluate(input)` with plain values | compatibility imports only core, audit, species |

**Resolved mandatory edges:**

- `checkout → cart`: **permitted** as an explicit L3 exception.
- `seo → cms`: **permitted** as an explicit L3 exception; `cms → reviews` is also explicit, so the chain `seo → cms → reviews` is acyclic.
- `assistant → seo`: **permitted** read-only L3 exception.
- `assistant → aquariums`: **permitted** read-only own-user L3 exception.
- `promotions → catalog`: **permitted** L2 exception, now listed explicitly.
- `inventory → payments`: **prohibited and removed.** Inventory holds local fields `payment_hold_reason`/`payment_hold_until`. Payments calls `inventory.services.protect_reservation(order_ref)`, `mark_captured(order_ref)`, `release_reservation(order_ref, reason)`, and `commit_reservation(order_ref)`. Expiry reads only local holds. This keeps the graph acyclic and gives inventory no payment dependency.
- `private_ledger → admin_console`: **prohibited.** No module imports `private_ledger`; its URLs are mounted from its own app and `admin_console` renders only a plain link to `/owner/ledger/`.

### 2.4 Layer diagram consistency

`03-module-architecture.mmd` now states the authoritative graph reference and lists every same-layer exception in comments. It uses only layer-level arrows (L5→L4, L5→L3, L4→L3, L4→L2, L3→L2, L3→L1, L2→L1, and each layer→L0), which are compatible with all allowed module edges and show no cycle.

---

## 3. Critical data models

### 3.1 Catalog and attributes (ADR-009)

- `Product` internal bigint `id`; UUID `public_id` is the only cross-module identifier. Commercial fields are first-class: `sku` (unique), `price_amount_rial`, `sale_price_amount_rial`, `currency_code = 'IRR'`, `sale_status` (draft/active/archived), `product_type_id`, `category_id`, opaque `primary_species_ref` UUID (no FK).
- `AttributeDefinition`: `UNIQUE (product_type_id, key)`, `UNIQUE (id, data_type)`, `UNIQUE (id, product_type_id)`.
- `AttributeOption`: `UNIQUE (definition_id, slug)`, `UNIQUE (definition_id, id)`.
- `ProductAttributeValue`: copied `data_type` and `product_type_id`; `UNIQUE (id, definition_id)`, `UNIQUE (product_id, definition_id)`; composite FKs:
  - `(definition_id, data_type) → AttributeDefinition(id, data_type)` ON UPDATE/DELETE RESTRICT
  - `(definition_id, product_type_id) → AttributeDefinition(id, product_type_id)` RESTRICT
  - `(product_id, product_type_id) → Product(id, product_type_id)` RESTRICT
  - `(definition_id, option_id) → AttributeOption(definition_id, id)` RESTRICT
  - row-local CHECK permits exactly one typed column matching copied `data_type`, or `option_id` for choice, and no scalar/option for multi-choice.
- `ProductAttributeChoice`: `(value_id, definition_id) → ProductAttributeValue(id, definition_id)` (valid because of `UNIQUE (id, definition_id)`); `(definition_id, option_id) → AttributeOption(definition_id, id)`; `UNIQUE (value_id, option_id)`; trigger `catalog_assert_multi_choice_parent` is the single authoritative parent-type guard.
- Service rules (not DB constraints): range bounds and required-at-publish.

### 3.2 Livestock, breeding, and inventory identity

| Entity | Owner | Identity | Stock quantity? | Link |
| --- | --- | --- | --- | --- |
| `LivestockBatch` | livestock | UUID `public_id` | No | biological/intake group |
| `IndividualAnimal` | livestock | UUID `public_id` (only animal identity) | No | one-to-one with `StockUnit` |
| `BreedingBatch` | breeding | UUID `public_id` | No (population estimate is biological) | one-to-many with `StockPool` via opaque `batch_ref` |
| `InventoryItem` | inventory | bigint `id`; `product_id` UUID; immutable `tracking_mode` (`pool` or `unit`) | Yes | one active item per product |
| `StockPool` | inventory | bigint `id`; `batch_ref` UUID opaque | `on_hand`, `reserved` | pool-mode items only; one row per readiness class per batch |
| `StockUnit` | inventory | bigint `id`; unique opaque `animal_ref` UUID | state only | unit-mode items only; one unit per `IndividualAnimal` |

Rules:

- **One identity source:** livestock owns animal identity/biology/passport; inventory owns current stock state/availability. No duplicate state in either module.
- **Unique Betta connection:** `livestock.services.register_animal` creates `IndividualAnimal` then calls `inventory.services.intake_unit(product_id, animal_ref, ...)` once with idempotency key on `animal_ref`. Retry returns the existing `StockUnit`. `StockUnit` has no separate public code.
- **Shrimp breeding batch:** `breeding.services.mark_sale_ready(batch_id, quantities_by_readiness_class)` calls `inventory.services.intake_pools(product_id, batch_ref, initial_pools, idempotency_key='breeding-intake:<batch_uuid>')`. Inventory creates one `StockPool` per readiness class with the same `batch_ref` and returns the pool ID set. Later changes use `reclassify`, never a second intake.
- **No double count:** immutable `tracking_mode` plus a database trigger guard: a pool-mode item cannot have `StockUnit` rows; a unit-mode item cannot have `StockPool` rows.
- **Physical total:** `SUM(on_hand over pool-mode pools) + COUNT(present units of unit-mode items)`.
- **Saleable total:** `SUM(available over ready_for_sale pools) + COUNT(units with state='available')`.

### 3.3 Inventory constraints and equations

- `StockPool`: `CHECK (on_hand >= 0)`, `CHECK (reserved >= 0)`, `CHECK (reserved <= on_hand)`, `CHECK (reserved = 0 OR readiness_class IN ('ready_for_sale','ready_for_shipping'))`. `ready_for_shipping` holds only fulfilment reservations and is never cart-saleable.
- `StockUnit`: one exclusive `state` in `{quarantined, acclimating, unavailable, damaged, available, reserved, sold, lost}`; `shipping_ready_at` nullable.
- `available(pool) = on_hand - reserved` **only** when `readiness_class = 'ready_for_sale'`; otherwise 0.
- `lost_total = SUM(quantity)` over `mortality`, `loss`, `reconciliation_loss` — historical counter, never a bucket.
- `StockReservationGroup`: `submission_key` UUID UNIQUE, `order_ref` opaque UUID, `status` (`active`, `committed`, `released`, `expired`), `expires_at`, `expiry_deferred_until`, `payment_hold_until`, `payment_hold_reason` (`NULL`, `unresolved_attempt`, `captured_awaiting_commit`).
- `StockReservation`: `UNIQUE (group_id, order_line_ref, pool_id)` and `UNIQUE (group_id, order_line_ref, unit_id)`; CHECK exactly one of pool/unit; unit quantity = 1; partial unique index for one active reservation per line and pool/unit.
- Movement kinds: `intake`, `reservation`, `reservation_release`, `reservation_expire`, `sale`, `mortality`, `loss`, `reclassify`, `reconciliation_gain`, `reconciliation_loss`, `manual_adjustment`, `customer_return`, `supplier_return`; `UNIQUE idempotency_key`.
- `reclassify` writes two movement rows sharing a transfer UUID and one idempotency pair; available stock moves with `reserved_delta = 0`; reserved staging to `ready_for_shipping` moves `on_hand` and `reserved` by the same quantity. Sum is zero per item.
- Customer return: new `customer_return` movement into a quarantine/new pool; original sale unchanged. Supplier return: reduces `on_hand`, not counted as loss.
- Database CHECKs are the final guard; a daily reconciliation job checks equations.

### 3.4 Orders and payments

- `Order`: UUID `public_id`; `financial_status` (`unpaid`, `paid`, `partially_refunded`, `refunded`), `fulfilment_status` (`unfulfilled`, `processing`, `partially_shipped`, `shipped`, `delivered`, `completed`), `stock_status` (`reserved`, `committed`, `needs_stock_resolution`, `shortfall_resolved`, `released`). `OrderLine` freezes product name, SKU, unit price in integer Rial + `currency_code = 'IRR'`, discount share, quantity, shipping class.
- `PaymentIntent`: UUID `public_id`, `order_ref` opaque UUID, `amount_rial`, `currency_code = 'IRR'`, unique `idempotency_key`, status (`created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `unresolved`, `captured`, `failed`, `expired`, `cancelled`).
- `PaymentAttempt`: `intent` FK, `attempt_no` with `UNIQUE (intent, attempt_no)`, unique `idempotency_key`, `provider_reference` with `UNIQUE (provider, provider_reference)` where not null, `provider_amount`/`provider_currency` (exact sent values), `provider_order_id` (our UUID), `amount_rial`, `currency_code`, status (`initiated`, `redirected`, `verification_pending`, `unknown`, `captured`, `failed`, `expired`, `amount_mismatch`, `reversed`), `verification_claimed_at`, `verification_claim_token`.
- `Refund`: attempt FK, `amount_rial`, `currency_code`, reason, status, provider reference, unique idempotency key. Cumulative refunds cannot exceed captured amount.
- `PaymentReconciliationIssue`: status (`open`, `investigating`, `resolved_not_paid`, `resolved_captured`, `resolved_refunded`, `closed`).
- **State meaning:** `captured` means the provider confirmed the payment (verify code 100 or correlated 101). `authorized` is not a stored state; Zarinpal verify captures funds, so no separate authorization hold exists. `verified` is a verification result, not a stored state.
- **Unresolved attempts:** `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`. None of these allows a new independent attempt. `amount_mismatch` is not terminal.

### 3.5 Accounting

- `LedgerConfig` single row (`CHECK (id = 1)`), `functional_currency` (initially `IRR`), immutable while any `JournalEntry` exists (BEFORE UPDATE trigger).
- `JournalEntry`: `entry_no` unique, `accounting_date`, `posted_at`, `memo`, `source_type`, `source_id`, `external_key`, `entry_type` (`original`, `reversal`), `reverses_entry_id` nullable FK, `currency_code`, `created_by`. `UNIQUE (source_type, source_id, external_key)`; CHECK entry_type/reversal pairing; partial unique index one reversal per original. **No status column, no draft row, no update/delete path.**
- `JournalLine`: `entry_id` FK, `line_no` with `UNIQUE (entry_id, line_no)`, `account_id`, `debit_amount_rial`, `credit_amount_rial`, `currency_code`, optional opaque `batch_ref`/`product_ref`, `memo`; CHECK non-negative and exactly one side positive.
- Deferred constraint triggers at COMMIT: at least two lines, `SUM(debit_amount_rial) = SUM(credit_amount_rial)`, total debit > 0, one positive side per line, all lines share entry currency, entry currency equals `LedgerConfig.functional_currency`, entry has lines. BEFORE INSERT currency trigger reads `LedgerConfig` with `FOR SHARE`.
- Reversal: new entry with swapped lines and `reverses_entry_id`; original unchanged; reversal of a reversal rejected; deferred trigger checks line multiset equality.
- Runtime role has INSERT/SELECT only on journal tables (`USAGE` on sequences); UPDATE/DELETE triggers as defense in depth. Migration role is not used by runtime.

---

## 4. Critical workflows

### 4.1 Customer checkout

1. Authenticated user submits cart, address, shipping method, and submission key.
2. One short transaction: validate user/address; re-price from catalog/promotions/shipping; check `ready_for_sale` availability; reserve whole cart (group + rows under global lock order); compute package plan; apply promotion with row lock; create order (`financial_status = unpaid`, `stock_status = reserved`) with line snapshots; create payment intent + first attempt (`initiated`); write `payment.initiated` and outbox events; commit. No provider call runs inside this transaction.
3. Server calls `payments` initiation after commit.

### 4.2 Inventory reservation

- Only `ready_for_sale` pools and `state = 'available'` units can be reserved.
- One `StockReservationGroup` per submission (`submission_key` UNIQUE), allocation rows per `(order_line_ref, pool/unit)`. A line can span pools in ascending pool ID order.
- Locks follow global order: PaymentIntent → PaymentAttempt → Order → OrderLine → Coupon → StockReservationGroup → StockReservation → StockPool/StockUnit (ordered by `inventory_item_id`, then pool/unit id).
- Retry with same submission key returns the existing group and allocations, never re-plans. Whole-cart atomicity: all lines or none. Released/expired groups are never reactivated.

### 4.3 Payment initiation

1. Lock intent/attempt; check provider enabled, intent not `captured`, no unresolved attempt; insert attempt `initiated`; set intent `initiation_pending`; call `inventory.services.protect_reservation(order_ref)` to set bounded hold (`payment_hold_reason = unresolved_attempt`, `payment_hold_until = min(expires_at + 30 min, created_at + 60 min)`); commit.
2. Provider `create_payment` runs outside any transaction/lock with 3 s connect, 8 s read, 15 s total deadline; send `currency: "IRR"` and integer Rial, store `provider_amount`/`provider_currency`.
3. Provider accepts: short transaction stores authority, attempt `redirected`, intent `awaiting_payment`; redirect customer.
4. Provider explicitly rejects: short transaction sets attempt `failed`, emits `payment.failed`; retry is allowed if no unresolved attempt remains.
5. No automatic request-path retry exists.

### 4.4 Provider timeout or ambiguous response

- Timeout, connection reset, 5xx, or unreadable response: short transaction sets attempt `unknown` (not `failed`), keeps `provider_order_id`, intent `unresolved`, emits `payment.unknown`, queues reconciliation. If no authority was stored, the attempt is authority-less `unknown`; it still blocks retry.
- Result page shows "payment status is being confirmed"; retry is disabled.
- Reconciliation runs every minute; escalation opens at 10 minutes (15 for stuck verification). Operator resolves only with recorded provider evidence. No automatic second session is created.

### 4.5 Callback verification (OK or NOK)

1. Short transaction: correlate `Authority` to a stored attempt; lock PaymentIntent then PaymentAttempt; claim verification with unique `verification_claim_token`; commit. `Status OK` and `Status NOK` are triggers only, never proof.
2. Server-to-server verify/inquiry runs outside any transaction/lock with timeouts.
3. `NOK`: verified not-paid result sets `failed`; late contradictory success is accepted only with authority/amount/state correlation and opens a reconciliation issue; timeout stays `unknown`.
4. `101` (already verified): accepted only with matching authority, expected amount/currency, and local state `verification_pending` or `captured`; otherwise a reconciliation issue, never paid.
5. Duplicate/concurrent callbacks return stored state and make no new effect.

### 4.6 Verified capture (step 3a)

One short transaction:

- Lock PaymentIntent then PaymentAttempt; verify claim token.
- Check authority, amount, currency; store `ref_id` and fee if present.
- Set attempt `captured`, intent `captured`.
- Call `inventory.services.mark_captured(order_ref)` → sets `payment_hold_reason = captured_awaiting_commit` on the active reservation group (no stock quantity change; returns `missing` without error if no group).
- Write `payment.captured` to outbox with key `payment.captured:<attempt_uuid>`; commit.

This transaction has no stock-quantity dependency. A provider capture is an external fact and is never erased by an inventory error.

### 4.7 Inventory commitment (step 3b)

One short transaction after 3a:

- Lock Order → StockReservationGroup → StockReservation → StockPool/StockUnit.
- Call `inventory.commit_reservation(order_ref)` and `orders.mark_paid(order_id, payment_ref, stock_outcome)`.
- Group active or captured-held and stock available: write `sale` movement (reduce `on_hand` and `reserved`; unit `sold`), group `committed`, order `stock_status = committed`, `financial_status = paid`, emit `order.paid`; commit.
- Shipment packing later uses staged `ready_for_shipping` pool stock or a unit with `shipping_ready_at`.

### 4.8 Shortfall

- Reservation expired/released or stock unavailable in 3b: no stock goes negative. Record `InventoryShortfall` and reconciliation issue; set order `financial_status = paid`, `stock_status = needs_stock_resolution`; emit `order.paid` and `order.needs_stock_resolution`; alert owner; keep attempt/intent `captured`.
- Resolution is explicit operator action: refund through `payments` refund lifecycle, or reallocation after a fresh availability check (`inventory.services.reserve_existing_order`). Never automatic oversell.

### 4.9 Reservation expiration

- Default TTL 20 minutes; grace 30 minutes; max hold 60 minutes from group creation (all configurable).
- Expiry job locks due active groups with `FOR UPDATE SKIP LOCKED`; a group expires only when `status = active`, `expires_at <= now()`, `payment_hold_reason` is `NULL`/`unresolved_attempt`, and `payment_hold_until` is `NULL` or passed.
- A group with `captured_awaiting_commit` never expires. Expiry releases the whole group in one transaction (`reservation_expire` movements), marks group/rows `expired`, emits `inventory.reservation_expired`; it never reads or locks payment rows.
- Released/expired groups never reactivate. A late captured payment with an expired group ends in `needs_stock_resolution` (4.8) and is a recorded financial fact.

### 4.10 Refund and reconciliation

- Refund: `payments` creates a `Refund` row (amount ≤ captured, explicit `IRR`, unique key), calls provider refund only where `capabilities().supports_refund` is true, records result; full/partial refund completion emits `refund.completed`; accounting posts a new entry; orders updates `financial_status` via `mark_refunded` and emits `order.refunded_partial`/`order.refunded_full`. Capture fact is never edited.
- Reconciliation: every minute processes `unknown`, `amount_mismatch`, stale `verification_pending`, and `captured` intents whose order has no committed/shortfall state. Each resolution is idempotent and audited. Daily accounting reconciliation compares posted totals with payment/stock facts; mismatch opens `AccountingReconciliationIssue`.
- **Worker crash between 3a and 3b:** outbox `payment.captured` handler and `payments.fulfil_captured(order_ref)` sweep retry step 3b; unique sale-movement key prevents double decrement; capture is never lost.

---

## 5. Financial integrity

- **Money representation:** every money column stores a non-negative integer count of Rial and ends in `_rial` (`price_amount_rial`, `sale_price_amount_rial`, `amount_rial`, `unit_cost_rial`, `cost_total_rial`, `debit_amount_rial`, `credit_amount_rial`). Every amount-bearing table has `currency_code CHAR(3) NOT NULL`, value `IRR`. No floats, no decimal money, no "minor unit" wording for IRR.
- **Toman display:** 1 Toman = 10 Rial, exact division by one shared formatter; non-multiple-of-10 amounts show exact Rial or one decimal Toman, never silent rounding. Customer prices must be whole Toman (multiple of 10 Rial). ODD-17 remains open for owner confirmation; the canonical boundary is the only enabled configuration.
- **Functional currency:** single row `LedgerConfig` (`id = 1`), `functional_currency = 'IRR'` copied to every entry and line. BEFORE INSERT trigger reads config with `FOR SHARE`; config functional currency is immutable while entries exist. Foreign-currency postings rejected until ODD-26.
- **Price snapshots:** cart/checkout read current prices; order lines copy price, currency, discount share, tax fields (even zero), and shipping class snapshot; later catalog changes never alter orders.
- **Provider amounts:** adapter sends `currency: "IRR"` and integer Rial; stores exact `provider_amount`/`provider_currency`; enabling IRT requires ODD-28 sandbox proof. Refund amount ≤ captured amount, explicit `IRR`.
- **Journal posting:** only posting service inserts; entry + all lines one transaction; runtime role INSERT/SELECT only; deferred triggers enforce completeness and balance at COMMIT; committed entry is always complete and posted; no draft status.
- **Reversal:** new linked entry with swapped lines; original immutable; one reversal per original; reversal cannot be reversed; deferred trigger checks line multiset equality. Reversal is never an editable version of the original.
- **Accounting event flow:**
  - `payment.captured` → Dr gateway clearing / Cr customer advances (liability) by default; no revenue yet.
  - `shipment.delivered` or `order.completed` → revenue and COGS per ODD-23/ODD-24 policy (not invented).
  - `refund.completed` → contra-revenue/advance vs cash/clearing; COGS/inventory return per policy.
  - `payment.fee_recorded` → gateway fee expense (producer `payments`).
  - `settlement.recorded` → Dr cash/bank, Cr gateway clearing (producer `accounting`, owner of `PaymentSettlement`).
  - `inventory.mortality_recorded`, `breeding.cost_recorded` → per ODD-24/ODD-25 policy.
  - `doa.claim.decided` → consumed by accounting per owner policy.
  - `order.delivered` is not a canonical event.
- **Capture vs revenue:** capture is a verified receipt fact; revenue recognition is a separate policy trigger. Accounting posting is outbox-driven, eventually consistent, monitored, and checked by daily reconciliation.
- **Idempotency:** journal `UNIQUE (source_type, source_id, external_key)`; movement idempotency key; `ProcessedEvent` financial rows retained indefinitely; outbox archive retains `event_id`.

---

## 6. Private ledger security

### 6.1 Process credential matrix (Stage 1 — current design)

| Process | Business DB `aip` | Private DB `aip_private` | Notes |
| --- | --- | --- | --- |
| `web` | `aip_app` (business tables) | `aip_private_app` (SELECT/INSERT/UPDATE on private tables) | Only process that serves `/owner/ledger/`; private connection opened lazily inside owner route/service |
| `worker` | `aip_worker` | **No credential, no connection alias** | No worker task touches private data |
| `scheduler` | `aip_scheduler` | **No credential** | Periodic jobs are business-only |
| backup | `aip_backup` read-only | `aip_private_backup` read-only | Separate credentials and separate encryption keys |
| migrate | `aip_migrate` DDL | `aip_private_migrate` DDL | Deploy step only; not in runtime containers |

### 6.2 Access boundaries

- Separate database `aip_private`, separate role, separate Django alias `private_ledger`; database router sends only `private_ledger` models there; no cross-database FK.
- Module isolation: **no module imports `private_ledger`**; URLs mounted from its own app; `admin_console` shows only a link for the owner.
- Gate: authenticated owner flag + `private_ledger.access` capability (owner role only) + TOTP MFA + password re-authentication valid for 15 minutes.
- Excluded from AI retrieval/tools, reporting, search, exports from business modules, staff roles, demo data/fixtures, and public APIs.
- Access events audited without amounts. Private backup uses a different encryption key.

### 6.3 Residual risks (must remain explicit)

- **Stage 1 accepted residual risk (ODD-27, open):** a fully compromised `web` process (RCE) or host/deployment shell holds both credentials and can reach `aip_private`. `worker`/`scheduler` compromise is limited to the business database in Stage 1.
- **Stage 2 (not built):** separate owner-ledger process with independent credentials and network boundary. Built only if ODD-27 selects it.
- **ODD-27 remains open** until the owner records acceptance of Stage 1 residual risk or chooses Stage 2. Private ledger production use is blocked until then; Mission A1 is not blocked.

---

## 7. Mobile UX acceptance

PRD-UX-04 is mandatory in PRODUCT_BASELINE, SYSTEM_ARCHITECTURE section 16.4, TRACEABILITY_MATRIX, and TEST_STRATEGY section 8. Mobile is a first-class surface, not a resized desktop page.

### 7.1 Information architecture and interaction requirements

- **Navigation:** bottom navigation for Home, Categories, Search, Cart, Account; drawer for secondary/account links; full-screen search; bottom sheets for filters/sort; sticky purchase controls; full-screen gallery; contextual action bars.
- **Flows:** home, category discovery (five initial categories reachable in at most two taps), search, product filtering, product details/gallery, cart, login/registration, checkout, payment result, order tracking, knowledge center, AI assistant.
- **Touch:** targets at least 44×44 CSS px with spacing; justified exceptions (inline text links, compact breadcrumbs) at least 24×24 and listed in frontend checklist; primary purchase action thumb-reachable; no hover-only function; duplicate taps guarded.
- **Accessibility:** WCAG 2.2 AA practices, semantic landmarks, visible focus, labels, alt text, skip link, keyboard-operable dialogs/sheets, error summary, screen-reader announcements for cart/quantity updates, reduced-motion respected.
- **RTL/LTR:** Persian RTL and English LTR across navigation, alignment, forms, numbers/currency, gallery, directional icons, buttons, swipe direction, breadcrumbs, sticky controls, and mixed content (bidi isolation).
- **Themes:** dark and light modes meet contrast targets; theme switch does not flash or shift layout.

### 7.2 Viewport matrix (CSS px)

Tested at **320, 360, 375, 390, 430, 768, 1024, 1280, 1440**. Reference devices: 360×640 and 390×844. No unintended horizontal scroll at any width; scrolling allowed only inside contained carousels/gallery. 320 is the minimum supported width.

### 7.3 Independent performance budgets

| Metric / resource | Mobile target | Desktop target |
| --- | --- | --- |
| LCP (field and lab) | ≤ 2.5 s | ≤ 2.5 s |
| INP (field and lab) | ≤ 200 ms | ≤ 200 ms |
| CLS (field and lab) | ≤ 0.1 | ≤ 0.1 |
| Initial JS (gzip) | ≤ 60 KB total; ≤ 40 KB per route | ≤ 80 KB total; ≤ 50 KB per route |
| CSS (gzip, one stylesheet) | ≤ 35 KB | ≤ 35 KB |
| Hero image | ≤ 150 KB | ≤ 250 KB |
| In-content image | ≤ 100 KB | ≤ 150 KB |
| Font transfer | ≤ 100 KB total, max 2 files | same |
| Initial requests | ≤ 25 | ≤ 35 |
| Gallery first image | ≤ 150 KB | ≤ 250 KB |
| Additional gallery images | lazy, ≤ 150 KB each | lazy, ≤ 250 KB each |
| Third-party requests | 0 at initial render | 0 |
| TBT (lab) | ≤ 200 ms | ≤ 200 ms |
| Tap/filter/stepper response | ≤ 100 ms visible; INP ≤ 200 ms | same |
| API/HTMX p95 | ≤ 300 ms | ≤ 300 ms |
| Storefront SSR p95 | ≤ 400 ms (excl. provider) | ≤ 400 ms (excl. provider) |
| Checkout POST p95 | ≤ 800 ms (excl. provider) | ≤ 800 ms (excl. provider) |
| Storefront DB queries/page | ≤ 15 | ≤ 15 |
| Admin list queries/page | ≤ 30 | ≤ 30 |
| Outbox lag alert | > 60 s | > 60 s |
| Background task start p95 | ≤ 10 s | ≤ 10 s |
| Reservation expiry delay | ≤ 2 min after expiry (plus hold) | same |

Mobile runs include Slow 4G and Fast 3G profiles with constrained CPU. Test obligations are MOB-01..MOB-16 and INV-25 in TEST_STRATEGY; real-device checks on at least one iPhone and one Android phone are mandatory before public release, or absence must be recorded.

---

## 8. Open decisions

All 28 decisions remain open. None of ODD-23..28 block Mission A1 Foundation; only ODD-08 blocks A1 start. Blocked modules/features are listed below.

| ID | Topic | Owner | Blocked modules/features |
| --- | --- | --- | --- |
| ODD-08 | Django/Python/dependency versions | Technical lead | **Mission A1 start** |
| ODD-01 | Retail vs wholesale | Product owner | catalog pricing detail; checkout release |
| ODD-02 | Shipping methods/zones/coverage | Product owner | shipping live config; checkout release |
| ODD-03 | DOA/compensation policy | Product owner | support DOA automation; refund linkage (Priority B) |
| ODD-04 | Tax/invoice rules | Product owner/accountant | checkout totals; accounting tax postings; A7 |
| ODD-05 | Auth method and SMS provider | Product owner | identity phone verification release |
| ODD-06 | Media storage/CDN | Product owner | production media config; performance sign-off |
| ODD-07 | VPS budget/size | Product owner | production provisioning |
| ODD-09 | Scientific review process | Product owner | knowledge/species reviewed publication (Priority B) |
| ODD-10 | AI retention/deletion | Product owner | assistant production release |
| ODD-11 | Accounting retention | Product owner/accountant | accounting archival tooling (A7) |
| ODD-12 | Legal live-species rules | Product owner | live-animal public release |
| ODD-13 | License/media rights | Product owner | external contributions |
| ODD-14 | Private ledger reports | Product owner | private_ledger reports (A7) |
| ODD-15 | Demo/staging payment mode | Technical lead | payment test strategy detail |
| ODD-16 | Brand/domain | Product owner | public launch |
| ODD-17 | Currency display confirmation | Product owner | pricing/checkout release; canonical Rial safe now |
| ODD-18 | BalePay capabilities | Owner/docs | BalePay adapter only |
| ODD-19 | Missing-translation fallback | Product owner/SEO lead | English catalog release |
| ODD-20 | Email/SMS provider | Product owner | transaction email go-live |
| ODD-21 | Search implementation | Technical lead | search quality acceptance |
| ODD-22 | Audit retention/access | Technical lead/owner | audit export/UI policy |
| ODD-23 | Revenue recognition trigger | Product owner + accounting reviewer | accounting revenue/COGS; reporting revenue/profitability (A7) |
| ODD-24 | Inventory valuation/COGS method | Product owner + accounting reviewer | inventory cost layers; accounting valuation; reporting margin (A7) |
| ODD-25 | Breeding cost/mortality allocation | Product owner + accounting reviewer | breeding costing; inventory intake capitalization; accounting breeding postings (A7) |
| ODD-26 | Functional/multi-currency | Product owner + accounting reviewer | foreign-currency postings; multi-currency accounting schema (A7) |
| ODD-27 | Private ledger stage/residual risk | Owner | private_ledger production use/release (Priority B) |
| ODD-28 | Zarinpal IRT verify unit/auto-verify | Technical/provider contract | payments IRT configuration and auto-verify assumption; Rial-only boundary safe now |

---

## 9. Consistency validation

Validation is static and read-only. It does not render Mermaid, compile SQL, or run application, database, provider, browser, mobile, or performance tests.

### 9.1 Commands and results

Commands run from the repository root:

```text
python tools/validate_docs_a04.py
python tools/validate_docs_a02.py
```

Results are recorded in section 9.2 after execution.

### 9.2 Recorded output (run 2026-12-16)

```text
$ python tools/validate_docs_a04.py
Baseline requirement IDs: 84 (unique 84)
Traceability rows: 84 (unique 84)
Open decisions: 28 (ODD-01..ODD-28)
ADR files: 21
Critical invariants: 29 (INV-01..INV-29)
Mermaid sources: 7
Dependency graph checks:
- inventory does not depend on payments: PASS
- payments calls inventory services: PASS
- checkout->cart: PASS
- seo->cms: PASS
- cms->reviews: PASS
- assistant->seo: PASS
- assistant->aquariums: PASS
- promotions->catalog: PASS
- notifications->customers: PASS
- admin_console never private_ledger: PASS
Module-produced event names: 79; not in catalogue: 0
Stale-term scan:
- stale outbox name: PASS
- stale payment entity name: PASS
- stale availability rule: PASS
- stale inventory->payments query: PASS
- stale event name: PASS
Approval package check:
- 11 required sections present: PASS
Structural errors: 0
Warnings: 0
A0.4 key checks:
- module dependency graph (inventory no payments, payments->inventory, same-layer exceptions): PASS
- livestock/inventory identity + tracking mode: PASS
- payment/order state and event alignment: PASS
- financial integrity (FOR SHARE, _rial, settlement): PASS
- outbox/event catalogue consistency: PASS
- private ledger credential matrix: PASS
- mobile acceptance matrix and budgets: PASS
- approval package sections: PASS
A04_EXIT=0

$ python tools/validate_docs_a02.py
Baseline requirement IDs: 84 (unique 84)
Traceability matrix rows: 84 (unique 84)
Open decisions: 28 (ODD-01..ODD-28)
ADR files: 21
Critial invariants: 29 (INV-01..INV-29)
Mermaid sources: 7
A0.2 key architecture checks: all PASS
Structural errors: 0
Warnings: 0
A02_EXIT=0
```

### 9.3 Limits

- Validator checks are regex and text based; they cannot prove semantic completeness of prose.
- Mermaid files are checked for header, balance, and stale names only; `mmdc` is not installed, so no diagram was rendered.
- SQL triggers, composite foreign keys, and constraints are described in text and were not compiled or run against PostgreSQL.
- No application test exists; no runtime behavior was observed.
- Provider docs were checked in A0.2; no live or sandbox provider call was made.

---

## 10. Independent self-critique

Remaining architecture weaknesses without defending earlier work:

1. **No executable proof.** Triggers, deferred constraints, lock ordering, and idempotent recovery are designs on paper. They need real PostgreSQL and concurrency tests before any claim of correctness.
2. **Validator is regex-based.** It can miss a contradictory sentence or a stale edge in prose that does not match a pattern. Human review of sections 5, 6, 9, and 11 is still required.
3. **Mermaid not rendered.** Syntax could still fail in a real Mermaid renderer even with balanced brackets and valid headers.
4. **Event catalogue is large.** Every event name in section 6 was checked against 5.4, but consumer lists are manually maintained and can drift; import/event lint should be added in A1.
5. **Hold semantics add coupling through services.** `payments` calls inventory hold methods inside step 3a. If the DB fails, the transaction rolls back and the external capture is recovered later through provider inquiry. This is documented but needs failure-injection tests.
6. **`ready_for_shipping` staging adds operational steps.** Moving reserved stock from `ready_for_sale` to `ready_for_shipping` requires an explicit transfer; operators must understand that staged stock disappears from cart availability. UI and runbook must make this clear.
7. **Reference data and policy gaps remain.** Shipping data, tax, live-animal legal rules, DOA, valuation, breeding allocation, revenue recognition, multi-currency, Zarinpal IRT/auto-verify, BalePay, and private-ledger residual risk are unresolved business or provider decisions. The architecture does not invent them.
8. **Private ledger Stage 1 risk is real.** A compromised `web` process or host can reach `aip_private`; ODD-27 must be accepted or Stage 2 funded before private ledger production use.
9. **Performance and mobile quality are unmeasured.** All budgets are targets; no Lighthouse, device, or field data exists.
10. **Search, Persian full-text quality, and media provider behavior are unverified** (ODD-21, ODD-06).
11. **Document volume is high.** Multiple versions of reports are preserved; readers must use the current SYSTEM_ARCHITECTURE 1.3 and this package as the current state.
12. **`order.paid` timing.** The financial status becomes paid in step 3b, slightly after the provider capture fact in 3a. If 3b is delayed, `payment.captured` exists before `order.paid`; consumers must read both facts. This is intentional and tested as a recovery case, but reporting must not assume they commit together.

---

## 11. Implementation readiness

### 11.1 What may be implemented in Mission A1 (Foundation)

After independent approval and ODD-08 acceptance, Mission A1 may implement only:

- Repository code skeleton and Django project settings by environment.
- Docker Compose development topology (web, worker, scheduler, postgres, redis, caddy).
- CI with lint, tests, import-linter layer contract, and cycle check.
- `identity` (custom user model first), `core`, `audit`, `jobs` outbox (`OutboxEvent`, `jobs_outbox_event`, `ProcessedEvent` with financial retention rule), `observability`, and `media` base.
- Per-process DB roles; `worker`/`scheduler` without private credential; `private_ledger` app is not built in A1 beyond being excluded.
- Test scaffolding against real PostgreSQL; no real provider, LLM, or email calls.

### 11.2 What remains blocked after A1

| Area | Blocked by |
| --- | --- |
| Catalog pricing detail / checkout release | ODD-01, ODD-17, ODD-19, ODD-02, ODD-04, ODD-12 |
| Shipping live configuration | ODD-02, ODD-12 |
| Phone auth / SMS | ODD-05, ODD-20 |
| Production media and hosting | ODD-06, ODD-07 |
| AI production release | ODD-10, ODD-21, ODD-09 for reviewed content |
| Accounting revenue/COGS, valuation, breeding profitability | ODD-23, ODD-24, ODD-25, ODD-26, ODD-04 |
| Private ledger production use | ODD-27 |
| Zarinpal IRT / auto-verify and BalePay | ODD-28, ODD-18 |
| DOA compensation | ODD-03 |
| Public launch | ODD-16, ODD-12, ODD-04 and other release gates |

**Final verdict: READY FOR INDEPENDENT APPROVAL.** This does not authorize Mission A1. Only ChatGPT can give the independent approval that starts Mission A1. No commit or push was made. No application code, dependencies, or tests exist.
