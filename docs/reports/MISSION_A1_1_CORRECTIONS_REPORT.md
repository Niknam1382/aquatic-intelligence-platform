# Mission A1.1 — Foundation Corrections Report

**Repository:** `D:/GitHub Desktop/aquatic-intelligence-platform`
**Branch / HEAD:** `main` / `9f685435b9915d6788eb852b43fe45023f438ab1`
**Working tree:** uncommitted local changes preserved (no commit, push, deploy, reset, clean, branch switch, or deployment action).
**Verdict:** All A1.1 acceptance conditions are met for local verification. This report does not claim production readiness; MFA remains unimplemented and is explicitly blocked at the production admin boundary.

---

## 1. Exact files changed for A1.1

- `apps/l1/identity/throttle.py` — Redis primary + PostgreSQL fallback + fail-closed throttling.
- `apps/l1/identity/models.py` — `LoginAttempt` (`identity_login_attempt`) with scope/hash, failure count, window/block timestamps, unique `(scope, key_hash)`, indexes.
- `apps/l1/identity/migrations/0002_loginattempt.py` — generated migration.
- `apps/l1/identity/middleware.py` — `AdminLoginThrottleMiddleware` (503 fail-closed when stores fail) and `ProductionAdminMfaGateMiddleware` (403 on `/admin*` outside development/testing while `AIP_MFA_ENFORCED=False`).
- `apps/l1/identity/capabilities.py` — catalog capabilities; `apps/l1/identity/roles.py` — catalog app permissions and role definitions.
- `apps/l0/core/hooks.py` — shared audit/capability/health/media-access hook providers.
- `apps/l0/jobs/models.py`, `services.py`, `tasks.py`, `celery_signals.py`, `apps.py`, `admin.py` — `WorkerHeartbeat` ownership moved to `jobs`; heartbeat tasks renamed to `jobs.tasks.worker_heartbeat` / `jobs.tasks.scheduler_heartbeat`.
- `apps/l0/jobs/migrations/0002_workerheartbeat.py` — create `jobs_worker_heartbeat`, copy existing rows forward, reverse copy SQL.
- `apps/l0/observability/models.py`, `services.py`, `admin.py`, `checks.py`, `migrations/0002_delete_workerheartbeat.py` — observability reads health through `core.hooks`; old table removed reversibly; `observability.E003` production MFA check.
- Removed `apps/l0/observability/celery_signals.py` and `apps/l0/observability/tasks.py`.
- `config/settings/base.py` — middleware order, beat schedule for `jobs.tasks.*`, auth throttle settings, `AIP_MFA_ENFORCED=False`.
- `config/celery.py` — jobs signal import.
- `pyproject.toml` — expanded import-linter contracts (`media`, `catalog`, shared hooks).
- Tests: `tests/conftest.py`, `tests/helpers.py`, `tests/test_throttle.py`, `tests/test_concurrency.py`, `tests/test_mfa_boundary.py`, `tests/test_worker_integration.py`, `tests/support/outbox_worker_app.py`, `tests/support/__init__.py`; regression updates in `tests/test_infra.py`, `tests/test_outbox.py`, `tests/test_concurrency.py` handler-restore fixtures.
- Docs: `README.md`, `docs/development/DEVELOPMENT.md`, `docs/operations/OPERATIONS.md`, validators `tools/validate_docs_a02.py`, `tools/validate_docs_a04.py`, `tools/validate_docs_a05.py`.
- Verification tools: `tools/redis_outage_throttle_check.py`.

---

## 2. Authentication throttling during Redis failure

### Behavior

