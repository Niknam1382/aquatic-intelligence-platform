# Master A1–A5 Hardening Report

**Date:** 2026-12-18  
**Branch:** `main`  
**HEAD:** `9f685435b9915d6788eb852b43fe45023f438ab1`  
**Git status:** 24 status entries; `README.md` modified; all other project files untracked in the working tree (2 tracked files total). No commit, push, reset, clean, branch switch, or public deployment was performed.

## 1. Audit closure

| Finding | Result | Evidence |
| --- | --- | --- |
| AUD-01 capture without reservation group | Closed | `payments.services.fulfil_captured` preserves capture/paid state, records durable `InventoryShortfall`, opens high-priority reconciliation issue, does not create refund, and is retry-idempotent. Existing regression `test_capture_without_reservation_group_records_shortfall_and_keeps_paid` plus full suite pass. |
| AUD-02 cancellation after reservation expiry | Closed | `checkout.cancel_services.cancel_order` handles expired/released groups without double release; unpaid order cancellation and PaymentIntent cancellation follow rules; unresolved attempts block cancellation per service. Regression `test_cancel_unpaid_order_after_reservation_expiry` passes. |
| AUD-03 strict money/quantity parsing | Closed | `parse_integer` rejects fractional/ambiguous values. The multiple-of-10-Rial catalog rule is explicitly required by ADR-012 (financial ledger, whole Toman display) and `SYSTEM_ARCHITECTURE.md` A-09; preserved and documented. No new price precision policy invented. ODD-17/ODD-26 remain open. |
| AUD-04 TestGateway isolation | Closed | `ensure_test_provider` refuses outside permitted TESTING/DEBUG runtime; production/staging force `AIP_PAYMENT_TEST_ADAPTER_ENABLED=False` and checkout off; provider registry does not expose TestGateway in production. Existing tests pass. |
| AUD-05 superuser bypass | Closed | Removed implicit `is_superuser` bypass from catalog, identity, core, audit, and jobs admin capability checks. Break-glass administration requires the audited `owner` role and MFA; documented in `docs/security/MFA_AND_ACCESS_CONTROL.md`. New test proves superuser without role is denied. |
| Reservation expiry/order consistency | Closed | Inventory expiry emits `inventory.reservation_expired` in the same transaction; Orders outbox handler calls idempotent `orders.services.apply_reservation_expired` to normalize unpaid reserved orders to `released`. Expired reservation blocks `payments.initiate` with `ConflictError`. New regression covers event processing, duplicate delivery, and cancellation. |
| Unknown payment attempts | Closed for workflow; provider limits remain explicit | `resolve_attempt` requires non-empty `evidence_ref`; `resolved_captured` also requires elevated `payments.provider.manage`; `resolved_refunded` remains unavailable (ODD-03/ODD-04). Audit/reconciliation records actor, reason, evidence. New regression verifies missing evidence and denied elevation keep state unknown. |

## 2. A5 implementation summary

### MFA (ADR-007)

- New models `MFADevice`, `RecoveryCode`; migration `identity.0003_mfa_device_recovery_code`.
- `apps/l1/identity/mfa.py`: RFC 6238 TOTP (SHA-1, 6 digits, 30 s, ±1 window), Fernet-encrypted secrets, replay protection via `last_used_step`, high-entropy one-time recovery codes stored as PBKDF2 hashes, regeneration invalidates old codes, per-user throttling, audit events, server-side session binding with max-age.
- Views `/account/mfa/setup/`, `/account/mfa/verify/`, `/account/mfa/recovery-codes/` and templates.
- `MFARequiredMiddleware` gates `/admin` and `/dashboard` when `AIP_MFA_ENFORCED=True`; forged client fields are ignored. Production forces enforcement and validates the key. `observability.E003` remains only for disabled enforcement and is absent when production check runs with MFA enforced.
- Production check: `System check identified no issues (0 silenced)`; exit 0.

### Production runtime and staging

