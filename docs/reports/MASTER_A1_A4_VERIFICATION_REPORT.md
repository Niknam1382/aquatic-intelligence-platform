# Master A1–A4 Verification Report

- **Date:** 2026-12-18
- **Repository:** `D:/GitHub Desktop/aquatic-intelligence-platform`
- **Branch / HEAD:** `main` / `9f685435b9915d6788eb852b43fe45023f438ab1`
- **Worktree:** preserved, uncommitted/untracked; no commit, push, deploy, reset, clean, or branch switch was performed.
- **Scope:** independent regression verification of A1.1, A2, A3, and A4 after the final source change, including shared shell repair, real PostgreSQL migrations, real browser workflows, and quality gates.
- **Verdict:** All locally executable acceptance checks pass with zero failures, zero skipped tests, and zero errors. Remote GitHub Actions, physical devices, and live payment providers were not executed and are not claimed.

## 1. Shared shell regression repair

The eight previously failing tests were fixed at the root cause, not by weakening assertions:

- `templates/base.html` restored the approved shell contract: `<html lang>`/`dir` (RTL for Persian, LTR for English), `data-theme="{{ theme|default:'system' }}"`, `{% block title %}` fallback, and all `seo.*` meta wrapped in `{% if seo %}` so 404/error/customer routes without SEO context render safely.
- A4 cart/account navigation, skip link, reduced-motion behavior, CSP-safe HTMX/Alpine, and theme cookie/toggle behavior were preserved.
- `apps/l0/core/middleware.py` `LanguageCookieMiddleware` sets `django_language` on language-prefixed routes; `apps/l2/payments/views.py` callback redirects to the customer's active language order page.
- `tests/test_catalog_public.py` updated only for the truthful A4 anonymous product-page sign-in message.
- The eight previously failing tests were re-run individually and passed; full suite then passed.

## 2. Final full regression

Command: `.venv/Scripts/python.exe -m pytest -ra` (real PostgreSQL `test_aip`, real Redis, after the final source change).

Result: **179 passed, 0 failed, 0 skipped, 0 errors** (200.49s, exit 0).

A4 test files: `tests/test_commerce_domain.py` 15, `tests/test_commerce_views.py` 10, `tests/test_commerce_concurrency.py` 5 (real PostgreSQL concurrency). All prior A1.1, A2, and A3 test files remain in the passing set, including throttling/Redis fallback, real-worker outbox, outbox archive retention/concurrency, MFA boundary, Pillow media security, catalog domain/DB/media/public/admin, inventory domain/concurrency/failure-injection/admin/queries, and import rules.

## 3. A1.1 regression evidence

- Full suite includes `test_throttle.py`, `test_concurrency.py`, `test_mfa_boundary.py`, `test_worker_integration.py`, `test_retention.py` — all passing.
- Controlled Redis outage/recovery on fresh disposable `aip_a1_redis` (local server 8014): `tools/redis_outage_throttle_check.py http://127.0.0.1:8014` exit 0, `"passed": true`, `"failures": []`. Healthy wrong password 200; outage attempts 1–5 HTTP 200, attempt 6 HTTP 429; `/readyz` degraded with `database=ok`, `cache=unavailable`; after Redis restart wrong password 200 and owner login 302; Redis running.
- Browser shell: normal `{"passed": true, "checks": 9, "failures": []}`; `--english-disabled` `{"passed": true, "checks": 4, "failures": []}`.
- Production MFA gate: `manage.py check --deploy --settings=config.settings.production` exits 1 with only `observability.E003` (MFA for `/admin/` is not implemented); production admin remains blocked by middleware.

## 4. A2 regression evidence

- All A2 catalog tests pass in the full suite (domain, DB, media, public, admin).
- Catalog browser workflow on disposable `aip_a1a3_e2e`: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`; fresh artifacts in `docs/reports/artifacts/a2-browser/`.
- Catalog ownership preserved: no inventory/stock data on public pages; catalog never imports commerce modules; product detail shows authenticated add-to-cart form and anonymous sign-in note.

## 5. A3 regression evidence

- All A3 inventory tests pass in the full suite (domain, concurrency, failure injection, admin, queries).
- Inventory browser workflow on disposable `aip_a1a3_e2e`: `{"passed": true, "workflowSteps": 24, "viewportCases": 52, "failures": [], "consoleErrors": [], "failedRequests": [], "badResponses": []}`; fresh artifacts in `docs/reports/artifacts/a3-browser/`.
- Inventory invariants unchanged; A4 uses inventory services only (`reserve_stock`, `protect_reservation`, `mark_captured`, `commit_reservation`, `release_reservation`, `InventoryShortfall`).

## 6. A4 commerce verification

- Domain/view/concurrency tests: 30 tests passed (15 domain, 10 views, 5 real PostgreSQL concurrency).
- Source audit: `PaymentAttempt.objects.create` appears only in `apps/l2/payments/services.py` inside `initiate`; no checkout/order/view/admin/callback bypass exists. Import-linter enforces 17 contracts, 0 broken.
- Production settings force `AIP_COMMERCE_CHECKOUT_ENABLED = False` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED = False`; `TestGateway` is registered only when the flag is true AND (`TESTING` or `DEBUG`); `zarinpal`/`balepay` are unavailable pending ODD-15/18/28.
- Capture/commit separation verified: verified capture marks order paid and inventory `captured_awaiting_commit`; separate commitment failure leaves order paid, capture persisted, inventory `needs_stock_resolution`, shortfall evidence recorded, no fake refund/reversal.
- Settlement facts idempotent and append-only; no accounting journal/revenue recognition.
- Real Playwright commerce E2E on disposable `aip_commerce_e2e` (real Django, PostgreSQL, Redis, test adapter): `{"passed": true, "workflowSteps": 34, "viewportCases": 90, "failures": [], "consoleErrors": [], "pageErrors": [], "failedRequests": [], "badResponses": []}`. Covers both Persian RTL and English LTR, full cart→checkout→payment→capture→commit→order history/detail flow, duplicate/conflicting idempotency, forged/invalid/duplicate callbacks, unauthorized access, archived/invalid products, invalid quantity, and post-capture stock shortfall, across viewports 320, 360, 375, 390, 430, 768, 1024, 1280, 1440 CSS pixels. Artifacts: `docs/reports/artifacts/a4-browser/` (90 screenshots + `results-commerce.json`).