- **Redis healthy:** `cache.add` + `incr` per subject (`account` and `ip`), 5 failures allowed, then HTTP 429. Successful login resets counters. No database fallback rows are created.
- **Redis unavailable:** PostgreSQL table `identity_login_attempt` stores only SHA-256 hashes of normalized account/IP identifiers. Atomic `INSERT ... ON CONFLICT (scope, key_hash) DO UPDATE` enforces 5 failures / 15-minute window / 15-minute bounded lockout / 24-hour retention pruning. Middleware returns HTTP 429 when blocked.
- **Redis recovered:** primary path is used again; stale PostgreSQL fallback rows are cleared on the next recorded failure or successful login.
- **Both stores unavailable:** `ThrottleUnavailableError` -> middleware returns HTTP 503 `"Login is temporarily unavailable. Try again later."` and authentication is denied (no session created).
- No raw passwords, tokens, usernames, or IP addresses are stored.

### Controlled real outage evidence (`tools/redis_outage_throttle_check.py`, server on 8010, real PostgreSQL and Compose Redis containers)

Command: `.venv/Scripts/python.exe tools/redis_outage_throttle_check.py http://127.0.0.1:8010`

Observed result (exit 0, `"passed": true`):

- Healthy baseline wrong password: HTTP 200; healthy owner login: HTTP 302 `Location: /accounts/profile/`.
- During `docker compose stop redis`: `/readyz` -> `status=degraded`, `checks.database=ok`, `checks.cache=unavailable`, `worker=unknown`, `scheduler=unknown`.
- Outage attempts 1–5 returned HTTP 200; attempt 6 returned **HTTP 429** with body `"Too many login attempts. Try again later."`
- After `docker compose start redis`: wrong-password attempt returned HTTP 200 (primary path active, stale fallback cleared); owner login returned HTTP 302 `Location: /accounts/profile/`.
- `redis_state.running=true`.

The database hash assertions (raw owner email/IP/password absent; SHA-256 hashes present; bounded cleanup; concurrent failure limit) are covered by `tests/test_throttle.py` (7 passed), using real PostgreSQL and Redis.

---

## 3. Real Celery worker Outbox integration

**Distinction:** This is a real Celery worker **process** (`celery -A tests.support.outbox_worker_app worker --pool=solo` on Windows), not a direct task call or eager execution. The test-only handler `test.worker.handler` is registered only in `tests/support/outbox_worker_app.py`; production/catalog settings never import it. The normal test process confirms `handlers_for("test.worker.event") == []`.

Test: `tests/test_worker_integration.py::test_real_celery_worker_processes_outbox_end_to_end` — **1 passed**.

Evidence from the passing run (`WORKER_EVIDENCE`):

| Case | Event ID | Final status | Attempts |
| --- | --- | --- | --- |
| Success inside committed transaction | `2f409354-3c35-4378-bd20-3cfba7425715` | processed | 1 |
| Retryable failure then success | `656429e9-34ee-4d07-a8e9-0909f35632e6` | processed | 2 |
| Permanent failure | `cb6d35b3-98e7-48df-a56b-89a89ff88666` | dead_letter | 1 (`PermanentHandlerError: permanent test failure for worker integration`) |
| Replay after fix | `746667ea-b5cc-4378-b790-8c5297d680d0` | processed | 1 |
| Expired lease recovery | `8bc102c6-f478-4f23-b38f-7e3ce50e77ab` | processed | 2 |

- Handler name: `test.worker.handler`.
- Side-effect rows (`PlatformSetting key startswith test.worker.effect.`): **4**; `ProcessedEvent` rows for handler: **4**; duplicate delivery of the same logical event kept side effect count at 1.
- Replay wrote audit `jobs.outbox.replayed`; processing wrote dedupe markers; permanent failure produced no side effect and no dedupe marker.
- Worker log excerpt: `Task jobs.tasks.process_outbox[...] succeeded in ...: {'claimed': 1, 'processed': 1, 'retried': 0, 'dead_lettered': 0, 'skipped': 0}` plus lines with `'retried': 1` and `'dead_lettered': 1`.
- Semantics are **at-least-once delivery with idempotent effects**, not exactly-once delivery.

---

## 4. PostgreSQL concurrency evidence

