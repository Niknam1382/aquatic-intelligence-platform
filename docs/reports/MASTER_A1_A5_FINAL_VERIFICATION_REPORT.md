# Master A1.1–A5 Final Verification Report

**Date:** 2026-12-18  
**Branch / HEAD:** `main` / `9f685435b9915d6788eb852b43fe45023f438ab1`  
**Git:** no commit, no push, no reset, no clean, no branch switch; all local changes preserved (uncommitted/untracked).  
**Related reports:** `FINAL_STAGING_ACCEPTANCE_REPORT.md`, `MISSION_A5_STAGING_READINESS_REPORT.md`, prior A1.1–A4 reports.

## 1. Summary of verification

| Area | Environment | Result | Evidence |
|---|---|---|---|
| Full Pytest | config.settings.test, real PostgreSQL + Redis | **198 passed, 0 failed, 0 skipped, 0 errors** (210.98 s; first independent run 182.63 s also 198 passed) | `tmp/pytest_final.log` |
| Ruff | project + listed tools incl. new `tools/db_roles_check.py` | pass | command below |
| MyPy | apps, config | 168 source files, no issues | command below |
| Import-linter | architecture contracts | 17 kept, 0 broken | command below |
| Django checks | test settings | 0 issues | command below |
| Production deploy check | production settings, MFA enforced | 0 issues | command below |
| Migration drift | `makemigrations --check --dry-run` | no changes | command below |
| Secret scan | 339 files | passed | `tools/scan_secrets.py` |
| pip-audit | locked Python deps | no known vulnerabilities | command below |
| npm audit | locked Node deps | 0 vulnerabilities | command below |
| Frontend build/validate | 44 templates | passed | `npm run validate` |
| Docs validators | A0.2, A0.4, A0.5, A4/A5 | passed | tools below |
| Compose config | dev and staging (+ local override) | valid | `docker compose ... config -q` |
| CI workflow YAML | `.github/workflows/ci.yml` | parsed with PyYAML (`YAML_OK`) | temp parser |
| Remote GitHub Actions | — | **not executed** (uncommitted source, no push) | disclosure |
| Browser A1 shell + English-disabled | isolated DB, Chrome 159 + playwright-core 1.66.0 | passed (9 + 4 cases) | `docs/reports/artifacts/a5-acceptance/a1-shell*/` |
| Browser A2 catalog | isolated DB | passed (13 steps, 18 viewport cases) | `.../a2-catalog/results-catalog.json` |
| Browser A3 inventory | isolated DB | passed (24 steps, 52 viewport cases) | `.../a3-inventory/results-inventory.json` |
| Browser A4 commerce | isolated DB, TestGateway E2E profile | passed (34 steps, 90 viewport cases) | `.../a4-commerce/results-commerce.json` |
| Browser MFA + dashboard | isolated DB, `AIP_MFA_ENFORCED=true` | passed (18 steps, 8 viewport cases) | `.../mfa-browser/results-mfa.json` |
| Staging Compose run | separate project, internal network, loopback web port | healthy web/worker/DB/Redis; Beat active | `FINAL_STAGING_ACCEPTANCE_REPORT.md` §4–6 |
| Staging degradation | Redis stop/restart; worker stop/restart | degraded → recovered | §15 |
| DB role SQL tests | disposable DB + live staging stack | passed | `docs/reports/artifacts/a5-acceptance/db-roles-check.json` |
| Backup / restore + key file | disposable DBs + media, separate key directory | passed + 6 negative checks | `docs/reports/artifacts/a5-acceptance/backup-restore-check.json` |
| Staging load test | Gunicorn staging, loopback, empty DB | 0 errors at c=1/4/8; 51.25/168.79/175.02 RPS; p95 33.45/41.67/81.30 ms | `docs/reports/artifacts/a5-acceptance/load-staging.json` |

Commands used for the final static checks:

