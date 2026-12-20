# Master A7 Acceptance Closure Report

## Final verdict

**A7 IMPLEMENTED WITH EXPLICIT OWNER/RELEASE GATES**

A7 technical acceptance hardening passed locally: browser E2E, true PostgreSQL concurrency, split-role private DB isolation, migration reverse drill, query/export performance measurements, full regression, static/security/docs/dependency checks, and reports. The verdict is not `A7 IMPLEMENTED AND VERIFIED` without qualification because explicit owner decisions (ODD-03/04/11/14/23/24/25/26/27) and release gates (public production blocked by A6 residual Debian 13 HIGH CVEs and private ledger Stage 1 risk acceptance ODD-27) remain open by design. No policy was invented to close them.

## Branch and commits

- Branch: `phase/a7-business-os-2026-12-20`
- Baseline A6 tip: `95ab3d461b85ed19d0806776750204179422ebdb`
- Existing A7 implementation commit: `83f27270a9a8878b1742588baf40a44240f74b6c`
- Existing A7 docs commit: `20ea6c40d8eaa7d60e5c4cbff31e00355cfbfbb2`
- Hardening code/tests/tools/CI/reports commit: recorded in the addendum below after push (on top of `20ea6c4`)
- Remote CI verification: recorded in the addendum below for the exact pushed SHA(s)
- No A8 work, no merge to `main`, no deployment, no real customer/animal/payment/financial data.

## Scope delivered in this closure

### New/updated code and tooling

| File | Purpose |
| --- | --- |
| `apps/l4/accounting/services.py` | Wrap public `post_entry` and `reverse_entry` in `transaction.atomic()` so outbox publish is atomic for direct callers (bug found by concurrency test) |
| `templates/livestock/manage_list.html` | Add optional supplier price input `#lb-price` already accepted by view |
| `tests/test_a7_concurrency.py` | 3 true PostgreSQL two-thread concurrency tests |
| `tests/test_a7_private_isolation.py` | 3 split-role DB/router/actual-connection/fail-closed tests |
| `tests/test_a7_performance.py` | 3 query-count/export/bounded-memory tests; writes `a7-query-performance.json` |
| `tools/a7_migration_reverse_drill.py` | Dedicated `aip_a7_drill` forward/reverse/reapply + integrity probe + drift check |
| `tools/a7_browser_check.mjs` | Dedicated 9-step Playwright A7 workflow with RTL/LTR matrix and axe |
| `tools/seed_a7_e2e.py` | Deterministic synthetic accounts/products/sentinels; resets synthetic owner MFA for repeatable enrollment |
| `tools/a7_browser_db_setup.py` | Idempotent disposable private browser database/role provisioning |
| `tools/a7_e2e_helper.py` | Read-only state helper for breeding, claim, accounting assertions |
| `.github/workflows/ci.yml` | Quality job adds A7 migration drill + artifact upload; browser job adds private DB setup, A7 seed/browser run, private env vars, and `a7-browser-ci` artifact upload; new tools added to Ruff list |

### Reports and evidence

- `docs/reports/A7_BROWSER_E2E_ACCEPTANCE_REPORT.md` — 9 steps, 40 viewport cases, 8 axe runs, 0 failures; artifact `docs/reports/artifacts/a7-browser-local/` (`results-a7.json`, `A7_BROWSER_REPORT.md`, 46 PNG screenshots ignored by git and uploaded in CI).
- `docs/reports/A7_POSTGRES_CONCURRENCY_REPORT.md` — 3/3 passed on PostgreSQL 18.7.
- `docs/reports/A7_PRIVATE_DATABASE_ISOLATION_REPORT.md` — 3/3 passed with dedicated non-superuser roles and actual Django connections.
- `docs/reports/A7_MIGRATION_REVERSIBILITY_REPORT.md` — 32 tables, 12 triggers, 11 functions, sequence: forward -> 0/0/0/absent -> restored; `REVERSAL_OK`; drift 0; artifact `docs/reports/artifacts/a7-migration-reverse-drill.json`.
- `docs/reports/A7_QUERY_AND_EXPORT_PERFORMANCE_REPORT.md` — measured query counts, constant report data queries, bounded export memory/time; artifact `docs/reports/artifacts/a7-query-performance.json`.
- `docs/reports/A7_FINAL_SECURITY_AND_DATA_INTEGRITY_AUDIT.md` — consolidated static/dynamic security and integrity evidence, findings, gates, residual risks.

