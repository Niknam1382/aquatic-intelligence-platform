# Commerce Foundation Guide (Mission A4)

This guide describes the A4 test-commerce foundation: cart, checkout, orders, and payments. It follows the approved A0.5 architecture and ADR-011. Online checkout and the deterministic test provider are enabled only for tests and explicit local DEBUG runs. Production settings force both flags off until the open policy and provider decisions close.

## Module ownership

| Module | Layer | Owns | Never owns |
| --- | --- | --- | --- |
| `apps/l3/cart` | L3 | Active customer cart state, cart lines, quantity bounds 1..99, converted cart marker | Stock reservation, prices as truth, orders, payments |
| `apps/l3/checkout` | L3 | Checkout orchestration, idempotent submission, unpaid order cancellation orchestration | Product data, stock quantities, payment facts, order state machine internals |
| `apps/l2/orders` | L2 | Order identity, immutable order-line snapshots, separate financial/fulfilment/stock statuses, append-only status history, order notes | Payment attempts, stock quantities, catalog data |
| `apps/l2/payments` | L2 | PaymentProvider configuration, PaymentIntent, PaymentAttempt, verification/capture orchestration, reconciliation issues, callback receipts, provider settlement facts | Orders, inventory quantities, catalog |
| `apps/l2/inventory` | L2 | Stock reservation, commitment, physical stock, movement ledger, expiry and shortfalls | Payment or order state |
| `apps/l2/catalog` | L2 | Product definitions, translations, publication, authoritative integer Rial unit price | Cart, orders, payments |

Import-linter contracts (`pyproject.toml`) enforce the layer graph and ownership boundaries. `payments.services.initiate` is the only code path that creates or claims a `PaymentAttempt`; checkout creates only the Order, immutable OrderLines, inventory reservation, and PaymentIntent.

## Data model

- `cart_cart`: one active cart per owner (`UNIQUE(owner_ref) WHERE status='active'`); converted carts keep `converted_order_ref`.
- `cart_cartline`: `UNIQUE(cart, product_id)`, `CHECK(quantity BETWEEN 1 AND 99)`; opaque catalog product UUID.
- `orders_order`: unique `public_id` and `checkout_submission_key`; `customer_ref` is an opaque `identity.User.public_id`; integer Rial subtotal/discount/tax/shipping/total with `currency_code='IRR'`; formula `total = subtotal - discount + tax + shipping`; separate `financial_status`, `fulfilment_status`, `stock_status`; `payment_ref`, `captured_amount_rial`, `paid_at`, `stock_shortfall_ref`, `cancelled_at`, `cancellation_reason`.
- `orders_orderline`: immutable commercial snapshot (`product_id`, `sku`, `product_name`, `product_slug`, description/attribute snapshot, quantity, unit price, line total). Database trigger blocks UPDATE and DELETE.
- `orders_orderstatushistory`: append-only status audit rows; database trigger blocks UPDATE and DELETE.
- `orders_ordernote`: append-only notes; trigger blocks UPDATE and DELETE.
- `payments_paymentintent`: one per order (`order_ref` UNIQUE), unique `idempotency_key`, positive integer Rial amount, `currency_code='IRR'`.
- `payments_paymentattempt`: unique `idempotency_key`; `UNIQUE(intent, attempt_no)`; partial unique index `payments_attempt_one_unresolved` allows one unresolved attempt per intent across `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`; unique `(provider_code, provider_reference)` when reference is present; captured rows must have `captured_amount_rial = amount_rial`. Database trigger blocks DELETE and immutable amount changes and guards terminal transitions.
- `payments_paymentsettlement`: provider settlement facts with unique `(provider_code, settlement_reference)`, `net = gross - fee`, IRR only; append-only trigger blocks UPDATE/DELETE.
- `payments_reconciliationissue`, `payments_providercallbacklog`: operator evidence and minimal callback receipts with no card data.
- Database triggers: `orders_order_guard_trigger`, `orders_orderline_guard_trigger`, `orders_ordernote_guard_trigger`, `orders_orderstatushistory_guard_trigger`, `payments_attempt_guard_trigger`, `payments_callback_guard_trigger`, `payments_intent_guard_trigger`, `payments_settlement_guard_trigger`.

