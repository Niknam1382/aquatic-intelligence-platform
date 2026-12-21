# A7 Browser E2E Acceptance Report

## Status

**PASS locally on the disposable A7 environment.** The dedicated A7 Playwright workflow executed 9 workflow steps, 40 viewport cases, and 8 axe-core WCAG A/AA runs with `0` failures, `0` page errors, and `0` failed requests. CI wiring was added and is verified by the remote CI run recorded in `MASTER_A7_ACCEPTANCE_CLOSURE_REPORT.md`.

This is browser acceptance on synthetic data only. No real customer, animal, payment, or financial data was used. Screenshots were captured for every matrix case but were not independently reviewed by a human designer in this run.

## Environment and command

- Branch: `phase/a7-business-os-2026-12-20`
- Base commit at execution: `20ea6c40d8eaa7d60e5c4cbff31e00355cfbfbb2`
- Host: Windows `win32`, Git Bash, Python `3.14.11`, Node `v24.21.0`
- Browser: Chromium-based Microsoft Edge `159.0.4402.72` (local fallback; CI installs pinned Playwright Chromium)
- axe-core: `4.10.3`
- Disposable databases: business DB `aip_a7_e2e` and private browser DB `aip_private_browser`, private role `aip_private_app`, on disposable PostgreSQL 18.7 at `127.0.0.1:12448`
- Disposable Redis 8 at `127.0.0.1:12449`
- Dev server: `manage.py runserver 127.0.0.1:8011 --noreload --settings=config.settings.development`
- Private ledger gate enabled only for this disposable browser process:
  `AIP_PRIVATE_LEDGER_ENABLED=true`, `PRIVATE_POSTGRES_DB=aip_private_browser`, `PRIVATE_POSTGRES_USER=aip_private_app`, `PRIVATE_POSTGRES_PASSWORD=privpass`

Commands:

```bash
.venv/Scripts/python.exe tmp/a7_create_e2e_db.py
.venv/Scripts/python.exe tools/a7_browser_db_setup.py
.venv/Scripts/python.exe tools/compile_messages.py
.venv/Scripts/python.exe manage.py migrate --noinput --settings=config.settings.development
.venv/Scripts/python.exe tools/seed_a7_e2e.py a7-e2e-seed.json
node tools/a7_browser_check.mjs \
  --base-url http://127.0.0.1:8011 \
  --out-dir docs/reports/artifacts/a7-browser-local \
  --seed-file a7-e2e-seed.json
```

Result summary:

| Metric | Result |
| --- | --- |
| Workflow steps | 9 |
| Viewport cases | 40 |
| axe runs | 8 (all `seriousCount=0`, no violations) |
| Assertion failures | 0 |
| Page errors | 0 |
| Failed requests | 0 |
| Console errors | 7 (all expected `403`/`400` responses from deliberate denial checks; no unexpected errors) |
| Maximum horizontal overflow | 0 px |
| Artifacts | `docs/reports/artifacts/a7-browser-local/results-a7.json`, `A7_BROWSER_REPORT.md`, 46 PNG screenshots (PNG files are gitignored; CI uploads them) |

## Workflow coverage (real pages, forms, permissions, server effects)

1. **`anonymous-redirects`** — six A7 routes (`/en/manage/livestock/`, `/breeding/`, `/support/`, `/accounting/`, `/reports/`, `/owner/ledger/`) redirect anonymous users to login.
2. **`owner-mfa-enrollment`** — owner logs in through the real login form, enrolls TOTP at `/en/account/mfa/setup/` with a generated valid code, receives 10 recovery codes, and the secret is absent from the page after enrollment.
3. **`private-ledger-owner-mfa-reauth`** — support user gets `403` on `/owner/ledger/`; owner without recent re-auth is redirected to `/owner/ledger/reauth/`; wrong password shows the form error and does not grant access; correct password opens the status page with `private_ledger` and `ODD-14` markers and no amount text; axe run passed.
4. **`breeding-sale-ready-idempotent`** — owner creates livestock batch with private supplier/price/note, registers an animal, records internal and public observations and parameters, publishes a public passport; public passport contains public observation and `24.5` parameter and does not contain supplier, supplier price, internal note, internal observation, product UUID, batch UUID, or evidence filename. Customer cannot access management routes (`403`); support cannot access livestock management (`403`). Owner creates breeding colony, cycle, batch, estimate, raw cost, and water log; marks sale ready with quantity `7` twice. State helper confirms `batch_status=sale_ready`, one pool, one intake movement, quantity `7` (no duplicate pool or movement).
5. **`support-doa-private-evidence-no-compensation`** — customer submits a real DOA claim form with a PNG evidence upload; evidence link downloads `200` with `Cache-Control: no-store`; another customer gets `404` for claim and evidence; anonymous evidence request is denied; support staff adds an internal note, records a `review_noted` decision, sees the no-compensation message and disabled compensation control; state helper confirms status `reviewed`, one decision, zero compensation, one evidence, zero DOA journal entries; internal support note is not visible to customer.
6. **`accounting-posting-reversal-no-revenue`** — accountant seeds the chart of accounts, records a `43210` operating expense and posts it, opens the first journal entry and verifies debit `1000`/credit `6000`/total `43210` and absence of posted-entry edit inputs, then reverses it with a reason; state helper confirms reversals and zero order-created revenue entries; dashboard shows the ODD-23/revenue policy gate text and does not claim verified profit; customer gets `403` on accounting routes.
7. **`reporting-build-save-snapshot-exports`** — accountant builds `operating_expenses`, saves a named report, opens it, creates a snapshot, runs an operating-expense scenario showing the deterministic "not a financial forecast" limitation, invalid date filter returns `400`, CSV/XLSX/PDF exports return `200` with attachment disposition and valid signatures/content; support sees the reports dashboard but gets `403` on export and a non-200 (`400`, generic denial) for the unshared saved report with no report rows leaked.
8. **`browser-viewport-matrix`** — widths `375`, `390`, `768`, `1280` for public passport in English LTR and Persian RTL, owner management pages (`livestock`, `breeding`, `accounting`, `reports`) in English LTR, and the same owner pages in Persian RTL: 40 cases, all `HTTP 200`, correct `lang`/`dir`, `h1` present, zero overflow.
9. **`owner-management-route-access`** — owner gets `200` on all five A7 management routes.

