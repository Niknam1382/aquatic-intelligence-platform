# Production Operations (A5)

**Status:** Production-style runtime, observability, Celery hardening, PostgreSQL timeouts and least-privilege role support are implemented. Public production remains blocked by open business/provider decisions.

## Runtime

- `Dockerfile.production` builds frontend assets and runs Django WSGI under Gunicorn (`config.gunicorn.conf.py`), not `runserver`.
- Container runs as non-root UID 10001 (`appuser`). Static assets are collected into `/app/staticfiles` and served with WhiteNoise; media stays behind the application route. Staging Compose mounts media/static volumes and uses read-only root filesystem plus `/tmp` tmpfs.
- `config/settings/production.py` forces `DEBUG=False`, rejects `DJANGO_DEBUG=true`, requires a long secret, explicit `ALLOWED_HOSTS` with no wildcard, `POSTGRES_PASSWORD`, and a valid `AIP_MFA_ENCRYPTION_KEY`. Secure cookies, CSRF, HSTS, SSL redirect and proxy header are enabled.
- Checkout and test payment adapter flags are forced off in production/staging.
- Database connection reuse is 60 s with `connect_timeout`, `statement_timeout=30000 ms`, `lock_timeout=5000 ms` defaults (environment-tunable).

## Secrets

- No production secret has a usable default. Staging Compose uses required interpolation variables for Django secret, allowed hosts, CSRF trusted origins, MFA key, PostgreSQL app/migrate passwords, and Redis password.
- Separate credentials are required per environment; do not reuse development passwords or live payment credentials in staging.
- Do not commit secrets or bake them into images. Use a secret file or secret manager injection at deploy time.
- Rotation: generate new value, update secret store/environment, restart affected web/worker/scheduler services for secret values, and rotate MFA key only with an approved re-enrollment plan. Rotate database/Redis passwords with role owner and service restart. Record rotation in operations log.

## Least-privilege database roles

`tools/setup_db_roles.sql` defines:

- `migrate`: schema owner, runs migrations.
- `app`: runtime web/worker/scheduler; DML only, no DDL, no superuser.
- `backup`: read-only dump role.
- `reporting`: read-only operational reporting role.

Runtime environment uses `POSTGRES_APP_USER` and `POSTGRES_APP_PASSWORD` while migrations use `POSTGRES_USER`/`POSTGRES_PASSWORD`. Local check proved the app role can INSERT/SELECT granted tables but cannot `CREATE TABLE` in `public` or `CREATE ROLE`.

## Celery tasks

| Task | Owner | Trigger | Soft/Hard limit | Retry | Idempotency key | Failure behavior | Indicator |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `jobs.tasks.process_outbox` | jobs | Beat / worker queue | 60/90 s | 3, backoff 5–300 s, jitter, DB errors | Outbox `event_id` + processed-event dedupe | Row remains pending/dead-letter per outbox policy | pending/processing/dead-letter/oldest age |
| `jobs.tasks.archive_outbox` | jobs | Beat | 60/90 s | 3, backoff 5–300 s, jitter | Bounded processed rows | Rows remain; next run retries | archive/pending counts |
| `jobs.tasks.worker_heartbeat` | jobs | Beat | 20/30 s | 2, backoff 2–30 s, jitter | Heartbeat kind/name upsert | Heartbeat runs stale | worker health |
| `jobs.tasks.scheduler_heartbeat` | jobs | Beat | 20/30 s | 2, backoff 2–30 s, jitter | Heartbeat kind/name upsert | Scheduler runs stale | scheduler health |
| `identity.tasks.cleanup_login_attempts` | identity | Beat | 30/60 s | 3, backoff 5–300 s, jitter | Bounded expired rows only | Rows remain; next run retries | throttle cleanup logs |
| `inventory.tasks.expire_reservations` | inventory | Beat | 60/90 s | 3, backoff 5–300 s, jitter | Reservation group state + outbox event | Active group stays until next bounded run | inventory expired/stale indicators |
| `payments.tasks.reconcile_payments` | payments | Beat | 90/120 s | 3, backoff 10–600 s, jitter | Attempt/claim token + outbox dedupe | Unknown attempts stay unresolved | unknown attempts, mismatch issues, backlog |

