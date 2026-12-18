# Mission A5 Staging Readiness Report

**Date:** 2026-12-18  
**Branch / HEAD:** `main` / `9f685435b9915d6788eb852b43fe45023f438ab1`  
**Working tree:** uncommitted; `README.md` modified, remainder untracked as preserved from prior missions. No commit/push/deploy/reset/clean/branch switch.

## Result

A5 delivers a hardened, observable, recoverable staging-ready configuration. It does **not** approve public production or enable real commerce while open decisions remain.

### Audit findings

- AUD-01 closed: verified capture without reservation group keeps paid capture facts, records durable shortfall and reconciliation issue, creates no fake refund, retry-idempotent.
- AUD-02 closed: cancellation after reservation expiry works without double release; unresolved payments still block unsafe cancellation.
- AUD-03 closed: strict integer money/quantity parsing; ADR-012 explicitly requires multiples of 10 Rial for product/sale prices, so rule preserved and documented; ODD-17/ODD-26 remain open.
- AUD-04 closed: TestGateway restricted to TESTING/DEBUG with flag; production/staging gates forced off.
- AUD-05 closed: removed implicit superuser capability bypass in admin; break-glass requires audited owner role and MFA.
- Reservation expiry/order status closed through transactional Inventory outbox event consumed by Orders; payment initiation rejects expired reservation.
- Unknown payment resolution requires evidence and elevated permission for capture; refund resolution remains unavailable pending policy.

### MFA and access

TOTP RFC 6238 with encrypted secrets, replay prevention, bounded window, throttling, hashed one-time recovery codes with regeneration, server-side session binding, staff-only enrollment, `/admin` and `/dashboard` gate. Production/staging force MFA and fail closed on invalid/missing key. `observability.E003` is not emitted under production check with enforcement enabled.

### Runtime and secrets

Production image runs Gunicorn as non-root UID 10001 with read-only staging root filesystem and internal network. No public PostgreSQL/Redis ports. Required staging secrets have no defaults; production/staging settings tests prove missing/invalid secrets, DEBUG=true, wildcard hosts and missing CSRF origins fail closed. Static/media behavior is explicit (WhiteNoise for collected static, access-checked media route).

### Database and infrastructure

Least-privilege role SQL added and verified on disposable database: app role DML works, DDL and role creation denied. MySQL/Redis source-of-truth rules unchanged; Redis remains cache/broker/throttle only. Production DB connection/statement/lock timeouts configured.

### Backup / restore

Real isolated test passed twice; final run: backup 0.463 s / 397,532 bytes, restore 6.85 s, 8 table counts matched, order `paid|committed|120000`, 15 audit rows and 11 outbox rows restored, captured attempt and media checksum verified, disposable DBs removed. See `BACKUP_AND_RESTORE.md`.

### Observability / Celery

Safe `/healthz`, `/readyz`, staff `/operations/status/` with capability check and 403 for customer/ordinary staff. Indicators cover outbox backlog/dead letters, unknown/mismatch payments, reconciliation issues, captured-uncommitted orders, inventory shortfalls and stale expired reservations. Celery tasks have hard/soft limits, retries, backoff+jitter, `acks_late=True`, documented failure/recovery behavior.

### Staging

`config.settings.staging` and `compose.staging.yaml` validated with Docker Compose config. Separate database/Redis credentials and internal network; migration profile separated; checkout and test adapter closed; real providers unavailable. Runbook in `docs/operations/STAGING_RUNBOOK.md`. Staging not deployed or exposed.

## Test and check counts

- **Pytest: 198 passed, 0 failed, 0 skipped, 0 errors** (231.62 s).
- MFA tests: 13 across `test_mfa.py` (9) and `test_mfa_boundary.py` (4).
- A5 hardening tests: 4 in `test_a5_hardening.py`.
- New commerce regressions: 2 added (expired reservation event, unknown resolution evidence/elevation).
- Ruff: pass; MyPy: 168 files pass; Import-linter: 17/17 contracts kept.
- Django test check: 0 issues; production deploy check: 0 issues.
- Migration drift: no changes; disposable empty migration/reverse/reapply: pass.
- pip-audit: no vulnerabilities; npm audit: 0 vulnerabilities.
- Frontend build: pass; validate: 44 templates pass.
- Docs validators: pass (0 structural errors; expected historical warnings only).
- Compose config dev/staging: pass; compose services healthy; worker ping pong.
- Load test: 0 errors, 14.65/51.97/66.14 RPS at concurrency 1/4/8 (local dev server, small dataset; no SLO claimed).

## Limitations / unverified

- Real browser workflows were previously verified in A1.1–A4 and artifacts remain, but were **not rerun** in this A5 pass because the Playwright npm package is not installed in this environment. This is an open verification item before final staging sign-off.
- Remote GitHub Actions workflow was not executed; local equivalent checks passed. CI workflow file was updated with new lint paths, MFA migration reversibility and production check.
- No external penetration test, public staging deployment, external monitoring vendor, secret-manager vendor, or provider integration was performed.
- Production backup RPO/RTO cannot be claimed from test-scale timings.
- Real payment providers remain disabled; no real network/payment authorization exists by policy.

## Decisions still required from owner

1. Shipping policy (ODD-02), DOA/refund (ODD-03), tax (ODD-04).
2. Currency display (ODD-17) and functional/multi-currency (ODD-26).
3. BalePay (ODD-18) and Zarinpal verification (ODD-28) contracts/credentials.
4. Backup retention duration and independent key-storage/vault choice.
5. Monitoring/log collector provider or acceptance of provider-neutral endpoints.
6. Authorization to deploy isolated staging and schedule independent review.
7. Playwright-enabled browser E2E rerun in a prepared environment.

## Final verdict

**Controlled staging readiness: achieved for the implemented technical scope, with one disclosure item (A5 browser E2E not rerun) and open business/provider gates. Public production: not approved.**