## 7. Migrations and PostgreSQL

Command: `bash tools/commerce_migration_check.sh aip_a4_mig` on disposable PostgreSQL 18.7 database (dropped after run), exit 0.

- All migrations applied from empty database.
- A4 schema: 12 tables (`cart_cart`, `cart_cartline`, `orders_order`, `orders_orderline`, `orders_ordernote`, `orders_orderstatushistory`, `payments_paymentattempt`, `payments_paymentintent`, `payments_paymentprovider`, `payments_paymentsettlement`, `payments_providercallbacklog`, `payments_reconciliationissue`), 8 triggers, 222 constraints, 66 indexes.
- Representative commerce data inserted through domain services: 1 order, 1 order line, 1 intent, 1 attempt, 1 settlement, 5 commerce outbox events, converted cart, captured order paid.
- PostgreSQL guard SQL rejected order snapshot mutation, payment delete, and payment amount mutation.
- Reverse `payments`, `cart`, `orders` while applied: 0 commerce tables, 0 commerce triggers; catalog 13 tables and inventory 8 tables remained.
- Reapply: 12 tables, 8 triggers, 222 constraints; migration drift `No changes detected`.
- Main development database `aip` was not reversed or destructively modified.

## 8. Quality, security, and frontend checks

- Ruff (apps, config, tests, tools scripts): `All checks passed!`
- MyPy: `Success: no issues found in 163 source files`.
- Import-linter: `Contracts: 17 kept, 0 broken.`
- Django check (test settings): `System check identified no issues (0 silenced).`
- Migration drift: `No changes detected`.
- Secret scan: `Secret scan passed (314 files checked).`
- pip-audit: `No known vulnerabilities found`; npm audit: `found 0 vulnerabilities`.
- Frontend: `npm run build` exit 0; `npm run validate` -> `Frontend validation passed (40 templates, CSS and JS bundles checked).`
- Docs validators: `validate_docs_a02.py`, `validate_docs_a04.py`, `validate_docs_a05.py`, `validate_docs_a4.py` all exit 0.
- CI YAML parsed locally with `npx yaml` exit 0.

## 9. CI status

`.github/workflows/ci.yml` was extended for A4: commerce tests in `pytest -ra`; commerce migration reverse/reapply; Ruff coverage for new tools; `validate_docs_a4.py`; commerce browser seed/run with test-only flags in the browser job; `a4-browser-ci` artifact upload. No critical failure is hidden with `continue-on-error`; the production MFA check failure remains intentional.

**Local execution vs YAML validation vs remote CI:** all results in this report are local executions on the user's Windows machine (Git Bash) or local YAML parsing. **Remote GitHub Actions was not executed.** No remote CI result is claimed.

## 10. Production blockers and limitations

- Production checkout/payment flags remain false. Open decisions: ODD-02 (shipping), ODD-03 (refunds/DOA), ODD-04 (tax), ODD-17/26 (currency), ODD-18 (BalePay), ODD-28 (Zarinpal), plus ODD-29..32 inventory items and MFA.
- No live payment provider, refunds, DOA, accounting, shipping, notifications, guest cart, or A5 hardening was implemented or tested.
- Physical mobile devices were not tested; viewport simulation only. Performance budgets were not measured.
- `resolved_refunded` is unavailable; no fake refund endpoint exists.
- No commit, push, deploy, reset, clean, or branch switch was performed. All changes remain uncommitted/untracked on `main` at `9f685435b9915d6788eb852b43fe45023f438ab1`.

## 11. Final stopping condition

A1.1, A2, A3, and A4 pass independent local regression with zero failures/skips/errors; the shared shell regression is fixed; the complete test-commerce flow from catalog discovery to cart, order, verified capture, and separate inventory commitment is proven under real PostgreSQL transactions, real HTTP requests, real browser interaction, concurrency, retries, callbacks, timeouts, and stock shortfall. Mission A4 is complete for independent architectural review. A5 was not started.