Axe runs: `private-ledger-status`, `passport-public-en`, `breeding-batch`, `support-manage-claim`, `accounting-dashboard`, `reporting-scenario`, `passport-public-fa`, `livestock-manage-fa`.

## Tooling and deterministic setup

- `tools/a7_browser_db_setup.py` idempotently creates the disposable private browser DB and non-superuser role from admin credentials; it refuses missing variables and business/private user reuse.
- `tools/seed_a7_e2e.py` creates deterministic synthetic accounts, two separate catalog products (unit-tracked livestock product and pool-tracked breeding product to respect inventory tracking mode), sentinels, and removes only the synthetic owner's MFA device so TOTP enrollment is repeatable. No private ledger business data is seeded.
- `tools/a7_e2e_helper.py` is read-only and prints JSON state for breeding, claim, and accounting assertions.
- `templates/livestock/manage_list.html` now includes the optional `supplier_price_rial` input (`#lb-price`) that the existing view already accepted.
- `tools/a7_browser_check.mjs` writes machine-readable `results-a7.json` plus human `A7_BROWSER_REPORT.md`.

## CI wiring

`.github/workflows/ci.yml` catalog-browser job now sets `AIP_PRIVATE_LEDGER_ENABLED=true`, `PRIVATE_POSTGRES_DB=aip_private`, `PRIVATE_POSTGRES_USER=aip_private_app`, `PRIVATE_POSTGRES_PASSWORD`; creates the disposable private browser database before server start; seeds A7 accounts/data; runs `tools/a7_browser_check.mjs --out-dir docs/reports/artifacts/a7-browser-ci`; and uploads `a7-browser-ci` in the browser artifacts. The quality job runs the A7 migration drill and uploads its artifact.

## Findings and fixes during browser execution

- Fixed selector mismatch in `tools/a7_browser_check.mjs` (`#pa-parameter` vs actual `#pa-param`).
- Fixed an early context close that broke later support assertions.
- Fixed form submission helper to wait for real navigation.
- Fixed anonymous evidence check to use a cookie-free request context.
- Fixed saved-report scope assertion to accept the view's generic `400` denial instead of expecting only `403/404`; verified no rows are rendered.
- Fixed seed reuse of one product for both unit-tracked animal registration and pool-tracked breeding intake, which correctly caused an inventory tracking-mode conflict; seed now creates separate products.
- Fixed the shared A6 accessibility matrix step failing in CI on `net::ERR_ABORTED` for the SVG favicon at three routes (430 px): the favicon was served correctly (HTTP 200 `image/svg+xml`); the harness navigated to the next route while the previous page's favicon request was still in flight. `tools/a11y_check.mjs` now waits for network idle after navigations; a focused regression test covers favicon reference/serving. Fix commit `41491e1`; CI run `50639020327` passed all four jobs.

## Residual limitations

- No manual visual design review was performed; screenshots exist for review.
- Local run used system Edge, not the CI-pinned Playwright Chromium.
- PDF export replaces non-ASCII text with `?` (A7 documented limitation; fixed in A7.1 with embedded Vazirmatn, Persian shaping and RTL bidi — see `docs/reports/A7_1_POST_ACCEPTANCE_HARDENING_REPORT.md`).
- Reporting dashboard page query count is measured at 130 queries; no N+1 on detail pages as history grows (see performance report).
- ODD-03/04/11/14/23/24/25/26/27 remain open; no policy behaviour was added.
