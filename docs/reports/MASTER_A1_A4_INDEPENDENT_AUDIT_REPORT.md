# Master Independent Engineering Audit — A1.1, A2, A3, A4

- **Audit date:** 2026-12-18
- **Repository:** `D:/GitHub Desktop/aquatic-intelligence-platform`
- **Branch:** `main`
- **HEAD:** `9f685435b9915d6788eb852b43fe45023f438ab1`
- **Git status:** uncommitted working tree preserved; `README.md` modified; application, tests, tools, docs, configuration, migrations, static assets, and CI workflow remain untracked as delivered by prior missions. No commit, push, deploy, reset, clean, branch switch, or A5 implementation was performed.

## 1. Audit scope

Independent source, PostgreSQL schema/migration, transaction, security-boundary, commerce-integrity, browser, worker, and documentation review of the implemented A1.1 + A2 + A3 + A4 scope. Previous reports and 179-test claims were treated as claims and re-verified. The audit inspected real PostgreSQL behavior, not SQLite or mocks, for concurrency and invariant evidence.

## 2. Files inspected

- Foundation/security: `apps/l1/identity/{models,views,middleware,throttle,services,capabilities,roles}.py`; `apps/l0/audit/{models,services}.py`; `apps/l0/jobs/{models,outbox,services,tasks}.py`; `apps/l0/observability/*`; `apps/l0/media/{validation,services,views,storage}.py`; `config/settings/{base,development,test,production}.py`.
- Catalog: `apps/l2/catalog/{models,services,queries,admin,views,urls,forms}.py`; catalog migrations/triggers/constraints; catalog tests and browser tool.
- Inventory: `apps/l2/inventory/{models,services,queries,admin,forms,tasks}.py`; inventory migrations/triggers/constraints; inventory tests and browser tool.
- Commerce: `apps/l3/cart/{models,services,queries,views,urls}.py`; `apps/l3/checkout/{services,cancel_services,views,urls}.py`; `apps/l2/orders/{models,services,queries,admin,views,urls}.py`; `apps/l2/payments/{models,services,gateways,queries,admin,views,urls,forms,tasks}.py`; commerce migrations/triggers/constraints; commerce tests/concurrency tests/browser tools.
- Docs/CI/operations: A0–A0.5 architecture docs, ADR/PRD evidence, open-decision register, A1.1–A4 reports, `docs/operations/OPERATIONS.md`, `docs/development/DEVELOPMENT.md`, `docs/architecture/TRACEABILITY_MATRIX.md`, `README.md`, `.github/workflows/ci.yml`, `compose.yaml`, `pyproject.toml`, migration/browser/seed/validation tools.

## 3. Architecture compliance

