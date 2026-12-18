# Mission A4 — Commerce Foundation Report

- **Date:** 2026-12-18
- **Repository:** `D:/GitHub Desktop/aquatic-intelligence-platform`
- **Branch / HEAD:** `main` / `9f685435b9915d6788eb852b43fe45023f438ab1`
- **Worktree:** preserved, uncommitted/untracked; no commit, push, deploy, reset, clean, or branch switch was performed.
- **Verdict:** A4 test-commerce foundation is implemented and locally verified. **Ready for independent architectural and engineering review** with the production gates and limitations in section 12. A5 was not started.

## 1. Scope and architecture traceability

A4 adds `apps/l3/cart`, `apps/l3/checkout`, `apps/l2/orders`, and `apps/l2/payments` under the approved A0.5 architecture and ADR-011. Checkout creates Order, immutable OrderLines, inventory reservation, and PaymentIntent only. `payments.services.initiate` is the sole creator/claimer of `PaymentAttempt`. Payments owns verification, capture, and settlement facts; inventory owns stock; orders owns snapshots and statuses; cart owns shopping state; catalog owns product definitions and prices. No external provider call runs inside a database transaction or row lock.

Traceability maps existing PRD-ORD-01/02, PRD-PAY-01..05, PRD-CAT-05, PRD-ACC-05 (settlement owner), and ADR-011; no new requirement IDs were invented. See `docs/architecture/TRACEABILITY_MATRIX.md` section "A4 commerce implementation traceability".

## 2. Files changed for A4

New modules:

- `apps/l2/orders/`: `models.py`, `services.py`, `queries.py`, `admin.py`, `apps.py`, `migrations/0001_initial.py`, `migrations/0002_order_triggers.py`.
- `apps/l2/payments/`: `models.py`, `services.py`, `queries.py`, `gateways.py`, `tasks.py`, `views.py`, `urls.py`, `admin.py`, `admin_forms.py`, `apps.py`, `migrations/0001_initial.py`, `migrations/0002_payments_guards.py`.
- `apps/l3/cart/`: `models.py`, `services.py`, `queries.py`, `views.py`, `apps.py`, `migrations/0001_initial.py`.
- `apps/l3/checkout/`: `services.py`, `cancel_services.py`, `views.py`, `apps.py`.

Shared shell, frontend, and wiring:

- `templates/base.html` — restored shared shell contract (`lang`, `dir`, `data-theme`, guarded `seo`, title block) while keeping A4 cart/account navigation.
- `templates/partials/footer.html`, `templates/catalog/product_detail.html` — truthful A4 add-to-cart/sign-in state.
- `templates/cart/`, `templates/checkout/`, `templates/orders/`, `templates/account/`, `templates/admin/commerce/` (commerce customer and staff pages).
- `static_src/css/input.css`, `static_src/js/main.js`, built `static/dist/app.css` and `static/dist/app.js`.
- `apps/l0/core/middleware.py` — `LanguageCookieMiddleware` (sets `django_language` cookie on language-prefixed routes); registered in `config/settings/base.py`.
- `apps/l2/payments/views.py` — callback redirects to the customer's active language order page.
- `apps/l1/identity/capabilities.py`, `roles.py` — commerce capabilities and role assignments.
- `config/settings/base.py`, `config/settings/test.py`, `config/settings/production.py`, `config/urls.py`, `config/celery.py` — app wiring, flags (test true, production forced false), routes, Beat task.
- `locale/fa/LC_MESSAGES/django.po` + compiled `.mo` — ~57 new Persian commerce strings.
- `pyproject.toml` — 17 import-linter contracts including commerce ownership boundaries.
- `tests/test_catalog_public.py` — anonymous product page assertion updated to the truthful sign-in message.
- `tests/test_commerce_domain.py` (15 tests), `tests/test_commerce_views.py` (10 tests), `tests/test_commerce_concurrency.py` (5 real PostgreSQL tests).
- `tools/seed_commerce_e2e.py`, `tools/commerce_browser_check.mjs`, `tools/commerce_migration_seed.py`, `tools/commerce_migration_check.sh`, `tools/validate_docs_a4.py`.
- Docs: `docs/commerce/COMMERCE_FOUNDATION.md`, `docs/operations/OPERATIONS.md`, `docs/development/DEVELOPMENT.md`, `docs/architecture/TRACEABILITY_MATRIX.md`, `README.md`, A1.1/A2/A3 reports, `.github/workflows/ci.yml`, this report, and `docs/reports/MASTER_A1_A4_VERIFICATION_REPORT.md`.
- Artifacts: `docs/reports/artifacts/a4-browser/` (90 screenshots + `results-commerce.json`), refreshed `a1-browser/`, `a2-browser/`, `a3-browser/`.

