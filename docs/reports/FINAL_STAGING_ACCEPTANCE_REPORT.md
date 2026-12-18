# Final Staging Acceptance Report

**Date:** 2026-12-18  
**Mission:** Final Master Mission — Independent Staging Acceptance (A1.1–A5)  
**Scope:** Isolated local staging acceptance of the exact currently implemented, uncommitted source. No public deployment, no commit, no push.

---

## 1. Branch, HEAD, and Git status

- Branch: `main`
- HEAD: `9f685435b9915d6788eb852b43fe45023f438ab1`
- Working tree: preserved; `README.md` modified, all implementation/docs/CI files untracked as in prior missions, plus new acceptance files (`tools/mfa_browser_check.mjs`, `tools/db_roles_check.py`, `compose.staging.local.yaml`, this report, the master verification report, and `docs/reports/artifacts/a5-acceptance/`). No commit, no push, no reset, no clean, no branch switch.
- Primary development database `aip` and development Compose volumes were not modified by acceptance tests (disposable databases and a separate Compose project were used).

## 2. Exact A5 audit corrections and re-verification

- **AUD-01:** `payments.services.fulfil_captured` keeps capture facts and paid order, creates durable `InventoryShortfall` and reconciliation issue, sets `needs_stock_resolution`, records no fake refund, and is retry-idempotent. Covered by `tests/test_commerce_domain.py::test_capture_without_reservation_group_records_shortfall_and_keeps_paid` and the commerce browser shortfall flow (passed).
- **AUD-02:** Cancellation after reservation expiry succeeds without double release; unresolved payment still blocks unsafe cancellation; duplicate cancellation is idempotent. Covered by `test_cancel_unpaid_order_after_reservation_expiry` and `test_cancel_unpaid_order_releases_reservation_and_blocks_paid_cancel` (passed).
- **AUD-03:** Strict integer/quantity parsing rejects fractional, boolean and float inputs; money uses integer Rial; no Toman/Rial conversion. ADR-012 multiples-of-10-Rial rule preserved and documented; ODD-17/ODD-26 remain open. Covered by `test_fractional_money_and_quantity_inputs_are_rejected` (passed).
- **AUD-04:** TestGateway requires `TESTING` or `DEBUG` plus the flag; production/staging force flags off. Proven in the live staging stack: `gateways.test_adapter_available()` = False, `ensure_test_provider` raises `UnavailableError`, provider table empty.
- **AUD-05:** Implicit superuser capability bypass removed; break-glass requires audited `owner` role and MFA. Covered by `test_superuser_without_role_does_not_bypass_admin_capability` and the browser MFA workflow (passed).
- **Reservation expiry synchronization:** Inventory outbox event consumed idempotently by Orders; payment initiation rejects expired reservation; verified capture is not overwritten. Covered by `test_expired_reservation_event_normalizes_order_and_blocks_payment` plus real worker integration (`test_real_celery_worker_processes_outbox_end_to_end`).
- **Unknown payment resolution:** Requires non-empty `evidence_ref` and `payments.reconcile`; capture resolution also needs `payments.provider.manage`; refund resolution stays unavailable; decisions audited. Covered by `test_unknown_payment_resolution_requires_evidence_and_elevation` (passed).
- **Defects found and fixed during acceptance:**
  1. `tools/setup_db_roles.sql` was previously run against the `postgres` maintenance database, so schema/default privileges were applied to the wrong database and app/backup/reporting roles had no table access. Fixed documentation and the verification tool to connect to the target database. Verified by real SQL tests.
  2. `compose.staging.yaml` migration service inherited the Gunicorn entrypoint and failed. Fixed with `entrypoint: []`.
  3. Staging PostgreSQL bootstrap user was the migration role (superuser). Fixed: compose now uses bootstrap admin `aip_admin`; non-superuser `aip_migrate` is created by the role SQL.
  4. Staging container healthcheck failed against HTTPS redirect. Fixed to send `X-Forwarded-Proto: https` as the trusted proxy does.
  5. `compose.staging.yaml` lacked a loopback-only local acceptance port override. Added `compose.staging.local.yaml`.
  6. Backup restore did not pre-validate media before touching the target DB and had no sidecar checksum check or key-file boundary. Fixed (see section 10–12).