- `Dockerfile.production`: multi-stage build, Gunicorn WSGI, non-root `appuser` UID 10001; no secrets in image.
- `config/gunicorn.conf.py`: bounded workers/threads/timeouts, graceful shutdown, request recycling.
- `config/settings/production.py`: explicit allowed hosts, no wildcard, DEBUG false, HSTS/SSL/cookies/CSRF, WhiteNoise static storage, DB connect/statement/lock timeouts, provider gates closed.
- `config/settings/staging.py`: production-like isolated staging settings, MFA enforced, checkout/test adapter off, explicit CSRF origins required.
- `compose.staging.yaml`: isolated project name, internal network, no host ports for PostgreSQL/Redis, separate volumes, required staging secrets, migrate profile, web/worker/scheduler health checks, read-only rootfs with `/tmp` tmpfs, no test adapter/live credentials. `docker compose -f compose.staging.yaml config -q` exit 0.
- Dependencies pinned and lock refreshed: `cryptography==51.0.1`, `gunicorn==27.0.1`, `whitenoise==6.12.0`.

### Database roles

`tools/setup_db_roles.sql` defines migrate/app/backup/reporting roles with app DML-only privileges. Disposable PostgreSQL verification: app role INSERT/SELECT succeeded on granted table; `CREATE TABLE` failed with `permission denied for schema public`; `CREATE ROLE` failed with `permission denied to create role`. Disposable DB/role were removed after check.

### Observability and operations

- Existing health endpoints preserved. `/readyz` includes safe `operations` indicators; `/operations/status/` staff dashboard requires `observability.read`.
- Indicators include outbox pending/processing/dead-letter/oldest age, unknown payments, amount mismatch, reconciliation issues, captured-uncommitted orders, inventory shortfalls, expired-still-active reservations.
- `docs/operations/PRODUCTION_OPERATIONS.md`, `INCIDENT_RESPONSE.md`, `STAGING_RUNBOOK.md`, `BACKUP_AND_RESTORE.md` added.

### Celery and background jobs

All registered tasks have bounded soft/hard time limits, `acks_late=True`, max retries, exponential backoff with jitter, and transient DB-error autoretry. Documented in `PRODUCTION_OPERATIONS.md`. No auto-resolution of unknown payments; expiry uses outbox event; no infinite retry loop.

### Backup and restore

`tools/backup_restore.py` implements encrypted custom-format PostgreSQL dump + encrypted media archive, SHA-256 checksums, atomic complete manifest, safe structured logs and exit codes. `tools/backup_restore_check.py` performs a repeatable isolated restore test.

Fresh verified run (2026-12-18): passed; backup duration 0.463 s, size 397,532 bytes; restore duration 6.85 s; source/target row counts matched across 8 representative tables including users, catalog, inventory, order, payment attempt/intent, audit (15) and outbox (11); restored order `paid|committed|120000`; captured attempts 1; media SHA-256 matched. Primary dev DB not modified. Full details in `BACKUP_AND_RESTORE.md`.

## 3. Checks and exact counts

| Check | Result |
| --- | --- |
| Full Pytest | **198 passed, 0 failed, 0 skipped, 0 errors** in 231.62 s |
| Ruff (apps/config/tests/tools) | Passed (`All checks passed!`) |
| MyPy (apps/config) | Passed (168 source files, no issues) |
| Import-linter | 17 contracts kept, 0 broken |
| Django check (test settings) | 0 issues |
| Production deploy check with MFA enforced | 0 issues, exit 0 |
| Migration drift | `No changes detected` |
| Empty-DB migration on disposable DB | exit 0 |
| Identity migration reverse to 0002 and reapply to 0003 | both exit 0; 0003 applied |
| Secret scan | passed (329 files at earlier run; docs recheck below) |
| pip-audit | no known vulnerabilities, exit 0 |
| npm audit --audit-level=high | 0 vulnerabilities, exit 0 |
| Frontend build / validate | build exit 0; validation passed (44 templates) |
| Docs validators (A0.2, A0.4, A0.5, A4) | passed, 0 structural errors |
| Docker Compose config (dev and staging) | both exit 0 |
| Compose health | postgres/redis/web/worker/scheduler healthy |
| Worker ping | pong, 1 node online |
| Backup/restore disposable check | passed (above) |
| Load test | 0 errors across 1/4/8 concurrency levels; see below |
| Browser workflows | Prior A1.1–A4 artifacts retained; not rerun here because Playwright package is not installed in this environment (`no_playwright`). Frontend build/validate and 198 pytest passed. |