All tasks use `acks_late=True`, bounded limits, and retry only transient database/operational errors. No task silently resolves unknown payments or releases business reservations outside ADR policy. Cross-module expiry uses the transactional outbox event consumed by Orders.

## Observability

- `GET /healthz` — liveness (no dependency calls).
- `GET /readyz` — database, cache, worker, scheduler, safe `operations` indicators. Database failure returns 503; Redis/worker/scheduler degradation reports `degraded` without exposing credentials.
- `GET /operations/status/` — staff-only operator dashboard requiring `observability.read`; JSON/log-safe indicators include outbox backlog/dead letters, unknown payment attempts, amount-mismatch attempts, reconciliation issues, captured-but-uncommitted orders, inventory shortfalls and reservation-expiry inconsistencies.
- Request logging includes correlation ID via existing middleware; never log secrets or payment/customer payloads.
- No external monitoring vendor is selected. The provider-neutral integration point is `/readyz` plus structured logs/JSON metrics for a future approved collector.

## Migration and deployment procedure

1. Run `manage.py migrate --noinput` as the migration role in a separate migrate job/profile.
2. Run `manage.py collectstatic --noinput` as the migrate job.
3. Start web, worker, scheduler with the runtime app role and no database/Redis host ports exposed.
4. Verify `/healthz`, `/readyz`, worker ping, scheduler heartbeat and an MFA-protected admin login.
5. Run smoke checks and backup verification before directing traffic.

## Feature gates

Even with MFA and runtime hardening done, these decisions still block safe real commerce: ODD-02 shipping, ODD-03 DOA/refund, ODD-04 tax, ODD-17 store currency display, ODD-18 BalePay, ODD-26 functional/multi-currency, ODD-28 Zarinpal verification. Staging keeps checkout/test adapter disabled and real providers unavailable.


## Final acceptance corrections (2026-12-18)

- PostgreSQL role setup: connect `tools/setup_db_roles.sql` to the target database as the bootstrap cluster admin (`aip_admin` in the staging compose profile). Default privileges are database-local; running the script against the `postgres` maintenance database does not grant application table access.
- The staging Gunicorn container serves `/healthz` for its container healthcheck with `X-Forwarded-Proto: https` because staging forces HTTPS redirect and trusts only the proxy header.
- Backup encryption key should be provisioned as a file via `AIP_BACKUP_ENCRYPTION_KEY_FILE` from an independent secret store, outside the repository and backup storage.

## A6 intelligence layer gates

- Production must keep `AIP_AI_FAKE_ADAPTER_ENABLED=false`, `AIP_GSC_ADAPTER=unavailable`, `AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED=false`, `AIP_KNOWLEDGE_SCIENTIFIC_REVIEW_ENABLED=false`, and `AIP_AI_RETENTION_DAYS` unset until ODD-09 (scientific review), ODD-10 (AI retention), and provider decisions are approved.
- No real paid AI or Google Search Console provider is configured or called in default, staging, production, or CI test paths. Real provider use additionally requires an explicit HTTPS allowlist (`AIP_AI_ALLOWED_HOSTS`) and an owner-entered API key encrypted by `AIP_AI_ENCRYPTION_KEY`.
- A6 acceptance switches `Dockerfile.production` to a pinned Debian 13 (Trixie) base. The two A5 CRITICAL findings are removed, while 15 unique unfixed HIGH CVEs remain per `docs/reports/A6_CONTAINER_SECURITY_REMEDIATION_REPORT.md`; public production remains not approved until the owner accepts the residual findings and CI confirms the scanned image.