## 3. MFA design and test results

- TOTP RFC 6238 (SHA-1, 6 digits, 30 s step, ±1 window), replay prevention via row-locked `last_used_step`, per-user MFA throttling, Fernet-encrypted secrets, 10 one-time hashed recovery codes with regeneration, server-side session binding, staff-only enrollment, `/admin` and `/dashboard` gate.
- Production/staging force `AIP_MFA_ENFORCED=True` and require a valid Fernet key; `observability.E003` only when enforcement is absent outside development/testing; production deploy check reports 0 issues with enforcement.
- Unit/boundary tests: `tests/test_mfa.py` (9) and `tests/test_mfa_boundary.py` (4) passed in the full suite.
- Browser workflow (`tools/mfa_browser_check.mjs`): **passed, 18 steps, 8 admin viewport cases, 0 failures**. Artifact: `docs/reports/artifacts/a5-acceptance/mfa-browser/results-mfa.json`. Environment: isolated DB `aip_accept_mfa`, development settings with `AIP_MFA_ENFORCED=true` and local-only Fernet key, Chrome 159.0.8154.59 via `playwright-core` 1.66.0. Steps covered enrollment, invalid/expired/replayed TOTP, valid TOTP, recovery code single use and duplicate rejection, regeneration, direct admin URL bypass attempts, session verification, blocked unenrolled staff, customer routes unaffected, dashboard RBAC, logout, admin/operations viewport checks at 320/390/768/1440, and no secret/code leakage in pages or artifacts.

## 4. Production/staging runtime evidence

- Built image from `Dockerfile.production` (multi-stage Node assets + Python 3.14.11 slim, non-root `appuser` UID 10001, Gunicorn entrypoint).
- Real Compose project `aquatic-intelligence-platform-staging` with independent volumes, database `aip_staging`, Redis password and namespace, separate secrets, loopback-only web port `127.0.0.1:8090`, and no PostgreSQL/Redis host ports.
- Services healthy: postgres, redis, web (Gunicorn), worker; scheduler running. Compose project and volumes were removed after acceptance.

## 5. Actual running container configuration

- Web: `/app/.venv/bin/gunicorn config.wsgi:application -c config/gunicorn.conf.py` (master + 2 gthread workers), `read_only: true`, tmpfs `/tmp`, media and static volumes, internal network.
- Worker: `celery -A config worker --queues default,outbox --concurrency=1`.
- Scheduler: `celery -A config beat --schedule=/tmp/celerybeat-schedule`.
- Migrate profile: `manage.py migrate --noinput && manage.py collectstatic --noinput` using `aip_migrate`; completed successfully (all migrations + 134 static files).
- Published ports: only `127.0.0.1:8090->8000`; postgres/redis have no host binding.

## 6. Effective non-root user evidence

- `docker top` for web shows Gunicorn master and workers under UID `10001`; worker and scheduler also UID `10001` (`id` inside containers: `uid=10001(appuser) gid=10001(appuser)`).
- `touch /app/rotest` fails with `Read-only file system`; `/tmp` is writable; `/app/mediafiles` volume is writable.
- The slim image has no `ps` binary; process evidence used `docker top` and container `/proc`-backed views instead.

## 7. Effective database roles and privileges

- `tools/db_roles_check.py` (disposable DB, real SQL) passed. Artifact: `docs/reports/artifacts/a5-acceptance/db-roles-check.json`.
  - `migrate`: applied all migrations (37 rows in `django_migrations`), owns schema, non-superuser.
  - `app`: INSERT/UPDATE/SELECT/DELETE on app tables; Django ORM read works (`runtime_django_read=true`); `CREATE TABLE`, `DROP TABLE` and `CREATE ROLE` denied.
  - `backup`: SELECT works; INSERT and CREATE TABLE denied; dumped the live staging DB (221,212 bytes).
  - `reporting`: SELECT works (37 migrations read); INSERT/UPDATE/DELETE/CREATE TABLE denied.