## 3. Models, constraints, and triggers

- `cart_cart`: one active cart per owner (`UNIQUE(owner_ref) WHERE status='active'`), converted marker with `converted_order_ref`.
- `cart_cartline`: `UNIQUE(cart, product_id)`, quantity CHECK 1..99.
- `orders_order`: unique `public_id`, unique `checkout_submission_key`, opaque `customer_ref`, integer Rial subtotal/discount/tax/shipping/total with `currency_code='IRR'`, total formula CHECK, separate `financial_status`, `fulfilment_status`, `stock_status`, `payment_ref`, `captured_amount_rial`, `paid_at`, `stock_shortfall_ref`, cancellation fields.
- `orders_orderline`: immutable snapshot (`product_id`, `sku`, `product_name`, `product_slug`, description/attribute snapshot, quantity, unit price, line total); UPDATE/DELETE blocked by trigger.
- `orders_orderstatushistory`, `orders_ordernote`: append-only; UPDATE/DELETE blocked by triggers.
- `payments_paymentintent`: one per order (`order_ref` UNIQUE), unique `idempotency_key`, positive integer Rial amount, IRR only.
- `payments_paymentattempt`: unique `idempotency_key`, `UNIQUE(intent, attempt_no)`, partial unique index `payments_attempt_one_unresolved` (one unresolved attempt per intent across `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`), unique `(provider_code, provider_reference)` when present, captured amount = attempt amount CHECK; trigger blocks DELETE, immutable amount changes, and invalid terminal transitions.
- `payments_paymentsettlement`: unique `(provider_code, settlement_reference)`, `net = gross - fee`, IRR only, append-only trigger.
- `payments_reconciliationissue`, `payments_providercallbacklog`: operator evidence and minimal callback receipts.
- Migration check on disposable PostgreSQL 18.7 (`aip_a4_mig`): 12 commerce tables, 8 triggers, 222 constraints, 66 indexes; forward from empty, seed through domain services, guard SQL rejected snapshot mutation/payment delete/amount mutation, reverse `payments`/`cart`/`orders` left 0 commerce tables/triggers while catalog (13) and inventory (8) tables remained, reapply restored 12/8/222, drift none, disposable DB dropped.

## 4. Checkout, idempotency, and transaction safety

`checkout.services.submit` runs one atomic transaction: validate flag/customer/UUID key; return existing order for same key+owner+fingerprint or reject conflicting reuse; validate cart; re-read authoritative catalog snapshots; reserve stock with the same submission key; create Order + immutable lines (`order.created`); create single PaymentIntent; convert cart; publish `checkout.completed` and audit. Failure rolls back everything; failed attempts record best-effort `checkout.failed` outbox/audit separately. No PaymentAttempt is created in checkout and no provider HTTP call runs inside checkout.

Tests prove duplicate submissions return the same order/reservation/intent, conflicting key reuse is rejected, concurrent duplicate submissions create one order, and injected failures leave no partial order, lines, reservation, intent, or inconsistent outbox rows.

## 5. Payments, verification, unknown state, capture/commit separation

- `payments.services.initiate` validates intent, amount/currency, reuses matching request key, blocks new attempts while any attempt is unresolved, rejects captured/cancelled intents, validates adapter before writing, commits attempt + `payment.initiated` + audit + inventory `unresolved_attempt` hold, then calls the provider outside transactions/locks. Timeout/ambiguous response becomes `unknown` (never failed).
- Callback/redirect is a verification trigger only. `handle_callback` correlates stored authority to a stored attempt, claims verification with a token, calls server-side verification/inquiry outside transactions, and applies the result under locks. Client `Status=OK` never captures. Amount/currency/reference mismatch opens a reconciliation issue, sets `amount_mismatch`, leaves intent unresolved, and blocks new attempts. Duplicate callbacks are idempotent; stale claims cannot overwrite capture.
- `resolved_refunded` is unavailable (ODD-03). Reconciliation requires `payments.reconcile`, reason, and evidence.
- Step 3a verified capture: inventory `captured_awaiting_commit` hold, order financially paid via `orders.services.mark_paid_financial` (`order.paid`), attempt/intent captured with amount/reference, `payment.captured`, audit. Stock quantities unchanged.
- Step 3b separate stock commitment: `payments.services.fulfil_captured` commits the reservation in its own transaction. On real shortfall/conflict it records `InventoryShortfall`, opens high-priority `stock_shortfall_after_capture` issue, emits `order.needs_stock_resolution`, sets order `stock_status=needs_stock_resolution`; order remains paid, capture persists, no fake refund/reversal.
- Settlement: `record_settlement` is idempotent on provider/reference, validates `net = gross - fee`, emits `settlement.recorded`; no accounting journal or revenue recognition exists.