- `lint-imports --no-cache --no-logo`: **17 contracts kept, 0 broken** (163 files, 218 dependencies).
- Ownership boundaries verified: catalog owns products/media/attributes; inventory owns stock/reservations/commitment; orders owns order identity/snapshots/status; payments owns intents/attempts/verification/capture/settlement; jobs owns outbox/heartbeat; checkout orchestrates only through owning services; cart never reserves inventory; inventory never imports payments/orders; payments never imports cart/checkout/catalog models.
- **PaymentAttempt creation ownership proof:** source search found exactly one non-migration creation path: `apps/l2/payments/services.py:280` inside `payments.services.initiate`. No checkout/order/admin/callback/task/management-command creation path exists. Frontend/admin/tasks cannot create attempts directly; a regression/concurrency suite covers single active attempt and duplicate initiation.
- **TestGateway production isolation proof:** under `config.settings.production` with deliberately conflicting env `AIP_COMMERCE_CHECKOUT_ENABLED=true` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED=true`, observed `checkout=False`, `test_adapter_flag=False`, `testing=False`, `debug=False`, `adapter_available=False`; `gateways.get_gateway("test")` raised `ConfigurationError: The test payment adapter is not available in this runtime.` Production `/admin/` remains blocked by MFA middleware and `observability.E003`. Zarinpal/BalePay remain unavailable by design.
- No architecture/import-linter rule was weakened. No excluded module (Shipping, DOA/refunds, Accounting, Livestock, Breeding, AI/RAG) was implemented.

## 4. Findings and corrections

### AUD-01 — High — Captured payment with missing reservation group left order stuck and aborted fulfilment
- **File/function:** `apps/l2/payments/services.py::fulfil_captured` (with `apps/l2/inventory/services.py::commit_reservation`).
- **Violated requirement:** A4 capture/commit separation and shortfall recovery; an order with a verified capture must become `needs_stock_resolution` with durable shortfall evidence when stock commitment cannot proceed.
- **Reproduction:** create an order without a `StockReservationGroup` (or with the group removed/inconsistent), create/initiate a payment intent, force provider verification success. `commit_reservation` raises `NotFoundError`; the original handler caught only `ConflictError`.
- **Observed:** exception escaped `fulfil_captured`; the order remained financially `paid` but `stock_status=reserved`, no `InventoryShortfall` or reconciliation issue was recorded for that path, and recovery sweep could abort.
- **Expected:** capture remains durable, order moves to `needs_stock_resolution`, shortfall and open reconciliation issue are recorded.
- **Root cause:** incomplete exception handling for the documented missing-group case (`_find_group_for_update` raises `NotFoundError`, while `mark_captured` returns `"missing"`).
- **Correction:** `fulfil_captured` now catches `(ConflictError, NotFoundError)` and runs the same durable shortfall/order-status/reconciliation-issue path.
- **Regression test:** `tests/test_commerce_domain.py::test_capture_without_reservation_group_records_shortfall_and_keeps_paid`.
- **Verification:** regression test passed in targeted and full suite.

### AUD-02 — High — Unpaid order cancellation failed after reservation expiry
- **File/function:** `apps/l3/checkout/cancel_services.py::cancel_order`.
- **Violated requirement:** approved pre-payment cancellation must cancel the order/intent and release stock; an already-expired or already-released reservation is not an error condition for cancellation.
- **Reproduction:** create unpaid order with reservation, expire the reservation via `inventory.services.expire_due_reservations`, then call `checkout.services.cancel_unpaid_order`.
- **Observed:** `release_reservation` raised `ConflictError` because the group was `expired`; transaction rolled back, so order and intent were not cancelled and stock status remained stale.
- **Expected:** cancellation succeeds, intent is cancelled, order is cancelled and `stock_status=released`; no double release occurs.
- **Root cause:** cancellation treated only `NotFoundError` as benign and did not account for terminal reservation states `expired`/`released`.
- **Correction:** catch `ConflictError`, inspect latest reservation group, and accept only `released`/`expired` as already-released; other states still raise.
- **Regression test:** `tests/test_commerce_domain.py::test_cancel_unpaid_order_after_reservation_expiry`.
- **Verification:** regression test passed in targeted and full suite.

### AUD-03 — Medium — Fractional money and quantity inputs silently truncated
- **Files/functions:** `apps/l0/core/money.py` (new shared parser); `apps/l2/payments/services.py::create_intent`, `::record_settlement`; `apps/l2/orders/services.py::_money`, `::create_order`; `apps/l3/cart/services.py::_quantity`, `::update_quantity`; `apps/l2/catalog/services.py::_validate_price`; `apps/l2/inventory/services.py::_positive_int`, `::_signed_int`.
- **Violated requirement:** canonical integer-Rial money and whole-number quantities; no silent rounding/truncation of financial or stock inputs.
- **Reproduction:** pass `1000.5` or `1.5` to the affected service inputs; Python `int()` converted them to `1000`/`1`.
- **Observed:** fractional amounts/quantities could be accepted and silently changed.
- **Expected:** reject non-integer numeric types and fractional strings with `ValidationError`.
- **Root cause:** permissive `int(value)` parsing without exact-integer validation.
- **Correction:** added `parse_integer(value, field, minimum=...)` which accepts only exact `int` or whole decimal strings and rejects booleans/floats/other types; all listed parsers now use it. Catalog publication validation also rejects non-multiple-of-10 sale prices as defense in depth.
- **Regression test:** `tests/test_commerce_domain.py::test_fractional_money_and_quantity_inputs_are_rejected` (covers cart add/update, catalog price, payment intent, order line, settlement gross).
- **Verification:** regression test passed in targeted and full suite.

### AUD-04 — Medium — Test provider row could be created/enabled outside test/debug runtime
- **File/function:** `apps/l2/payments/services.py::ensure_test_provider`.
- **Violated requirement:** TestGateway/test-provider isolation from production; production must not be able to enable or seed the test provider accidentally.
- **Reproduction:** call `ensure_test_provider(enabled=True)` when `gateways.test_adapter_available()` is false.
- **Observed:** prior implementation wrote/enabled the `test` provider row without checking adapter availability; gateway lookup still blocked payment, but provider state could be created in production runtime.
- **Expected:** refuse with `UnavailableError` when test adapter is not available.
- **Root cause:** missing runtime gate in provider seeding helper.
- **Correction:** `ensure_test_provider` now raises `UnavailableError` unless `gateways.test_adapter_available()` is true.
- **Regression test:** assertion added to `tests/test_commerce_domain.py::test_provider_toggle_and_production_gates`.
- **Verification:** regression test passed in targeted and full suite; production-settings check above also blocked gateway.

### AUD-05 — Low observation — Catalog admin superuser bypass
- `apps/l2/catalog/admin.py::_cap` permits Django `is_superuser` in addition to capability lookup, while `identity.capabilities.can` intentionally never treats `is_superuser` as a capability. This is consistent with Django's owner/break-glass superuser semantics and does not grant normal staff or customers capabilities; all non-superuser staff/admin flows are capability-tested (owner has owner role, content editor cannot publish/manage attributes, customers cannot enter admin). No authorization bypass was reproduced for a non-superuser. Left unchanged as documented Django superuser break-glass behavior; no open critical authorization defect.

## 5. Security findings and boundaries

- Authentication/throttle: Flask/Django login path uses `ModelBackend`, login attempt middleware records failures and resets on success; Redis outage/recovery check passed with PostgreSQL fallback (`tools/redis_outage_throttle_check.py`: `"passed": true`, `"failures": []`; 429 lockout preserved during Redis outage, recovery login 302).
- MFA boundary: production `manage.py check --deploy --settings=config.settings.production` exits 1 with only the intentional `observability.E003`; production `/admin/` gate remains active; no alternative admin URL/API bypass found; development/test remain usable.
- Sensitive data: audit/redaction utilities and secret scan passed (`Secret scan passed (312 files checked)`). No raw passwords/tokens added to audit/outbox payloads in changes.
- Media/audit/outbox security and append-only triggers: existing A1.1/A2/A3 tests and migration evidence remain in place; no change weakened them.

## 6. Database, migrations, and concurrency evidence

- Migration drift: `manage.py makemigrations --check --dry-run` -> `No changes detected`.
- Disposable PostgreSQL commerce migration forward/reverse/reapply passed on `aip_commerce_audit_e2e`:
  - full forward migration OK;
  - `payments zero`, `cart zero`, `orders zero` unapply OK;
  - full reapply OK.
- PostgreSQL schema guards remain enforced by migrations/triggers/constraints; prior migration inventory evidence: 12 commerce tables, 8 triggers, 222 constraints, 66 indexes (clean reverse/reapply). No migration was edited in this audit.
- PostgreSQL concurrency suite (`tests/test_commerce_concurrency.py`, real PostgreSQL, barrier-aligned independent connections) passed in full suite: concurrent checkout oversell guard, duplicate checkout single order, concurrent initiation single active attempt, duplicate callbacks single capture, conflicting key reuse single winner.
- Failure-injection tests (`tests/test_commerce_domain.py`) passed: checkout rollback, capture persists through stock shortfall, missing reservation group shortfall, cancellation after expiry, unknown/timeout reconciliation, amount/reference mismatch, settlement idempotency, DB trigger/constraint guards.

## 7. Browser verification

All browser runs used real Django development server, real PostgreSQL disposable database, real Redis, and Playwright/Chromium-based local browser; viewport simulation is not physical-device testing. Temporary audit databases and seed files were removed after runs.

- **A4 commerce browser** (`tools/commerce_browser_check.mjs`, fresh disposable `aip_commerce_audit_e2e`, `127.0.0.1:8012`):
  - `passed: true`, `workflowSteps: 34`, `viewportCases: 90`, `failures: []`, `consoleErrors: []`, `pageErrors: []`, `failedRequests: []`, `badResponses: []`.
  - Covers fa RTL/en LTR login, product, cart, quantity update, cart-does-not-reserve, checkout review/submit/idempotency/conflict, payment initiation, forged/duplicate callbacks, server verification/capture, separate stock commitment, order history/detail snapshots, invalid/archived product, unauthorized order, stock shortfall after capture; 10 viewport widths 320–1440.
  - Artifacts updated under `docs/reports/artifacts/a4-browser/`.
- **A2 catalog browser** (`tools/catalog_browser_check.mjs`, fresh disposable `aip_audit_e2e`, `127.0.0.1:8017`):
  - `passed: true`, `workflowSteps: 13`, `viewportCases: 18`, `failures: []`.
  - Artifacts updated under `docs/reports/artifacts/a2-browser/`.
- **A3 inventory browser** (`tools/inventory_browser_check.mjs`, same disposable DB, `127.0.0.1:8018`):
  - `passed: true`, `workflowSteps: 24`, `viewportCases: 52`, `failures: []`, `consoleErrors: []`, `failedRequests: []`, `badResponses: []`.
  - Artifacts updated under `docs/reports/artifacts/a3-browser/`.
- A1 shell browser workflow was not rerun in this pass because no A1 UI/auth source changed; prior A1 evidence remains in existing reports/artifacts.

## 8. Quality and operational checks

Run after final source change unless noted:

| Check | Result |
| --- | --- |
| Full pytest | **182 passed, 0 failed, 0 skipped, 0 errors** (exit 0; collected 182) |
| Targeted commerce domain tests | 18 passed (including 3 new regression tests) |
| Ruff | All checks passed (exit 0) |
| MyPy | Success: no issues found in 163 source files (exit 0) |
| Import-linter | 17 contracts kept, 0 broken (exit 0) |
| Django system check | No issues (exit 0) |
| Production deploy check | Exit 1 only with intentional `observability.E003` MFA issue |
| Migration drift | No changes detected (exit 0) |
| Disposable commerce migration forward/reverse/reapply | Passed |
| Secret scan | Passed (312 files) |
| pip-audit | Exit 0, no known vulnerabilities |
| npm audit --audit-level=high | Exit 0, 0 vulnerabilities |
| Frontend build (`npm run build`) | Exit 0 |
| Frontend validation (`npm run validate`) | Passed (40 templates, CSS/JS bundles) |
| Docs validators (`A02`, `A04`, `A05`, `A4`) | All exit 0 (0 structural errors; expected stage warnings unchanged) |
| Docker Compose services | PostgreSQL, Redis, web, worker, scheduler healthy |
| Web `/healthz`, `/readyz` | 200, 200 |
| Worker ping | `pong`, 1 node online |
| Beat activity | Scheduler logs show repeated heartbeats and `drain-outbox` dispatch |
| Redis outage/recovery | `passed: true`, failures `[]` |
| Real-worker outbox integration | Covered by `tests/test_worker_integration.py` in full pytest (exit 0) |
| Commerce/catalog/inventory browser workflows | Passed as listed above |

Remote GitHub Actions was not executed; only local execution and workflow inspection were performed.

## 9. Open decisions, production blockers, and remaining technical debt

- Production checkout/payment flags remain false by design; no live provider is enabled or claimed.
- Open decisions unchanged: ODD-02 shipping, ODD-03 refunds/DOA, ODD-04 tax, ODD-17/26 currency display/functional currency, ODD-18 BalePay, ODD-28 Zarinpal IRT/verify; plus other approved open decisions in the register.
- Production blockers: MFA `/admin/` gate (`observability.E003`), unresolved provider contracts, unresolved refund/DOA/shipping/tax/accounting policies.
- Remaining debt/notes: catalog admin superuser break-glass bypass documented above; automatic reconciliation does not recover `unknown` attempts with no provider authority (requires operator resolution by design); reservation expiry updates inventory group but order stock status is normalized by cancellation/payment shortfall flow rather than cross-module task.

## 10. Final acceptance verdict

**Accepted for A1.1–A4 scope, with four genuine defects corrected and regression-tested (AUD-01..AUD-04), zero unresolved critical security, payment-integrity, or inventory-integrity defects found, and all final local quality, migration, concurrency, worker, outage, browser, and documentation checks passing after the final source change.** Production remains intentionally blocked by MFA and unresolved business/provider decisions. No A5 work, commit, push, or deploy was performed. Await independent review.


## A5 Addendum (2026-12-18)

AUD-01 through AUD-05, reservation-expiry/order consistency, and unknown-payment resolution were re-verified in A5. Details and regression evidence are in `docs/reports/MASTER_A1_A5_HARDENING_REPORT.md`. The ADR-012 multiple-of-10-Rial catalog price rule is preserved as approved policy; ODD-17 and ODD-26 remain open. Full A5 regression: 198 passed, 0 failed.