- Docker/Postgres state not exposed publicly; runtime connects as `aip_app`.

## 8. Secret isolation

- Staging secrets supplied only via an untracked env file (`tmp/staging.env`, removed/kept local scratch, not committed); required variables have no defaults in `compose.staging.yaml`.
- No secrets found in backup artifacts, operations dashboard, `/readyz`, or browser artifacts. Secret scan passed (339 files).
- MFA secrets and recovery codes stayed in memory for the browser workflow and were never written to results.
- Backup encryption key is file-based via `AIP_BACKUP_ENCRYPTION_KEY_FILE`, separate from backup storage and project tree.

## 9. Actual backup evidence

- Command: `.venv/Scripts/python.exe tools/backup_restore_check.py --output docs/reports/artifacts/a5-acceptance/backup-restore-check.json`
- Result: passed. Artifact: `docs/reports/artifacts/a5-acceptance/backup-restore-check.json`.
- Backup duration 0.518 s; encrypted size 397,532 bytes; manifest `complete: true`; checksum files present; structured JSON output.
- Contains PostgreSQL schema/data, audit (15 rows), outbox (11 rows), commerce order/payment/intent/attempt, inventory pool/movements, catalog, identity users, and media archive.

## 10. Independent key-storage evidence

- New provider-neutral boundary: `AIP_BACKUP_ENCRYPTION_KEY_FILE`. Tool refuses key files inside the project tree, inside the backup output directory, or inside media source; POSIX mode check rejects group/world-readable files.
- Acceptance placed the key in a separate `secret-mount/` directory (0700; key 0600) outside repo, backup and media directories. It asserted key bytes and key path do not appear in any backup file and manifest records only `key_source: "key_file"`.
- Cloud KMS/vault vendor selection remains unresolved (open decision); any provider that mounts a file works with this interface.

## 11. Actual database and media restore evidence

- Restore into a separate disposable PostgreSQL database and separate media directory: passed.
- Verified: migrations, row counts for 11 tables matched source, order state `paid|committed|120000`, 1 captured attempt, 15 audit rows, 11 outbox rows, 0 unvalidated foreign keys, media file SHA-256 `f1b2854a23fe66338650779550734719224d9a4a81c6461c5af7b1efb2032b0d` matched, source database counts unchanged.
- Negative checks all rejected with exit 1: wrong key (target DB not created), corrupted archive (checksum mismatch, target DB not created), incorrect checksum sidecar, incomplete manifest, missing media object, invalid dump payload via `pg_restore` failure. Repeated restore passed after failures.

## 12. Restore duration and integrity verification

- Restore duration: 2.535 s (test-scale data; do not claim production RPO/RTO).
- Repeated restore produced identical counts; restore pre-validates manifest/checksums/decryption/media safety before touching the target DB; failure never reports success.

## 13. Real Celery Beat/Worker evidence

- Staging worker logs showed repeated `jobs.tasks.process_outbox` executions and `scheduler_heartbeat`; scheduler logs showed Beat dispatching `drain-outbox` every 2 s and `scheduler-heartbeat`; `/readyz` reported `worker: ok`, `scheduler: ok` after heartbeats.
- Full test suite includes real Celery worker subprocess integration for outbox processing (`tests/test_worker_integration.py`) and Celery policy checks (time limits, retries, backoff+jitter, `acks_late=True`, task registration, heartbeat tasks).
- Task inspection confirms bounded limits/retries for outbox drain/archive, heartbeats, login cleanup, reservation expiry and payment reconciliation; no infinite retry on permanent errors; unknown payments are not auto-resolved.

## 14. Observability results