## 6. Test-only provider isolation

`TestGateway` (`code='test'`) is deterministic and moves no money. It is registered only when `AIP_PAYMENT_TEST_ADAPTER_ENABLED=true` AND (`TESTING` or `DEBUG`). `config/settings/production.py` forces `AIP_COMMERCE_CHECKOUT_ENABLED = False` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED = False`. `zarinpal` raises `UnavailableError` pending ODD-28/ODD-15; BalePay remains pending ODD-18. Scenarios cover success, already_verified, not_paid, timeout, unreadable, reject, amount_mismatch, wrong_amount_verified, wrong_reference, and inquiry. The adapter uses the same application services and database guards as any future live adapter. No live provider was tested or claimed.

## 7. Customer and staff UX

- Customer routes in Persian RTL and English LTR: login/logout, cart add/update/remove/empty, checkout review/submit, order history, order detail with frozen snapshots and pending/unresolved messaging, pay initiation, callback return, unpaid cancel. Customer isolation returns 404 for another customer's order. Cart never reserves stock and shows no stock promise.
- Staff admin: orders read-only; payment intents/attempts/callbacks/issues read-only with explicit capability-checked POST actions for server verification, reconciliation resolution with evidence, settlement recording, and provider toggle. Owner/administrator get all commerce capabilities; order_manager gets view/manage/reconcile; support/accountant/editor do not get payment reconciliation/settlement; customers have none. No admin field or action can mark an order paid directly.
- Shared shell fix restored `lang`, `dir`, theme attributes/cookie, reduced motion, skip link, CSP-safe HTMX/Alpine, and SEO-safe rendering on 404/error routes.

## 8. Real Playwright commerce E2E

Environment: real Django development server on `127.0.0.1:8012`, real PostgreSQL 18.7 disposable database `aip_commerce_e2e`, real Redis, deterministic test adapter enabled only for that process. Command:

```bash
node tools/commerce_browser_check.mjs --base-url http://127.0.0.1:8012 --out-dir docs/reports/artifacts/a4-browser --seed-file a4-e2e-seed.json
```

Observed result (`docs/reports/artifacts/a4-browser/results-commerce.json`):

```json
{
  "passed": true,
  "workflowSteps": 34,
  "viewportCases": 90,
  "failures": [],
  "consoleErrors": [],
  "pageErrors": [],
  "failedRequests": [],
  "badResponses": []
}
```

Covered in both Persian RTL and English LTR: customer login; published product page; add to cart; quantity update with exact Rial totals; cart does not reserve stock (admin StockPool on_hand/reserved/committed unchanged); checkout review and submit with idempotency key; duplicate replay returns same order; conflicting key rejected (400); test payment initiation; forged/invalid callbacks do not mark paid; duplicate callbacks idempotent; server-side verification and capture; order financially paid; separate stock commitment; order history and detail with exact line snapshots; archived product 404; invalid product/quantity; unauthorized other-customer order 404; stock shortfall after capture via admin release -> order stays paid + `needs_stock_resolution` + capture persists + no fake refund. Viewport matrix 320, 360, 375, 390, 430, 768, 1024, 1280, 1440 CSS pixels with no horizontal overflow, no CSP/console errors, no failed critical resources, accessible labels, keyboard focus/skip link, and reduced motion. Viewport simulation is not physical-device testing.

## 9. PostgreSQL concurrency and failure evidence

`tests/test_commerce_concurrency.py` (5 tests, real PostgreSQL, barrier-aligned independent connections) covers concurrent duplicate checkout, conflicting checkout key, concurrent payment initiation (one active attempt), concurrent capture/duplicate callback (one capture/settlement), and concurrent stock commitment (one commitment, no duplicate stock movement). Domain tests inject failures across checkout, capture, commitment, and settlement to prove rollback and capture persistence on step 3b failure.

## 10. Final verification results

- Full suite after final source change: `.venv/Scripts/python.exe -m pytest -ra` -> **179 passed, 0 failed, 0 skipped, 0 errors** (200.49s). A4 tests: `test_commerce_domain.py` 15, `test_commerce_views.py` 10, `test_commerce_concurrency.py` 5.
- Ruff (apps, config, tests, tools scripts): `All checks passed!` after removing two unused imports in `tools/commerce_migration_seed.py`.
- MyPy: `Success: no issues found in 163 source files`.
- Import-linter: `Contracts: 17 kept, 0 broken.`
- Django check (test settings): `System check identified no issues (0 silenced).`; migration drift: `No changes detected`.
- Secret scan: `Secret scan passed (314 files checked).`; pip-audit: `No known vulnerabilities found`; npm audit: `found 0 vulnerabilities`.
- Frontend: `npm run build` exit 0; `npm run validate` -> `Frontend validation passed (40 templates, CSS and JS bundles checked).`
- Docs validators: `validate_docs_a02.py`, `validate_docs_a04.py`, `validate_docs_a05.py`, `validate_docs_a4.py` all exit 0.
- Production check: `manage.py check --deploy --settings=config.settings.production` exits 1 with only the intentional blocker `observability.E003` (MFA for `/admin/` is not implemented).
- Migration: `bash tools/commerce_migration_check.sh aip_a4_mig` exit 0 with forward/reverse/reapply evidence above.
- Browser regressions: A1 normal `{"passed": true, "checks": 9, "failures": []}`; A1 English-disabled `{"passed": true, "checks": 4, "failures": []}`; A2 `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`; A3 `{"passed": true, "workflowSteps": 24, "viewportCases": 52, "failures": [], "consoleErrors": [], "failedRequests": [], "badResponses": []}`; A4 `{"passed": true, "workflowSteps": 34, "viewportCases": 90, "failures": []}`.
- Redis outage/recovery: `tools/redis_outage_throttle_check.py http://127.0.0.1:8014` exit 0, `"passed": true`, `"failures": []`.
- CI YAML parsed locally with `npx yaml` exit 0. **Remote GitHub Actions was not executed**; local results do not prove remote CI.