## Executed local verification (final tree before commit)

Environment: Windows `win32`, Git Bash, Python `3.14.11`, Node `v24.21.0`; disposable PostgreSQL 18.7 (`aip_a7_pg`, `127.0.0.1:12448`) and Redis 8 (`aip_a7_redis`, `127.0.0.1:12449`); browser Edge `159.0.4402.72`, axe-core `4.10.3`. Owner/A5 containers untouched.

| Check | Command | Result |
| --- | --- | --- |
| Full regression | `.venv/Scripts/python.exe -m pytest -q` (test env) | exit `0`, 251 tests collected, all passed |
| New concurrency | `pytest tests/test_a7_concurrency.py -q` | 3 passed (included in full run) |
| New private isolation | `pytest tests/test_a7_private_isolation.py -q` | 3 passed (included in full run) |
| New performance | `A7_PERF_ARTIFACT=docs/reports/artifacts/a7-query-performance.json pytest tests/test_a7_performance.py -q` | 3 passed; artifact regenerated |
| Migration drill | `python tools/a7_migration_reverse_drill.py --out docs/reports/artifacts/a7-migration-reverse-drill.json` | exit `0`, `passed: true` |
| Browser E2E | `node tools/a7_browser_check.mjs --base-url http://127.0.0.1:8011 --out-dir docs/reports/artifacts/a7-browser-local --seed-file a7-e2e-seed.json` | `passed: true`; 9 steps, 40 viewport cases, 8 axe, 0 failures |
| Compileall | `python -m compileall -q apps config tools` | exit `0` |
| Django check | `manage.py check --settings=config.settings.test` | no issues |
| Migration drift | `manage.py makemigrations --check --dry-run --settings=config.settings.test` | No changes detected |
| Production deploy check | `manage.py check --deploy --fail-level ERROR` with CI-equivalent env (`REDIS_URL`, MFA enforced) | no issues |
| Ruff | `ruff check <apps config tests listed tools incl new A7 tools>` | All checks passed |
| MyPy | `mypy apps config` | Success: no issues found in 295 source files |
| Import-linter | `lint-imports --no-cache --no-logo` | 28 kept, 0 broken |
| Secret scan | `python tools/scan_secrets.py` | passed (533 files checked before new reports; no secrets in new files) |
| Frontend validation | `npm run validate` | passed (88 templates, CSS/JS bundles) |
| Docs validators | `validate_docs_a02/a04/a05/a4.py` | all exit `0`; A0.2/A0.4/A0.5 structural errors 0 (4 pre-existing implementation-after-doc warnings) |
| Python dependency audit | `pip-audit` | No known vulnerabilities found |
| Node dependency audits | `npm audit --omit=dev --audit-level=high`; `npm audit --audit-level=high` | found 0 vulnerabilities (both) |

## Honest limitations and not-tested items

- Browser screenshots were not manually reviewed by a human designer in this run; automated assertions, overflow checks, and axe were used. CI runs the workflow with pinned Playwright Chromium and uploads `a7-browser-ci` artifacts.
- Local browser used system Edge fallback; local screenshots are gitignored and regenerated in CI.
- `A7_FINAL_SECURITY_AND_DATA_INTEGRITY_AUDIT.md` notes support access to an unshared saved report returns generic `400` (no data rendered); accepted as non-leaking denial, future API consistency item.
- Reporting dashboard issues 130 queries; detail/report data queries are constant and bounded. Left as an optimization follow-up, documented.
- HTTP export path was measured with 100 synthetic expenses/8 report rows; 5000-row bounded memory was measured on direct serializers, not HTTP end-to-end.
- Stage 1 private ledger residual risk (web process holds both DB credentials) and worker/scheduler credential exclusion are not tested on a live deployed stack; ODD-27 remains open. Public production remains blocked by open ODDs and residual unfixed Debian 13 HIGH CVEs from A6.
- No live AI/GSC providers, real payment providers, shipping module, or A8 scope were added.

## Addendum — remote commit and CI verification

Pending after push. This addendum will record the hardening commit SHA, remote branch tip, GitHub Actions run ID/URL, per-job conclusions, and any follow-up documentation commit SHA/run.