- `/healthz`: liveness only, 200.
- `/readyz`: staging reported `status: ok`, database/cache/worker/scheduler ok, capabilities ok, and all indicators (`outbox_pending`, `outbox_processing`, `outbox_dead_letter`, `outbox_oldest_pending_age_seconds`, `inventory_active_reservations`, `inventory_expired_still_active`, `inventory_open_shortfalls`, `inventory_stale_allocations`, `payments_unknown_attempts`, `payments_amount_mismatch_attempts`, `payments_open_reconciliation_issues`, `orders_captured_awaiting_commit`). No secrets exposed.
- `/operations/status/`: anonymous 403; ordinary staff/customer 403; owner with `observability.read` 200 after MFA.

## 15. Failure and recovery results

- Redis stopped: `/readyz` HTTP 200, `status: degraded`, `database: ok`, `cache: unavailable`, `asynchronous: degraded`. Redis restart: back to `ok`.
- Worker stopped past heartbeat age (130 s): `/readyz` HTTP 200, `status: degraded`, `worker: stale`, `scheduler: stale`, database/cache ok. Worker restart: back to `ok`.
- Database failure (503 unavailable), stale worker degradation, Redis failure degradation, dead-letter, unknown payment, captured-awaiting-commit, inventory shortfall, backup failure, restore failure, MFA recovery: covered by automated tests and/or the negative backup checks and MFA browser workflow.
- PostgreSQL container was not live-stopped during this acceptance pass; database-unavailable behavior is verified by unit tests (`test_readyz_database_failure_returns_503_unavailable`).

## 16. Browser results for A1.1–A4

Environment: Chrome 159.0.8154.59 (system fallback via `BROWSER_EXECUTABLE`) driven by `playwright-core` 1.66.0, headless, real Django + PostgreSQL + Redis. Scripts used isolated databases (`aip_accept_a2`, `aip_accept_a3`, `aip_accept_a4`, `aip_accept_mfa`) on the development PostgreSQL container; these disposable databases were dropped after the run. Artifacts under `docs/reports/artifacts/a5-acceptance/`.

- A1 shell (`tools/browser_check.mjs`): passed, 9 cases. Persian RTL/English LTR, language switching, theme persistence, navigation, skip link/keyboard focus, HTMX status, reduced motion, CSP, no console errors. English-disabled mode (`--english-disabled` after `toggle_language en --disable`): passed, 4 cases (404 page, unavailable message, no English links).
- A2 catalog (`tools/catalog_browser_check.mjs`): passed, 13 workflow steps, 18 viewport cases. Staff category/attribute/product/translation/value/media creation, failed incomplete publication, successful publication, listing, search, attribute filter, product detail, image decode, localization, editor/customer denials, 10 viewports × 2 languages, language switch, reduced motion.
- A3 inventory (`tools/inventory_browser_check.mjs`): passed, 24 workflow steps, 52 viewport cases. Grouped and individual stock receipt, reservation, idempotent retry, over-reservation conflict, commit, reclassify, pack/dispatch/delivery (duplicate dispatch protection, DB-checked stock deltas), unit lifecycle, competing reservation, movement history, anonymous/customer/editor/forged-POST denials, GET action rejection, RTL/LTR viewports, no console/request errors.
- A4 commerce (`tools/commerce_browser_check.mjs`): passed, 34 workflow steps, 90 viewport cases. Customer login, product page, cart add/update, cart does not reserve stock, checkout totals, order/snapshot creation, duplicate checkout, reserved stock delta, TestGateway initiation, forged/invalid callbacks rejected, verified capture and separate commitment, duplicate callback idempotent, order history/detail, conflicting idempotency key, other customer blocked (404), archived/invalid inputs, stock shortfall after capture, 10 viewports × 2 languages, reduced motion, skip link. No console/page errors, failed requests or bad responses.
- Note: A2–A4 browser workflows use the isolated development/E2E profile because real staging intentionally keeps checkout/TestGateway disabled. The MFA browser workflow used MFA-enforced settings.

## 17. MFA browser workflow