## 11. CI updates

`.github/workflows/ci.yml` now includes: commerce tests in `pytest -ra`; commerce migration reverse (`payments`, `cart`, `orders` zero) and full reapply in the PostgreSQL quality job; Ruff coverage for `tools/seed_commerce_e2e.py`, `tools/commerce_migration_seed.py`, `tools/validate_docs_a4.py`; `validate_docs_a4.py`; commerce browser seed/run in the browser job with `AIP_COMMERCE_CHECKOUT_ENABLED=true` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED=true` only in that job; upload of `a4-browser-ci` artifacts. No critical failure is hidden with `continue-on-error`. The production MFA check failure remains intentional and unchanged.

## 12. Open decisions, production blockers, and limitations

- Production checkout and payment flags remain false. Blocking decisions: ODD-02 (shipping), ODD-03 (refunds/DOA), ODD-04 (tax), ODD-17/26 (currency display/functional currency), ODD-18 (BalePay), ODD-28 (Zarinpal IRT/verify).
- No live payment provider, refund endpoint, DOA workflow, accounting journal, revenue recognition, private ledger, shipping, notification, guest cart, customer address, or A5 hardening is implemented.
- `resolved_refunded` is unavailable; paid orders cannot be cancelled through customer cancellation.
- MFA is not implemented; production `/admin/` remains blocked by middleware and `observability.E003`.
- Remote GitHub Actions was not run; physical devices were not tested (viewport simulation only); performance budgets were not measured.
- The deterministic test adapter is not a production provider and moves no money.

## 13. Final acceptance verdict

A4 meets the approved A0.5/ADR-011 architecture for the implemented test-commerce scope: cart, idempotent checkout, immutable order snapshots, single-owner PaymentAttempt, callback verification trigger, unknown-state safety, verified capture separated from stock commitment with shortfall preservation, settlement facts, customer/staff authorization, PostgreSQL constraints/triggers/concurrency, and real bilingual Playwright E2E all pass locally with zero failures. **Ready for independent architectural review.** No commit, push, deploy, or A5 work was performed.

## Independent Audit Addendum (2026-12-18)

See `docs/reports/MASTER_A1_A4_INDEPENDENT_AUDIT_REPORT.md`. A4 audit corrected: AUD-01 missing reservation group after capture now records durable shortfall and `needs_stock_resolution` while preserving paid capture; AUD-02 unpaid cancellation now succeeds when reservation is already expired/released; AUD-03 fractional money/quantity inputs rejected; AUD-04 `ensure_test_provider` blocked outside test/debug adapter availability. Regression tests passed; full suite 182 passed; commerce migration forward/reverse/reapply passed on disposable PostgreSQL; production settings with conflicting env values force checkout/test-adapter flags false and block TestGateway; commerce browser rerun passed (34 steps, 90 viewport cases, zero failures). PaymentAttempt creation remains only in `payments.services.initiate` (source search + concurrency tests). Final local quality/operational checks passed; intentional production MFA failure `observability.E003` remains.


## A5 Addendum (2026-12-18)

Commerce residuals were verified in A5: reservation expiry emits an outbox event consumed by Orders; payment initiation rejects expired reservations; manual payment resolution requires evidence and elevated permission for capture; TestGateway isolation and production flags remain enforced. Evidence: `tests/test_commerce_domain.py` regressions and `docs/reports/MASTER_A1_A5_HARDENING_REPORT.md`. Full suite 198 passed.