```bash
.venv/Scripts/ruff.exe check apps config tests tools/compile_messages.py tools/scan_secrets.py \
  tools/seed_inventory_e2e.py tools/inventory_migration_seed.py tools/seed_commerce_e2e.py \
  tools/commerce_migration_seed.py tools/validate_docs_a4.py tools/backup_restore.py \
  tools/backup_restore_check.py tools/db_roles_check.py tools/load_test.py
.venv/Scripts/mypy.exe apps config
.venv/Scripts/lint-imports.exe --no-cache --no-logo
.venv/Scripts/python.exe manage.py check --settings=config.settings.test
DJANGO_SETTINGS_MODULE=config.settings.production ... .venv/Scripts/python.exe manage.py check --deploy --fail-level ERROR
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test
```

## 2. Exact final test counts

- **Pytest final run:** `198 passed in 210.98s` — passed 198, failed 0, skipped 0, errors 0.
- **Pytest first independent acceptance run:** `198 passed in 182.63s` — passed 198, failed 0, skipped 0, errors 0.
- MFA tests: 13 (9 in `test_mfa.py`, 4 in `test_mfa_boundary.py`).
- A5 hardening tests: 4 in `test_a5_hardening.py`.
- Audit regression tests in `test_commerce_domain.py`: shortfall without reservation group, cancellation after expiry, fractional input rejection, expired reservation event, unknown resolution evidence/elevation, TestGateway/production gates.
- Real worker integration: `tests/test_worker_integration.py::test_real_celery_worker_processes_outbox_end_to_end`.

## 3. Browser regression details

- Automation: `playwright-core` 1.66.0 (pinned in `package.json`/`package-lock.json`). Browser: Google Chrome 159.0.8154.59 via `BROWSER_EXECUTABLE` because the pinned Chromium download (`chromium-1259`) did not finish on this host. Existing `chromium-1248` in the ms-playwright cache does not match 1.66.0 and was not used. All scripts now prefer `BROWSER_EXECUTABLE`, then `chromium.executablePath()`, then documented system paths.
- Test databases: `aip_accept_a2`, `aip_accept_a3`, `aip_accept_a4`, `aip_accept_mfa` created on the development PostgreSQL container, seeded with project seed tools, and dropped after the run. The primary `aip` development database was not used by browser tests.
- Servers: `manage.py runserver` with `config.settings.development` on loopback ports 8019/8021/8022/8023 (isolated E2E profile). Port 8023 used `AIP_MFA_ENFORCED=true` and a local-only valid Fernet key. No mocks replaced real Django/PostgreSQL/Redis operations.
- A2–A4 results include 10 viewport widths (320–1440) in Persian RTL and English LTR, zero failures, zero console/page errors, zero failed requests, zero bad responses. Admin pages covered at 320/390/768/1440 in the MFA workflow. Viewport simulation is not physical device testing.
- Screenshots and JSON are under `docs/reports/artifacts/a5-acceptance/`. The MFA results contain no secrets or recovery codes.

## 4. A1.1–A4 coverage mapping

- **A1.1:** authentication, login throttling, session idle/absolute expiry, MFA, audit append-only, outbox + archive, worker heartbeat, cleanup task, image validation — covered by existing tests, browser shell workflow and MFA browser workflow.
- **A2:** catalog workflow, dynamic attributes, publication gates, bilingual content, search/filter, media decode, SEO, staff permission enforcement — covered by A2 tests and browser workflow (passed on A5 code).
- **A3:** StockPool/StockUnit, physical/available quantities, reservation idempotency, concurrency, commit/release, pack/dispatch/delivery (zero deltas and single exit), shortfall, append-only movements, staff permissions — covered by A3 tests and browser workflow.
- **A4:** cart (no stock reservation), checkout, snapshots, PaymentIntent/PaymentAttempt ownership, TestGateway isolation, verification, unknown payment handling, capture/commit separation, settlement, authorization — covered by A4 tests and browser workflow.
- **A5:** MFA, production runtime, staging secrets/gates, DB roles, backup/restore/key separation, observability, Celery limits/retries, staging Compose, health/readiness, security, load test, browser acceptance — verified in this mission.

## 5. Changes made during acceptance