See section 3. Passed: enrollment, invalid/expired/replayed TOTP, recovery use, duplicate rejection, regeneration, session binding, protected admin/admin URL, unenrolled staff block, customer routes, dashboard authorization, logout, viewport checks; evidence redacted.

## 18. Operations dashboard authorization

- Anonymous: 403 (staging HTTP and browser).
- Customer: 403.
- Ordinary/unenrolled staff without `observability.read`: 403.
- Owner with `observability.read` and MFA-verified session: 200, safe indicators only; no secrets, provider payloads or unnecessary personal data.

## 19. Staging feature-gate verification

In the running staging stack: `DEBUG=False`, `AIP_MFA_ENFORCED=True`, `AIP_COMMERCE_CHECKOUT_ENABLED=False`, `AIP_PAYMENT_TEST_ADAPTER_ENABLED=False`; strict `ALLOWED_HOSTS`; invalid Host returns 400; HTTPS redirect enforced through trusted proxy header; HSTS, secure cookies, CSP/security headers present; runtime DB user `aip_app`; TestGateway unavailable and provider table empty; Zarinpal/BalePay remain unavailable; no test-only shortcut activates commerce.

## 20. Load-test results

Command: `tools/load_test.py --base-url http://127.0.0.1:8090 --forwarded-proto https --paths "/fa/,/en/,/fa/catalog/,/fa/catalog/?q=shrimp,/static/dist/app.css,/healthz,/readyz" --levels 1,4,8 --requests 60 --output docs/reports/artifacts/a5-acceptance/load-staging.json`

Environment: Gunicorn `gthread` 2 workers × 2 threads in the isolated staging container, empty staging database, 60 requests per level, loopback, Chrome/load client on same host, 7.622 GiB host memory limit visible to containers. Artifact: `docs/reports/artifacts/a5-acceptance/load-staging.json`.

