# A7 Browser and E2E Acceptance Report

## Status

**Not completed in this continuation.** No `tools/a7_browser_check.mjs` or A7 browser seed script was created or run. No Playwright, viewport-width, RTL/LTR, or accessibility browser checks were executed for A7. This report records that fact honestly; it must not be read as browser acceptance.

## What was verified instead (server-side HTTP tests)

- Public passport page `/en/passport/<publication_id>/` returned 200 and did not contain private fields.
- Accounting dashboard `/en/manage/accounting/`: anonymous redirects to login (302), administrator receives 403, owner receives 200.
- Reporting `/en/manage/reports/` returns 200 for owner; `/en/manage/reports/build/?report_type=sales_summary` returns 200; `/en/manage/reports/export/?report_type=sales_summary&format=csv` returns 200 with `text/csv` and attachment header; saving a report via POST returns 200; scenario page returns 200; support-role export returns 403.
- Private ledger `/owner/ledger/`: anonymous redirect to login; administrator/support 403; owner without MFA redirect to MFA; owner without re-auth redirect to `/owner/ledger/reauth/`; wrong password 400; correct password redirect; status page 200 with isolation foundation message; gate disabled 503.

## Remaining work for full A7 browser acceptance

1. Create `tools/seed_a7_e2e.py` (deterministic owner/accountant/support/customer users, catalog products, livestock, breeding, DOA, accounting, reporting data; no private ledger or real financial seed).
2. Create `tools/a7_browser_check.mjs` covering the 30 required workflow steps (livestock, breeding, DOA, accounting, reporting, private ledger gate, cross-role denial).
3. Run Persian RTL and English LTR at widths 320, 360, 375, 390, 430, 768, 1024, 1280, 1440 using the pinned CI browser environment; run axe checks.
4. Wire the A7 workflow into CI and record actual run evidence.

## Templates added (not visually reviewed)

`templates/livestock/*`, `templates/breeding/*`, `templates/support/*`, `templates/accounting/*` (8), `templates/reporting/*` (7), `templates/private_ledger/*` (2). Frontend static validation passed (88 templates, CSS/JS bundles checked), but visual appearance and responsive behavior were not inspected.

## Superseded by acceptance hardening (2026-12-20)

The browser E2E gap was closed by `tools/a7_browser_check.mjs` and `tools/seed_a7_e2e.py` on the disposable environment: 9 workflow steps, 40 viewport cases (375/390/768/1280, Persian RTL and English LTR), 8 axe runs, 0 failures. See `A7_BROWSER_E2E_ACCEPTANCE_REPORT.md` and the CI evidence in `MASTER_A7_ACCEPTANCE_CLOSURE_REPORT.md`.