`tests/test_concurrency.py` — **6 passed**. Tests use real PostgreSQL (`test_aip`), `transaction=True`, separate threads calling `connections.close_all()` so each thread uses an independent Django connection, a `threading.Barrier` to align concurrent claim attempts, and real SQL `SELECT ... FOR UPDATE SKIP LOCKED` semantics in the outbox service.

Tests proven:

1. `test_two_workers_cannot_claim_the_same_active_event` — barrier-aligned two connections; exactly one claim; `attempts=1`; one `lock_owner`.
2. `test_two_workers_claim_different_events_concurrently` — two separate events claimed concurrently by two workers; disjoint results covering both events.
3. `test_duplicate_delivery_does_not_duplicate_committed_side_effect` — same `event_id` redelivered three times; handler called once; one side effect; one `ProcessedEvent`.
4. `test_handler_failure_rolls_back_side_effect_and_stays_retryable` — transient failure rolls back side effect and dedupe marker; retry after backoff processes once.
5. `test_expired_lease_recovery_and_stale_worker_cannot_overwrite_newer_claim` — worker B reclaims expired lease and processes; stale worker A `_apply_event` returns False and cannot overwrite result.
6. `test_producer_and_handler_transaction_rollback_are_atomic` — producer rollback inside atomic block leaves no outbox row; `jobs_outbox_event` table present.

---

## 5. WorkerHeartbeat ownership and migration

- Model/table: `apps.l0.jobs.models.WorkerHeartbeat` -> `jobs_worker_heartbeat`. `observability` has no models/tables and reads health via `core.hooks` provider registered in `JobsConfig.ready()`; import-linter confirms `observability` imports only `core` and `jobs` imports only `core`.
- Heartbeat Celery tasks: `jobs.tasks.worker_heartbeat` and `jobs.tasks.scheduler_heartbeat`; beat schedule updated. Compose worker logs confirm both tasks succeed (`jobs.tasks.worker_heartbeat` and `jobs.tasks.scheduler_heartbeat`).
- Migration reverse/forward preservation on disposable database `aip_mig_test`:
  1. Inserted `worker / migration-preserve-worker / {"marker":"keep-me"}` into `jobs_worker_heartbeat`.
  2. `migrate observability 0001` -> `Unapplying observability.0002_delete_workerheartbeat... OK`.
  3. `migrate jobs 0001` -> `Unapplying jobs.0002_workerheartbeat... OK`; old table query returned `worker | migration-preserve-worker`.
  4. `migrate` forward -> both 0002 migrations applied; `jobs_worker_heartbeat` query returned `worker | migration-preserve-worker | {"marker": "keep-me"}`; `to_regclass('observability_worker_heartbeat')` was NULL.
- `tests/test_infra.py::test_worker_heartbeat_table_ownership_is_jobs_not_observability` asserts table/model ownership.

---

## 6. `.gitignore` investigation

- Current `.gitignore` exists as untracked (`?? .gitignore`); `git ls-files .gitignore` returns 0 and `git log --all -- .gitignore` has no commits. The repository history has no tracked baseline, so previous contents cannot be established; no history or prior contents were invented.
- Current rules (preserved): `__pycache__/`, `*.py[cod]`, `*.egg-info/`, `.venv/`, `venv/`, `.env`, `.env.*` with `!.env.example`, `*.log`, `db.sqlite3*`, `/staticfiles/`, `/mediafiles/`, `/private_media/`, `node_modules/`, `npm-debug.log*`, `/tailwindcss`, editor/tool caches, `tmp/`, `*.local`.
- `.env` is not tracked; secret scan checked 214 files and passed. No generated secrets or environment files are exposed to Git.

---

## 7. MFA and production admin boundary

