# A7 Final Security and Data Integrity Audit

## Scope and method

A7 Business OS acceptance hardening: livestock passport, breeding management, DOA/support intake, double-entry accounting and reconciliation, reporting/BI exports, private ledger isolation foundation, router/alias gates, outbox consumers, migrations/SQL triggers, dependencies, and browser-visible behavior. Evidence combines static contract checks, local real-PostgreSQL integration tests, concurrent threads, migration reverse/reapply, export measurements, and a dedicated Playwright browser run on synthetic data only.

No A8 work, real customer/animal/payment/financial data, production deployment, or merge to `main` was performed. ODD-03/04/11/14/23/24/25/26/27 remain open.

## Static and dependency checks (executed on final code)

| Check | Result |
| --- | --- |
| `python -m compileall -q apps config tools` | pass |
| `manage.py check --settings=config.settings.test` | System check identified no issues |
| `manage.py check --deploy --fail-level ERROR` (production settings with CI-equivalent env including `REDIS_URL`) | System check identified no issues |
| `manage.py makemigrations --check --dry-run` | No changes detected |
| Ruff (apps, config, tests, listed tools incl. new A7 tools) | All checks passed |
| MyPy `apps config` | Success: no issues found in 295 source files |
| Import-linter | 28 contracts kept, 0 broken |
| `tools/scan_secrets.py` | passed (533 files checked before new report/artifact additions) |
| Docs validators A0.2, A0.4, A0.5, A4 | passed (A0.2/A0.4/A0.5 structural errors 0; 4 pre-existing warnings for implementation files present after documentation stage) |
| `npm run validate` | Frontend validation passed (88 templates, CSS/JS bundles) |
| `pip-audit` | No known vulnerabilities found |
| `npm audit --omit=dev --audit-level=high` | found 0 vulnerabilities |
| `npm audit --audit-level=high` | found 0 vulnerabilities |
| Full `pytest -q` | exit `0`, 251 tests collected |

Note: secret scan was run before this closure report and new report files were added; the reports contain no credentials or secrets, and CI runs the same secret scan on the committed tree.

## Authorization and privacy evidence

- **Anonymous:** six A7 management/private routes redirect to login; DOA evidence request is denied (`302`/`403`/`404`) in browser.
- **Customer:** cannot access livestock, breeding, accounting, or private ledger management (`403`); can view public passport (`200`) and own DOA claim/evidence (`200` with `Cache-Control: no-store`); another customer receives `404` for claim and evidence; anonymous evidence is denied.
- **Support:** allowed support/reporting view routes only; cannot access livestock management (`403`), private ledger (`403`), accounting routes (`403` per server tests), report exports (`403`), and unshared saved report (browser gets generic `400` denial with no report rows rendered).
- **Accountant:** can manage/reverse accounting and reporting within capabilities; cannot access private ledger.
- **Owner:** has all A7 capabilities including `private_ledger.access`; private ledger requires role + capability + MFA session + recent password re-auth + enabled gate + ready isolated alias; wrong re-auth password shows form error and does not grant access.
- **Administrator:** lacks all `accounting.*` capabilities and has no private ledger access; server tests assert 403 on accounting/private routes.
- **Public passport:** explicit allowlist; browser verifies public observation and public parameter (`24.5`) appear while supplier ref, supplier price, internal note, internal observation, product UUID, batch UUID, and evidence filename are absent from public HTML and from staff-management leakage checks.
- **Accounting privacy:** browser verifies posted entry detail shows no edit inputs; accounting dashboard shows ODD-23/revenue policy gate text and does not claim verified profit; helper confirms zero order-created revenue entries.
- **Reporting:** every report enforces capabilities server-side; filters are allowlisted dates; invalid date returns `400`; CSV neutralizes formula prefixes (`=`, `+`, `-`, `@`); XLSX stores hostile values as inline strings; PDF signature/EOF valid; exports require attachment disposition and `nosniff`.
- **Private ledger audit metadata:** tests assert no `amount` text in private ledger audit metadata.

## Database integrity evidence