## Money and pricing boundary

- All money is non-negative integer Rial with `currency_code='IRR'`; catalog prices are whole-Toman multiples (divisible by 10 Rial).
- Display uses `apps.l0.core.money.format_rial`: exact `N ریال` or `N IRR`. No Toman conversion is applied because ODD-17 is open.
- Checkout reads the authoritative catalog unit price through `catalog.queries.purchasable_product`. Discount = 0, tax = 0, shipping = 0. Totals are displayed only while `AIP_COMMERCE_CHECKOUT_ENABLED` is true.

## Checkout orchestration

`apps.l3.checkout.services.submit` runs one atomic transaction:

1. Validate feature flag, authenticated active customer, and UUID submission key.
2. Return the existing order for a repeated key with the same owner and fingerprint; reject conflicting reuse.
3. Read the cart view, reject empty or blocked carts.
4. Re-read authoritative catalog snapshots for every line.
5. Reserve stock through `inventory.services.reserve_stock` with the same submission key and a generated order reference.
6. Create the Order and immutable OrderLines through `orders.services.create_order` (emits `order.created`).
7. Create the single PaymentIntent through `payments.services.create_intent`.
8. Convert the active cart through `cart.services.convert_cart`.
9. Publish `checkout.completed` and record the audit event.

Any failure rolls back the entire transaction. Failed attempts record best-effort `checkout.failed` outbox and audit evidence in a separate transaction. No external provider call runs inside checkout. `Order.checkout_submission_key` plus `request_fingerprint` makes client timeouts and duplicate submissions safe.

## Payment orchestration

- `payments.services.initiate(intent_id, request_id)` is the sole owner of PaymentAttempt creation/claiming. It locks the intent and existing attempts, reuses a matching request key, blocks new attempts while any attempt is unresolved (`redirected`, `unknown`, `verification_pending`, `amount_mismatch`, `initiated`), rejects captured/cancelled intents, validates the adapter before writing, and commits the attempt + `payment.initiated` + audit + inventory `unresolved_attempt` hold. The provider call runs outside every transaction and row lock.
- Timeout, unreadable, or ambiguous provider responses become `unknown` (never failed) with `payment.unknown`.
- A callback or redirect is only a verification trigger. `handle_callback` correlates the stored authority to a stored attempt, claims verification with a token, calls server-side verification/inquiry outside transactions, and applies the result under locks. Client `Status=OK` is never trusted.
- Verification checks authority, amount, currency, and attempt/intent correlation. Mismatch or wrong reference opens a `verification_correlation_failed` / `amount_mismatch` reconciliation issue, sets the attempt to `amount_mismatch`, leaves the intent `unresolved`, and blocks new attempts.
- Duplicate callbacks are idempotent; stale verification claims do not overwrite a captured attempt.
- `resolved_refunded` is unavailable because refund policy is unresolved (ODD-03). `resolved_not_paid` and `resolved_captured` require `payments.reconcile`, a reason, and evidence.

### Step 3a: verified capture

`_apply_capture_locked` locks intent, attempt, then order; calls `inventory.services.mark_captured` to set the `captured_awaiting_commit` hold; marks the order financially paid through `orders.services.mark_paid_financial` (emits `order.paid`); marks the attempt/intent captured with captured amount and reference; publishes `payment.captured`; records audit. It never changes stock quantities.

### Step 3b: separate stock commitment

`payments.services.fulfil_captured(order_ref)` runs in its own transaction after capture. It commits the reservation through `inventory.services.commit_reservation` and marks order stock status `committed`. If commitment hits a real `ConflictError` (for example an expired or released reservation), it records an `InventoryShortfall`, opens a high-priority `stock_shortfall_after_capture` reconciliation issue, emits `order.needs_stock_resolution`, and sets order `stock_status = needs_stock_resolution`. The order remains financially paid, the capture fact remains, and no refund or reversal is faked.