- MFA is **not implemented**; `require_mfa()` returns `False` (documented, not disguised). No TOTP model/flow exists.
- `ProductionAdminMfaGateMiddleware` blocks all `/admin*` routes (including login) with HTTP 403 when not `DEBUG`, not `TESTING`, and `AIP_MFA_ENFORCED=False`. Development (`DEBUG=True`) remains usable. `tests/test_mfa_boundary.py` proves production 403 for `/admin/`, `/admin/login/` GET/POST, no login session, public `/fa/` still 200, and development admin login works (3 passed).
- Django system check `observability.E003` errors in production-like checks. Executed `manage.py check --deploy` with `config.settings.production` and dummy required env: exit 1 with `ERRORS: (observability.E003) MFA for /admin/ is not implemented. Production administrative exposure is blocked by middleware; resolve MFA before launch.`
- Production cannot pass its check/deployment gate while admin exposure without MFA remains. Do not expose Django Admin publicly until approved MFA exists.

---

## 8. Full regression results

Environment: Python 3.14.11, Django 6.1.4, Celery 5.7.0, redis-py 8.2.1, psycopg 3.3.10, PostgreSQL 18.7 (Compose), Redis 8.2.13-alpine, Node 24.21.0.

Exact commands and observed results:

- `.venv/Scripts/python.exe -m pytest -ra` -> **117 passed, 0 failed, 0 skipped, 0 errors** (66.02s in hardening final run). Per-file counts: audit 4, catalog_admin 3, catalog_db 7, catalog_domain 5, catalog_media 7, catalog_public 8, concurrency 6, core 7, frontend 10, identity 12, import_rules 2, infra 16, mfa_boundary 3, outbox 15, retention 4, throttle 7, worker_integration 1. Original A1.1/A2 baseline before hardening was 111 passed (60.26s).
- `.venv/Scripts/ruff.exe check apps config tests tools/compile_messages.py tools/scan_secrets.py` -> `All checks passed!`
- `.venv/Scripts/mypy.exe apps config` -> `Success: no issues found in 110 source files`
- `.venv/Scripts/lint-imports.exe --no-cache --no-logo` -> `Contracts: 8 kept, 0 broken.`
- `.venv/Scripts/python.exe tools/scan_secrets.py` -> `Secret scan passed (214 files checked).`
- `.venv/Scripts/python.exe -m pip_audit` -> `No known vulnerabilities found` (exit 0).
- `npm audit --audit-level=high` -> `found 0 vulnerabilities` (exit 0).
- `npm run build` -> exit 0; `npm run validate` -> `Frontend validation passed (16 templates, CSS and JS bundles checked).`
- `.venv/Scripts/python.exe manage.py check --settings=config.settings.test` -> `System check identified no issues (0 silenced).`
- `.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test` -> `No changes detected`.
- Migration verification on disposable `aip_mig_test`: empty DB `migrate` applied all migrations including `catalog.0001_initial`, `identity.0002_loginattempt`, `jobs.0002_workerheartbeat`, `media.0001_initial`, `observability.0002_delete_workerheartbeat`; catalog migration reversed (`migrate catalog zero`) and reapplied successfully; heartbeat reverse/forward preserved data (section 5).
- Compose: `docker compose up -d --build` exit 0; `docker compose ps` all five services healthy; migrations applied to dev DB via `docker compose exec -T web python manage.py migrate --settings=config.settings.development --noinput` (applied new migrations OK); `/healthz` 200; `/fa/catalog/` 200; `/readyz` returned `{"status":"ok","checks":{"database":"ok","cache":"ok","worker":"ok","scheduler":"ok"},"capabilities":{"web":"ok","asynchronous":"ok"}}`.
- `node tools/browser_check.mjs --base-url http://127.0.0.1:8000` -> `{"passed": true, "checks": 9, "failures": []}` (A1 shell regression at 320/390/768/1440 fa/en + english-disabled mode not rerun; normal mode run).
- `node tools/catalog_browser_check.mjs --base-url http://127.0.0.1:8001`/8010 -> A2 browser script passed (details in A2 report); real worker check passed; Redis stop/start passed.
- CI YAML syntax parsed locally with `npx --yes yaml < .github/workflows/ci.yml` exit 0. Remote GitHub Actions was **not executed**; local results do not prove remote CI.
- Historical doc validators: `tools/validate_docs_a02.py`, `validate_docs_a04.py`, `validate_docs_a05.py` all exit 0 (`Structural errors: 0`; implementation-file presence downgraded to explicit warnings because implementation now exists after A1/A2; architectural content checks preserved).