Implementation/tooling changes:
- `tools/backup_restore.py`: key-file boundary (`AIP_BACKUP_ENCRYPTION_KEY_FILE`), path/permission checks, manifest key source, sidecar checksum validation, full pre-validation (DB + media decrypt/path safety) before touching the target DB, manifest no key material.
- `tools/backup_restore_check.py`: separate secret mount key file, key-separation assertions, extra tables/constraints/source-unchanged checks, repeated restore, 6 negative checks, JSON output.
- `tools/db_roles_check.py`: new real SQL role acceptance tool.
- `tools/setup_db_roles.sql`: corrected documentation/usage to connect to the target database (grants/default privileges are database-local).
- `tools/load_test.py`: optional forwarded-proto header, p99, JSON output.
- `tools/mfa_browser_check.mjs`: new MFA + dashboard browser workflow; existing four browser scripts updated to prefer the `playwright-core` executable path.
- `compose.staging.yaml`: bootstrap admin user, migrate `entrypoint: []`, proxy-header healthcheck.
- `compose.staging.local.yaml`: loopback-only web port override for local acceptance.
- `.github/workflows/ci.yml`: pinned Chromium install, new MFA browser job, added `tools/db_roles_check.py` to Ruff list.
- Documentation updated: `README.md`, `docs/development/DEVELOPMENT.md`, `docs/security/MFA_AND_ACCESS_CONTROL.md`, `docs/operations/{BACKUP_AND_RESTORE,STAGING_RUNBOOK,PRODUCTION_OPERATIONS,INCIDENT_RESPONSE}.md`, `docs/reports/MISSION_A5_STAGING_READINESS_REPORT.md` addendum.
- No application domain module behavior was changed during this acceptance mission; no new business feature or A6 work was added.

## 6. Security and quality summary

- Existing security tests + browser checks verify MFA enforcement, RBAC, ownership isolation, CSRF, callbacks, XSS escaping, CSP, upload validation, host validation, redirect safety, audit immutability and outbox permissions.
- Live staging stack verified strict host validation, HTTPS redirect through proxy header, secure cookies, HSTS, CSP, non-root runtime, read-only root filesystem, internal-only DB/Redis, least-privilege runtime DB user, and closed commerce/test-adapter gates.
- Not verified: external penetration test, container image scanner, remote CI on current source, externally hosted TLS proxy.

## 7. Open decisions and blockers

- Business: ODD-02 shipping, ODD-03 DOA/refund, ODD-04 tax, ODD-17 currency display, ODD-26 functional/multi-currency.
- Providers/integrations: ODD-18 BalePay, ODD-28 Zarinpal.
- Operations: backup retention duration, KMS/vault vendor choice, monitoring/log collector vendor, MFA recovery operator procedure/owner, final deployment authorization.
- ADR-012 multiples-of-10-Rial rule preserved; ODD-17/ODD-26 remain open.

## 8. Remaining gaps and production limitations

- Remote GitHub Actions not run; CI workflow changed locally and YAML-parsed locally only.
- No external penetration test or image vulnerability scan.
- Encrypted backup/restore + media with independent key file tested on isolated disposable databases on the development PostgreSQL container; the live staging stack verified the read-only backup role dump. Full staging-volume backup/restore automation is a pre-release step.
- Live staging tested Redis and worker outage/recovery; PostgreSQL outage was covered by automated tests only.
- Load test covered public shell/catalog/search/static/health/ready endpoints on an empty staging DB; cart/checkout/inventory load was not measured in the production-style runtime.
- Pinned `playwright-core` browser download did not complete on this host; system Chrome 159 was used and documented. CI installs the pinned Chromium but has not run remotely.
- Staging acceptance infrastructure was disposable and removed; no public deployment or exposure occurred.
- Public production remains not approved. No commit, push, deploy, reset, clean or branch switch occurred.

## 9. Final statement

All required automated tests and static checks passed (198 passed, 0 failed, 0 skipped, 0 errors), the full A1.1–A4 browser regression and the MFA browser workflow passed on the current source, the isolated staging Compose stack ran with non-root Gunicorn, least-privilege DB roles, enforced MFA and closed commerce gates, backup encryption key separation was enforced with independent key file and restore plus negative checks, and Redis/worker degradation and recovery behaved correctly. The remaining disclosures above are explicit and prevent any claim of public production readiness. Work stopped as requested for independent review and user authorization.