| Concurrency | Requests | Duration (s) | RPS | Mean (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Errors |
|---|---|---|---|---|---|---|---|---|
| 1 | 60 | 1.171 | 51.25 | 19.46 | 18.09 | 33.45 | 56.93 | 0 |
| 4 | 60 | 0.355 | 168.79 | 22.82 | 22.79 | 41.67 | 52.90 | 0 |
| 8 | 60 | 0.343 | 175.02 | 41.69 | 37.83 | 81.30 | 91.84 | 0 |

All statuses 200. PostgreSQL connections 2 before, 6 after; ungranted lock waits 0. Post-run `docker stats` sample: web 0.03% CPU / 159.6 MiB, worker 1.00% / 112.4 MiB, postgres 0.91% / 62.39 MiB, redis 0.45% / 6.09 MiB (instantaneous sample, not peak). Outbox backlog 0. Limitations: empty staging dataset; no seeded cart/checkout/inventory load in the staging profile because commerce gates are intentionally closed; those flows were verified functionally in the E2E browser profile. No SLO is approved or claimed.

## 21. CI status

- `.github/workflows/ci.yml` updated: added pinned Chromium install to browser jobs, new `mfa-browser` job, `tools/db_roles_check.py` in Ruff list; existing checks remain (locked Python/Node deps, PostgreSQL/Redis services, Ruff, MyPy, Pytest, Django checks, production check, migration drift and reverse/reapply, import-linter, secret scan, pip-audit, npm audit, frontend build/validate, browser workflows, docs validators).
- Local equivalents executed and passed (see section 22).
- **Remote GitHub Actions was not executed.** The current work is uncommitted/untracked, and the mission prohibits commit/push; running the workflow against committed HEAD would not test this source. No `continue-on-error` is used for critical checks.
- Workflow file edited locally; local YAML parse result is recorded in the master verification report. Remote CI remains a pre-release requirement.

## 22. Full test counts and quality checks

- Final full Pytest: see `MASTER_A1_A5_FINAL_VERIFICATION_REPORT.md` section 2 for exact counts from the final run (initial independent run: **198 passed, 0 failed, 0 skipped, 0 errors**, 182.63 s).
- Ruff: pass; MyPy: 168 source files pass; Import-linter: 17 kept / 0 broken; Django check: 0 issues; production deploy check: 0 issues; migration drift: no changes; secret scan: 339 files passed; pip-audit: no vulnerabilities; npm audit: 0 vulnerabilities; frontend validate: 44 templates pass; docs validators pass; Compose config dev/staging pass.
- Disposable migration forward/reverse/reapply: executed in CI configuration and prior A5 run; final run covered by pytest and `db_roles_check` full migration from empty DB; CI workflow retains reverse/reapply steps (not re-executed manually in this pass beyond `db_roles_check` and pytest).

## 23. Security findings

- Verified via automated tests and browser workflows: MFA enforcement on `/admin` and `/dashboard` (including direct URL attempts), customer/non-staff denials, cross-customer order 404, forged/invalid/duplicate callbacks, CSRF enforcement on forged POSTs, image upload validation/decode, attribute/permission enforcement, anonymous/test-provider isolation, least-privilege DB roles, audit append-only constraints/triggers, outbox permissions, secure headers/CSP/HSTS, strict hosts.
- Dependency audits: pip-audit no known vulnerabilities; npm audit 0 vulnerabilities.
- Not performed: external professional penetration test (not claimed), container image vulnerability scan (`docker scout` not run), remote CI security job.
- Defects found and corrected during this mission are listed in section 2.

## 24. Unresolved business/provider decisions

- ODD-02 shipping policy, ODD-03 DOA/refund, ODD-04 tax.
- ODD-17 store currency display, ODD-26 functional/multi-currency.
- ODD-18 BalePay contract/credentials, ODD-28 Zarinpal verification/credentials.
- Backup retention duration; cloud KMS/vault vendor; monitoring/log collector vendor; MFA recovery operational procedure/owner; final production deployment authorization.
- ADR-012 multiples-of-10-Rial rule remains in force; no new currency restrictions invented.

## 25. Remaining technical debt

- Browser automation on this host used system Chrome 159 because the pinned `playwright-core` Chromium download did not complete; CI configuration installs pinned Chromium but was not remotely executed.
- Production/staging backup orchestration tool uses local Compose `postgres` service for dump/restore; staging acceptance verified the read-only backup role dump inside staging but full encrypted backup/restore was verified on isolated disposable databases on the development PostgreSQL container, including media and negative checks.
- Staging image has no `ps`; process evidence relies on `docker top`.
- No seeded-data load test of cart/checkout/inventory in production-style runtime (E2E profile only).
- Live PostgreSQL stop was not performed in staging (covered by unit test); worker/Redis live degradation was verified.
- No automated external monitoring integration; provider-neutral endpoints only.
- `compose.staging.local.yaml` is intended only for loopback local acceptance.
- MFA session step-up per sensitive action is not implemented beyond MFA session verification.

## 26. Production-readiness limitations

- Public production is **not approved**.
- Real payment providers remain disabled; checkout/commerce gates stay closed under open decisions.
- No production TLS terminator, reverse proxy, secret-manager vendor, monitoring vendor, backup retention policy, or external penetration test.
- Test-scale backup/restore timings do not establish production RPO/RTO.
- Remote CI has not verified the uncommitted source.
- Staging acceptance ran locally, isolated, with disposable infrastructure; no public exposure occurred.

## 27. Explicit Staging Acceptance verdict

**Staging Acceptance: PASSED for the isolated technical staging scope**, with these disclosed limits: remote GitHub Actions was not executed; no external penetration test or image vulnerability scan was run; encrypted backup/restore with independent key file was exercised on isolated disposable databases on the development PostgreSQL container rather than the staging Compose database; live PostgreSQL outage was covered by automated tests, while Redis and worker degradation/recovery were verified live; load measurement used limited public/health endpoints on an empty staging dataset.

**Public production: NOT APPROVED.** A1.1–A5 audit findings are resolved for implemented scope or legitimately blocked by open decisions. No A6 was started. No commit, push, deploy, reset, clean or branch switch occurred. All local changes are preserved for independent review and user authorization.