## Test-only provider isolation

- `code='test'` (`TestGateway`) is deterministic and moves no money. It is available only when `AIP_PAYMENT_TEST_ADAPTER_ENABLED` is true AND (`TESTING` or `DEBUG` is true). Production settings force both flags off; the production Django checks and settings keep checkout closed.
- `code='zarinpal'` raises `UnavailableError` until ODD-28/ODD-15 provider contracts are verified. BalePay remains subject to ODD-18.
- Scenarios support success, already_verified, not_paid, timeout, unreadable, reject, amount_mismatch, wrong_amount_verified, wrong_reference, and query inquiry. Scenarios can be set through test helpers or provider config JSON.
- The test adapter uses the same application services, state transitions, and database guards as any future live adapter.

## Customer and staff UX

- Customer routes: `/fa|en/cart/`, `/fa|en/checkout/`, `/fa|en/orders/`, `/fa|en/orders/<uuid>/`, `/fa|en/orders/<uuid>/pay/`, `/fa|en/orders/<uuid>/cancel/`, `/fa|en/account/login/`, `/fa|en/account/logout/`.
- Customer identity is `identity.User.public_id`; guest carts are not implemented. An account is required for cart and checkout.
- Customer order history and detail are isolated to the owning customer; another customer gets 404. Order detail shows frozen line snapshots, status values, payment status, pending/unresolved messaging, and test-adapter warning.
- A customer may cancel an unpaid order; cancellation releases the reservation, cancels the PaymentIntent, and emits `order.cancelled`. Paid orders cannot be cancelled here.
- Staff admin: orders are read-only; payment intents/attempts/callbacks/issues are read-only with explicit POST actions for server verification, reconciliation resolution with evidence, settlement recording, and provider toggle. Capabilities: owner/administrator get all commerce capabilities; order_manager gets `orders.view`, `orders.manage`, `payments.view`, `payments.reconcile`; support/accountant/editor do not get payment reconciliation or settlement rights; customers have no staff capabilities. No admin field or action can mark an order paid directly.

## Outbox events

`cart.updated`, `checkout.completed`, `checkout.failed`, `order.created`, `order.paid`, `order.cancelled`, `order.needs_stock_resolution`, `payment.initiated`, `payment.captured`, `payment.failed`, `payment.unknown`, `payment.amount_mismatch`, `settlement.recorded`.

## Known limitations and production gates

- Production checkout and payment flags stay false. ODD-02 (shipping), ODD-03 (refunds/DOA), ODD-04 (tax), ODD-17/26 (currency display/functional currency), ODD-18 (BalePay), ODD-28 (Zarinpal IRT) remain open.
- No live payment provider is implemented or claimed.
- No refunds, DOA workflow, accounting journals, revenue recognition, private ledger, shipping, notifications, or A5 hardening are implemented in A4.
- Guest carts, customer addresses, email notifications, and real provider reconciliation APIs are not implemented.
- The deterministic test adapter is not a production provider.

## Verification

- Domain, view, and concurrency tests: `tests/test_commerce_domain.py`, `tests/test_commerce_views.py`, `tests/test_commerce_concurrency.py`.
- Real PostgreSQL migration forward/reverse/reapply check: `bash tools/commerce_migration_check.sh aip_a4_mig`.
- Browser E2E (real Django, PostgreSQL, Redis, test adapter): seed with `tools/seed_commerce_e2e.py` on a disposable database and run `tools/commerce_browser_check.mjs`; covers customer login, catalog discovery, cart add/update, no stock reservation, checkout, duplicate/conflicting idempotency, test payment initiation, forged/invalid/duplicate callbacks, verified capture, separate stock commitment, order history/detail, unauthorized access, invalid product/quantity, archived product, stock shortfall after capture, Persian RTL and English LTR at 320..1440 CSS pixels, reduced motion, and keyboard skip link.
- Reports: `docs/reports/MASTER_A1_A4_VERIFICATION_REPORT.md`, `docs/reports/MISSION_A4_COMMERCE_FOUNDATION_REPORT.md`.