---

## 9. Remaining limitations

- MFA is not implemented; production admin access is blocked, not protected by MFA. Approved MFA must be implemented before any public admin exposure.
- Redis outage throttling uses PostgreSQL fallback; during a Redis outage extra database load occurs. Records are bounded/hashed and pruned by the scheduled bounded `identity.tasks.cleanup_login_attempts` task (default every 3600s, 24h retention, batch 1000), which never deletes an open window or active lockout. `purge_expired_failures` remains available as an explicit API.
- No production deployment, TLS termination, backup/restore, real CDN/media provider, or remote CI execution was performed.
- Outbox archive retention is now implemented: `jobs.tasks.archive_outbox` archives bounded batches of processed rows older than the retention window into `jobs_outbox_archive` before deleting the live row. Archive rows are durable; archival retention of the history table remains open under ODD-29 (ODD-11 is accounting retention). Pending, processing, dead-letter, and all `ProcessedEvent` deduplication rows are never deleted by retention.
- Physical-device mobile testing is not performed; viewport simulation is used.
- Real-worker integration test on Windows uses Celery `--pool=solo` to avoid Wine/Billiard spawn semaphore permission errors in this shell; Linux Compose worker uses prefork normally.

---

## 10. Hardening addendum (2026-12-17)

Targeted closure for the three review gaps. No architecture, phase, or module scope changed; A3 was not started.

### Delivered

- **Image decode/re-encode security (A2 media):** pinned `Pillow==13.0.0` in `pyproject.toml`/`uv.lock`; `apps/l0/media/validation.py` now performs real `verify()` and full frame decode for PNG/JPEG/GIF/WebP, checks complete containers/trailers, caps dimensions (12000/side), pixels (12,000,000), animation frames (100), and total animation pixels (24,000,000), rejects decompression bombs, then re-encodes from decoded pixels to strip EXIF/XMP/text/trailing payloads. `store_upload` stores normalized bytes; checksum, byte size, and dimensions reflect normalized output. New negative and metadata-stripping tests are in `tests/test_catalog_media.py` (7 passed).
- **Scheduled bounded LoginAttempt cleanup:** `throttle.cleanup_expired_failures` selects one bounded batch with `FOR UPDATE SKIP LOCKED` only when `updated_at < cutoff`, the failure window has closed, and no active lockout exists. Celery task `identity.tasks.cleanup_login_attempts` is autodiscovered, scheduled by Beat (`login-attempt-cleanup`, default 3600s), and configurable with `AIP_LOGIN_ATTEMPT_RETENTION_SECONDS` (86400), `AIP_LOGIN_ATTEMPT_CLEANUP_BATCH_SIZE` (1000), `AIP_LOGIN_ATTEMPT_CLEANUP_INTERVAL_SECONDS` (3600). Env/compose defaults added.
- **Outbox archive retention (approved A0.5 policy):** new `OutboxArchive` model/table `jobs_outbox_archive` (migration `jobs.0003_outboxarchive`, applied, reversed, and reapplied cleanly on disposable PostgreSQL) stores full event copy fields plus `archived_at`. `outbox.archive_processed_events` archives a bounded batch (default 500) of `processed` rows older than `AIP_OUTBOX_PROCESSED_RETENTION_DAYS` (default 30), inserts the archive copy and deletes only the live row in one transaction. Celery task `jobs.tasks.archive_outbox` is scheduled by Beat (`archive-outbox`, default 86400s; env/compose defaults added). Pending, processing, and dead-letter rows are untouched; `ProcessedEvent` dedup rows and financial/stock handler markers are never deleted; archive copies are durable.
- **Tests:** new `tests/test_retention.py` (4 real PostgreSQL tests) covers bounded login cleanup, active-window/lockout protection, outbox boundaries/batching/dead-letter/pending/archive fields, `ProcessedEvent` preservation, financial idempotency after archive and duplicate delivery, and task registration/scheduling. Expanded media tests cover truncated/malformed/polyglot/decompression-bomb rejection and metadata stripping.

