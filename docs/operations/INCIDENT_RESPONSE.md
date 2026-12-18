# Incident Response Runbooks (A5)

These runbooks are provider-neutral and safe for staging or controlled production. Do not include secrets or private customer/payment payloads in tickets or chat.

## PostgreSQL unavailable

1. `/readyz` returns 503 and `checks.database=error`.
2. Stop web writes if needed; keep worker paused to avoid retry storms.
3. Check container/service health, disk space, credentials, and network isolation.
4. Restore service or fail over only through the approved deployment procedure. If data is corrupted or lost, follow [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md).
5. Run migrations check, `/healthz`, `/readyz` and smoke checks after recovery.

## Redis unavailable

1. Web continues serving ordinary requests; login and rate-limited flows fail closed with 503 where the throttle fallback cannot operate.
2. `readyz` reports cache unavailable and asynchronous degraded; sessions, payments, orders, inventory, audit and outbox remain in PostgreSQL.
3. Restore Redis, verify cache probe and worker/scheduler connectivity; no data reconciliation is needed for Redis cache/broker state because it is not source of truth.

## Worker unavailable

1. `readyz` reports worker stale/unknown or async degraded; outbox backlog and oldest pending age rise.
2. Check worker container logs and `celery -A config inspect ping`.
3. Restart one worker; confirm heartbeat and outbox drain. Do not delete pending outbox rows.

## Scheduler unavailable

1. Scheduler heartbeat becomes stale; periodic tasks stop while manual worker tasks may still run.
2. Check scheduler process and `/tmp/celerybeat-schedule` volume/tmpfs; restart scheduler.
3. Confirm `jobs.tasks.scheduler_heartbeat` updates and Beat schedule resumes.

## Outbox backlog or dead-letter growth

1. Inspect `/operations/status/` and Outbox admin (requires `observability.read`/`jobs.manage` capability and MFA in staging/production).
2. Identify event type and failure classification; fix the handler/input first.
3. Replay dead letters only through the audited admin action after root cause is fixed; never bypass event dedupe or mutate payloads directly.
4. Verify pending/dead-letter counts decrease and processed events remain idempotent.

## Unknown payment attempt

1. Keep status `unknown`; do not mark captured/failed from guesswork.
2. Look up provider authority/evidence through an approved provider channel or bank statement. Do not log secrets.
3. Use `payments.services.resolve_attempt` with reason and `evidence_ref`. `resolved_not_paid` needs `payments.reconcile`; `resolved_captured` also needs `payments.provider.manage`. `resolved_refunded` remains unavailable until ODD-03/ODD-04 are approved.
4. Record ticket reference, actor, time and evidence; verify audit and reconciliation issue closure.

## Captured order awaiting stock commitment

1. Check order state `financial_status=paid`, `stock_status=needs_stock_resolution`, inventory shortfall and reconciliation issue.
2. Do not fabricate a refund. Preserve capture evidence.
3. Replenish/resolve stock through approved inventory services and staff workflow; monitor high-priority issues.

## Inventory shortfall / reservation inconsistency

1. Use `/operations/status/` inventory indicators and inventory movement history.
2. Check row-lock/constraint failures, expired groups, and stale allocations.
3. Correct through inventory services only; never edit bucket counters directly. Re-run bounded expiry/reconciliation tasks.

## Backup failure

1. Tool exits non-zero and prints safe error; no `complete: true` manifest is written for partial output.
2. Check disk space, PostgreSQL connectivity, key availability, media path permissions.
3. Fix cause and retake backup; verify checksum and manifest. Record failure and backup age.

## Restore operation

Follow [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md). Restore to a separate target first, verify counts/constraints/media and application health, then schedule cutover with owner approval.

## MFA recovery

1. Owner/MFA holder uses one recovery code from `/account/mfa/recovery-codes/` or `/account/mfa/verify/`.
2. Regenerate recovery codes immediately after recovery use.
3. If both device and codes are lost, perform documented break-glass owner-role recovery only with two-person approval and audit; no undocumented support bypass exists.

## Secret rotation

1. Generate new secret/key in approved secret store.
2. Update environment/secret injection for affected services; restart web/worker/scheduler.
3. For database/Redis, update role password and service config together; verify readiness.
4. For MFA key rotation, plan user re-enrollment or migration before changing the key; never invalidate all factors without an approved recovery plan.

## Certificate / HTTPS expiry

1. Alert before expiry through the future approved monitoring collector; staging/production require HTTPS redirect and secure cookies.
2. Replace certificate at the approved reverse proxy; verify TLS chain and HSTS/secure cookie headers.
3. Test `/healthz` and MFA login over HTTPS. Do not disable HSTS or SSL redirect to work around an expired certificate.


## Verified staging degradation and recovery (2026-12-18)

- Redis stopped: `/readyz` returned HTTP 200 `status: degraded`, `database: ok`, `cache: unavailable`, `asynchronous: degraded`. Redis restart restored `status: ok`.
- Worker stopped past heartbeat age: `/readyz` returned HTTP 200 `status: degraded`, `database: ok`, `cache: ok`, `worker: stale`, `scheduler: stale`. Worker restart restored `worker: ok`, `scheduler: ok`.
- PostgreSQL role outage and MFA recovery were verified by the unit/integration suite (database failure returns 503; recovery code flow verified in browser and tests), not by stopping the staging database container during this pass.
- Backup failure and restore failure are fail-closed: exit code 1, no success output, target database not created when validation fails.