### Load-test measurement (non-destructive local GET test)

`tools/load_test.py` against local dev server on 127.0.0.1:8019, paths `/fa/,/en/,/readyz,/healthz`, 30 requests per level:

| Concurrency | Throughput RPS | Mean ms | p50 ms | p95 ms | Errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 14.65 | 68.21 | 67.41 | 102.72 | 0 |
| 4 | 51.97 | 70.18 | 77.82 | 118.09 | 0 |
| 8 | 66.14 | 114.17 | 138.04 | 163.16 | 0 |

These are local dev-server, small-dataset measurements; no production SLO or capacity claim is made. Run under Gunicorn against staging data before setting targets.

## 4. Security testing

Test suite covers authentication, MFA, session binding, RBAC capability checks, CSRF-protected views, XSS/template validation, SQL/query constraints, file/media access rules, host/redirect handling, throttling, payment callback forgery/replay/amount mismatch, order ownership, staff privilege boundaries and audit immutability from A1.1–A4 plus A5 tests. Dependency audit reported no known vulnerabilities. No external professional penetration test was performed and none is claimed.

## 5. Files created/modified in A5

Key A5 files: MFA models/migration/module/views/templates/middleware, `config/settings/staging.py`, `config/settings/production.py`, `config/settings/base.py`, `config/gunicorn.conf.py`, `Dockerfile.production`, `compose.staging.yaml`, `tools/backup_restore.py`, `tools/backup_restore_check.py`, `tools/setup_db_roles.sql`, `tools/load_test.py`, `tests/test_a5_hardening.py`, `tests/test_mfa.py`, `tests/test_mfa_boundary.py`, `tests/test_commerce_domain.py`, `apps/l0/core/hooks.py`, `apps/l0/observability/{services,views,urls,checks}.py`, `apps/l0/jobs/{tasks,services,admin}.py`, `apps/l1/identity/{models,views,mfa,middleware,services,tasks,admin}.py`, `apps/l2/{inventory,payments,orders}/{services,tasks,handlers,apps,admin}.py`, templates/observability, docs listed above, reports. Existing repo-wide untracked files from earlier A1.1–A4 remain preserved; `README.md` was already modified before A5 and was extended.

## 6. Remaining production blockers and user decisions

A5 staging readiness does **not** equal public production approval. Still open/blocking real commerce:

- ODD-02 shipping policy.
- ODD-03 DOA/refund policy (also blocks `resolved_refunded`).
- ODD-04 tax.
- ODD-17 store currency display.
- ODD-18 BalePay contract.
- ODD-26 functional/multi-currency.
- ODD-28 Zarinpal sandbox/verification.
- Backup retention duration and independent key-storage provider/vault choice.
- External monitoring/log collector vendor (provider-neutral endpoints exist).
- Real MFA recovery support procedure owner approval and time-sync/NTP operational assumption.
- Real browser E2E rerun after environment gets Playwright (previous A1.1–A4 evidence retained).
- Independent review and user authorization before staging deployment or any commit/push.

## 7. Verdict

All material A1.1–A4 audit findings are closed or explicitly bounded by open policy. A5 security, runtime, backup/restore, observability, Celery, database-role and staging configuration work is implemented and checked. **Staging readiness: ready for controlled, isolated staging verification after independent review, with real providers and commerce gates closed. Public production readiness: not approved while the open business/provider decisions remain.**