### Exact verification evidence

- Full regression: `.venv/Scripts/python.exe -m pytest -ra` -> **117 passed, 0 failed, 0 skipped, 0 errors** (66.02s).
- Quality: Ruff `All checks passed!`; MyPy `Success: no issues found in 112 source files`; import-linter `Contracts: 8 kept, 0 broken.`; secret scan `Secret scan passed (217 files checked).`; pip-audit `No known vulnerabilities found`; npm audit `found 0 vulnerabilities`; `npm run build` exit 0; `npm run validate` `Frontend validation passed (16 templates, CSS and JS bundles checked).`; Django check test settings `System check identified no issues (0 silenced).`; `makemigrations --check --dry-run` `No changes detected`; docs validators `validate_docs_a02/a04/a05` pass (`Structural errors: 0` on a02); CI YAML parse exit 0; `docker compose config --quiet` exit 0.
- Migration: `jobs.0003_outboxarchive` applied to dev and disposable DBs; reverse to `jobs.0002` removed `jobs_outbox_archive`, forward recreated it.
- Compose: rebuilt and started with `docker compose up -d --build` exit 0; all five services healthy; `/readyz` returned all checks ok; Beat schedule in Compose contains `login-attempt-cleanup` and `archive-outbox`.
- Scheduled cleanup proof on real PostgreSQL/Redis: local Beat + solo worker against disposable `aip_e2e` with 2-second intervals and isolated Redis DBs 13/14. Seeded expired `LoginAttempt` id 1 and old processed event `ec577698-f19d-4da4-9876-03ea741d0ebd` plus `ProcessedEvent` marker `retention.scheduled.handler`; after 9s DB showed `LOGIN_EXPIRED_REMAINING 0`, `OUTBOX_LIVE 0`, `OUTBOX_ARCHIVED` with the event/payload, `DEDUP_REMAINING 1`; Beat logged sending both tasks and worker logs show `identity.tasks.cleanup_login_attempts` and `jobs.tasks.archive_outbox` received/executed. Temporary local processes and Beat schedule file were stopped/removed afterward; Compose stack left healthy.
- Browser media workflow on disposable `aip_e2e` with visible Playwright run: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`; the script now uploads a valid Pillow-generated PNG, requires upload redirect success, and verifies the published product page serves `/media/assets/` image that decodes in-browser. Stored `MediaAsset` record: `browser-shrimp.png`, `image/png`, 64x48, normalized 125 bytes, status `ready`.

### Remaining limitations after hardening

- Pillow covers allowed raster formats only; no image resizing or variant generation exists, and SVG is rejected by design. Malformed/animated edge cases rely on Pillow 13.0.0 and the new structural/pixel limits.
- Archive table `jobs_outbox_archive` has no automatic deletion policy; durable history retention is an open policy question (ODD-29). No user/API exposes archive rows yet.
- Scheduled verification used 2-second local Beat intervals against a disposable database; Compose defaults remain daily/hourly and were checked by schedule/config/health only.
- Remote GitHub Actions, physical mobile devices, performance budgets, MFA, pricing, inventory, media/CDN provider, and A3 remain unchanged and incomplete as listed above.

---

## 11. A3 regression preservation addendum (2026-12-17)

Mission A3 did not weaken or regress any A1.1 requirement. Final combined verification after A3:

- Full suite: `.venv/Scripts/python.exe -m pytest -ra` -> **149 passed, 0 failed, 0 skipped, 0 errors** (100.48s). This includes all A1.1 tests: `test_throttle.py` 7, `test_concurrency.py` 6, `test_mfa_boundary.py` 3, `test_worker_integration.py` 1, and `test_retention.py` (including outbox archive rollback/failure injection and concurrent archive worker tests).
- `ProcessedEvent` preservation and archive transaction safety remain covered by `test_retention.py`; no changes were made to outbox archive transaction code.
- LoginAttempt Redis-outage fallback re-verified live: `tools/redis_outage_throttle_check.py http://127.0.0.1:8010` -> exit 0, `passes`, `failures: []`, Redis restarted (`running: true`).
- Scheduled LoginAttempt cleanup and `jobs.tasks.archive_outbox` remain registered in Beat; A3 adds only `inventory.tasks.expire_reservations` and its own test.
- Real-worker outbox integration test passed in the full suite; Pillow decode/re-encode media tests (7) passed; WorkerHeartbeat remains in `jobs`.
- Production MFA boundary unchanged and deliberately failing: `manage.py check --deploy --settings=config.settings.production` exits 1 only with `observability.E003`.
- Ruff `All checks passed!`; MyPy `Success: no issues found in 122 source files`; import-linter `Contracts: 10 kept, 0 broken` (added inventory contracts, existing contracts kept); secret scan `Secret scan passed (249 files checked)`; pip-audit clean; npm audit `found 0 vulnerabilities`; frontend build and validation pass (27 templates); Django check and migration drift clean; docs validators `validate_docs_a02/a04/a05` structural errors 0 with 32 open decisions.
- Compose rebuilt (`docker compose up -d --build` exit 0); all five services healthy; `/healthz` 200; `/readyz` all ok; worker ping `pong`; Beat sending scheduled tasks.
- Catalog browser regression re-run on disposable `aip_e2e`: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`.
- Known limitations remain as listed above. Remote GitHub Actions was not executed. See `docs/reports/MISSION_A3_INVENTORY_FOUNDATION_REPORT.md` for A3 evidence.

---

## 12. A4 regression preservation addendum (2026-12-18)

Mission A4 adds cart, checkout, orders, and payments without regressing A1.1. Verified after the final source change:

- Full suite: `.venv/Scripts/python.exe -m pytest -ra` -> **179 passed, 0 failed, 0 skipped, 0 errors** (200.49s). A1.1 tests (`test_throttle.py`, `test_concurrency.py`, `test_mfa_boundary.py`, `test_worker_integration.py`, `test_retention.py`) remain in the passing set.
- Controlled Redis outage/recovery re-verified live against a fresh disposable database (`aip_a1_redis`, local server 8014): exit 0, `"passed": true`, `"failures": []`; `/readyz` degraded with `database=ok`, `cache=unavailable`; 6th failure HTTP 429; Redis restarted and running; owner login restored to 302.
- Browser shell regression re-run: normal mode `{"passed": true, "checks": 9, "failures": []}` and `--english-disabled` mode `{"passed": true, "checks": 4, "failures": []}`.
- Production MFA boundary unchanged and deliberately failing: `manage.py check --deploy --settings=config.settings.production` exits 1 only with `observability.E003`.
- LoginAttempt cleanup, outbox archive rollback/concurrency, real-worker integration, Pillow decode/re-encode, and WorkerHeartbeat ownership are unchanged and tested in the full suite.
- Shared shell regressions introduced during A4 were fixed before final verification: `templates/base.html` restored theme/title/SEO-safe contract, and `LanguageCookieMiddleware` keeps post-payment redirects in the customer's active language.

## Independent Audit Addendum (2026-12-18)

See `docs/reports/MASTER_A1_A4_INDEPENDENT_AUDIT_REPORT.md`. A1.1 security/reliability claims were re-verified: production `/admin/` gate and intentional `observability.E003` remain intact; Redis outage/recovery fallback passed (`tools/redis_outage_throttle_check.py`: passed, no failures); secret scan passed; full pytest 182 passed. No A1.1 critical defect required correction in this audit. No MFA or A5 functionality was added.