- **Split-role private DB isolation:** tests provision disposable business/private databases and dedicated non-superuser roles; business role is denied SELECT/INSERT/UPDATE/DELETE/CREATE on private tables; private role cannot access business DB and cannot CREATE; no cross-database FK is possible; router and actual Django alias connections use distinct roles/databases; missing/reused alias and gate-disabled fail closed; see `A7_PRIVATE_DATABASE_ISOLATION_REPORT.md`.
- **True concurrency:** two threads with independent connections race same-source accounting posting (one entry, two lines), breeding sale-ready handoff (one pool, one intake movement, quantity 12, retry idempotent), and duplicate outbox delivery (one processed marker, one balanced entry; replay safe); see `A7_POSTGRES_CONCURRENCY_REPORT.md`.
- **Bug fixed:** public `accounting.services.post_entry` and `reverse_entry` now open their own `transaction.atomic()` blocks so outbox publishing works atomically for direct callers; this was found by the real-thread test.
- **Migration reversibility:** all 6 reverse steps drop 32 A7 tables, 12 accounting triggers, 11 functions, and the entry sequence to zero; reapply restores them; integrity probe confirms immutable entry UPDATE is blocked and reversal prints `REVERSAL_OK`; drift check exit 0; see `A7_MIGRATION_REVERSIBILITY_REPORT.md`.
- **Accounting triggers:** append-only guards, deferred balanced-entry and minimum-line checks, reversal target/mirroring guards, functional-currency guards, expense/snapshot immutability, supplier-invoice financial immutability, ledger-config non-deletion; all restored on reapply and covered by existing A7 tests.
- **Performance:** detail pages and report data have constant query counts as history rows grow; export serializers are bounded memory; reporting dashboard 130-query count is noted as an optimization item; see `A7_QUERY_AND_EXPORT_PERFORMANCE_REPORT.md`.

## Findings, changes, and disposition

| Finding | Severity | Disposition |
| --- | --- | --- |
| `post_entry`/`reverse_entry` required caller atomic block for outbox publish | High (correctness/atomicity) | Fixed in `apps/l4/accounting/services.py`; concurrency test passes |
| Livestock management template lacked supplier-price input accepted by view | Low (browser workflow blocker) | Added `#lb-price` / `supplier_price_rial` in `templates/livestock/manage_list.html`; existing service tests pass |
| Seed reused one product for unit-tracked animals and pool-tracked breeding, causing inventory tracking-mode conflict | Low (test fixture) | Seed now creates separate `A7-E2E-SHRIMP` and `A7-E2E-BREED` products; browser passes |
| Support access to unshared saved report returns generic HTTP `400` rather than `403`/`404` | Low (information disclosure risk assessed) | Verified no report rows/data rendered; accepted as non-leaking generic denial; recorded here for future API consistency cleanup |
| Reporting dashboard issues 130 queries | Medium (performance hygiene) | Measured and documented; detail/report data queries are constant and bounded; left as explicit optimization follow-up, not a release blocker for this A7 closure |
| PDF export replaces non-ASCII with `?` | Low (existing limitation) | Documented in A7; fixed in A7.1 with embedded Vazirmatn font, Persian shaping and RTL bidi (`docs/reports/A7_1_POST_ACCEPTANCE_HARDENING_REPORT.md`) |
| `npm audit`/`pip-audit` clean on locked dependencies | Info | Clean at check time |

## Preserved owner/release gates and residual risks

- **ODD-03:** DOA compensation remains disabled; browser confirms disabled control and zero compensation; no policy invented.
- **ODD-04:** tax behaviour remains unimplemented/gated.
- **ODD-11:** accounting retention policy remains open.
- **ODD-14:** no private ledger domain models or data; gate enabled only in disposable test/browser environments.
- **ODD-23:** no automatic revenue recognition from orders/payments; dashboard explicitly states policy gate.
- **ODD-24/25:** no invented valuation/COGS or breeding cost/mortality allocation; missing costs create reconciliation issues.
- **ODD-26:** single functional currency IRR; non-IRR postings rejected.
- **ODD-27:** Stage 1 private ledger residual risk remains: web process holds both DB credentials; worker/scheduler credential exclusion is a deployment requirement not tested on a live deployed stack.
- Public production remains not approved: open owner decisions plus residual unfixed Debian 13 HIGH CVEs from A6 and the A7 gates above block release.
- No penetration test or external security review was performed; this is internal engineering acceptance evidence only.
