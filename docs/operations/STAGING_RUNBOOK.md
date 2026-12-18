# Staging Runbook (A5)

**Status:** Isolated staging configuration is reproducible and validated with `docker compose -f compose.staging.yaml config`. Staging was not deployed publicly and no real payment provider is enabled.

## Isolation checklist

- Separate `.env.staging` / secret injection file (not committed) with unique values:
  - `STAGING_DJANGO_SECRET_KEY`
  - `STAGING_ALLOWED_HOSTS` (explicit host, no wildcard)
  - `STAGING_CSRF_TRUSTED_ORIGINS` (explicit HTTPS origin)
  - `STAGING_MFA_ENCRYPTION_KEY`
  - `STAGING_POSTGRES_DB` (default `aip_staging`)
  - `STAGING_POSTGRES_ADMIN_USER` (default `aip_admin`) / `STAGING_POSTGRES_ADMIN_PASSWORD` - bootstrap cluster admin only
  - `STAGING_POSTGRES_MIGRATE_USER` / `STAGING_POSTGRES_MIGRATE_PASSWORD`
  - `STAGING_POSTGRES_APP_USER` / `STAGING_POSTGRES_APP_PASSWORD`
  - `STAGING_REDIS_PASSWORD`
  - separate backup encryption key in an independent secret store
- Staging uses its own PostgreSQL and Redis containers on an internal Docker network. No database or Redis ports are published to the host.
- Staging must not reuse live customer, payment, SMTP or provider credentials.
- `config.settings.staging` extends production security, sets `DEBUG=False`, `AIP_MFA_ENFORCED=True`, and forces checkout/test adapter off.

## Bring-up procedure

1. Create staging network/volumes with `docker compose -f compose.staging.yaml --env-file .env.staging up -d postgres redis`.
2. Provision least-privilege roles using `tools/setup_db_roles.sql`. Connect psql to the target database (not the `postgres` maintenance database), as cluster admin `aip_admin`, with `-v db=aip_staging` and role/password variables. Schema grants and default privileges apply to the database psql is connected to. This creates non-superuser `aip_migrate`, `aip_app`, `aip_backup`, `aip_reporting`.
3. Build and run migration profile: `docker compose -f compose.staging.yaml --env-file .env.staging --profile migrate run --rm migrate`. The migrate service resets the image entrypoint and runs `manage.py migrate` + `collectstatic` using `aip_migrate`.
4. Start application: `docker compose -f compose.staging.yaml --env-file .env.staging up -d web worker scheduler`.
5. Verify:
   - `docker compose -f compose.staging.yaml ps` shows healthy postgres, redis, web, worker.
   - `curl http://<staging-host>/healthz` returns 200 through the TLS boundary. The container liveness probe sends `X-Forwarded-Proto: https` because staging forces `SECURE_SSL_REDIRECT`; direct HTTP without the trusted proxy header returns 301.
   - `/readyz` shows database/cache/worker/scheduler ok and operations indicators.
   - `celery -A config inspect ping` returns pong; scheduler heartbeat updates.
   - An enrolled staff account can log in only after TOTP/recovery verification; `/admin/` redirects to MFA before verification.
   - Customer catalog routes work without staff MFA.
6. Seed only non-production staging test data (no real customers).
7. Run smoke tests and `tools/backup_restore_check.py` against staging credentials/endpoint after adapting connection env; record results.
8. Keep real providers (`zarinpal`, `balepay`) disabled and keep ODD gates closed.

## Health and observability checks

- Web liveness: `/healthz`.
- Readiness: `/readyz` (200 degraded when Redis/worker/scheduler is down; 503 when database is down).
- Operator dashboard: `/operations/status/` (staff + `observability.read`; MFA enforced).
- Outbox/worker/scheduler status via dashboard and health endpoints.
- Logs: JSON structured logs, correlation ID; check no secrets/payment payloads.

## Backup/restore smoke

1. Confirm independent backup key is present in staging secret injection, not in backup volume.
2. Run `python tools/backup_restore.py backup --out-dir <staging-backup> --label staging --media-dir <media>` with staging DB credentials.
3. Verify manifest `complete: true` and checksums.
4. Restore into a disposable target DB and media directory; verify counts, migrations, health and media.
5. Do not restore over the staging source database without an approved recovery decision.

## Feature flags review before any staging demo

- `AIP_COMMERCE_CHECKOUT_ENABLED=false`
- `AIP_PAYMENT_TEST_ADAPTER_ENABLED=false`
- Real payment providers unavailable/disabled.
- Open decisions still blocking real commerce: ODD-02 shipping, ODD-03 DOA/refund, ODD-04 tax, ODD-17 store currency display, ODD-18 BalePay, ODD-26 functional/multi-currency, ODD-28 Zarinpal verification.
- No public exposure without explicit authorization.

## Rollback

- Keep previous image tag and database backup.
- Stop web/worker/scheduler, restore previous image/config, or restore verified backup to a new DB and switch configuration.
- Never run destructive reset/clean on staging without owner approval.


## Local acceptance override and verified run (2026-12-18)

Optional loopback-only override: `compose.staging.local.yaml` publishes Gunicorn on `127.0.0.1:${STAGING_WEB_PORT:-8090}:8000`. PostgreSQL and Redis stay internal.

```bash
docker compose -f compose.staging.yaml -f compose.staging.local.yaml --env-file .env.staging config
docker compose -f compose.staging.yaml -f compose.staging.local.yaml --env-file .env.staging up -d postgres redis
# provision roles against aip_staging as described above, then:
docker compose -f compose.staging.yaml -f compose.staging.local.yaml --env-file .env.staging --profile migrate run --rm migrate
docker compose -f compose.staging.yaml -f compose.staging.local.yaml --env-file .env.staging up -d web worker scheduler
```

Verified on disposable project `aquatic-intelligence-platform-staging` (separate volumes, database `aip_staging`, loopback port 8090 only; no PostgreSQL/Redis host port):

- Services: postgres healthy, redis healthy, web healthy (Gunicorn), worker healthy, scheduler running.
- `docker top` shows Gunicorn master + 2 workers as UID 10001/appuser; Celery worker and Beat also UID 10001. The image has no `ps` binary, so `docker top` was used.
- Web root filesystem is read-only (`touch /app/rotest` fails); `/tmp` and the media volume are writable. Static assets served by WhiteNoise (`/static/dist/app.css` 200). Headers include CSP, HSTS, X-Frame-Options DENY, nosniff, Referrer-Policy same-origin, Secure SameSite=Lax language cookie.
- Effective settings: `DEBUG=False`, `AIP_MFA_ENFORCED=True`, checkout and test adapter flags false, runtime DB user `aip_app`, strict `ALLOWED_HOSTS`. Invalid Host gets 400.
- `ensure_test_provider` raises `UnavailableError`; provider table is empty; TestGateway cannot load.
- `/admin/` anonymous redirects to login; `/admin/login/` renders 200 but login requires MFA; `/operations/status/` anonymous 403.
- `/readyz` reported `ok` (database/cache/worker/scheduler ok, indicators present). With Redis stopped: `degraded`, `cache: unavailable`, HTTP 200; after restart: `ok`. With worker stopped past heartbeat age: `degraded`, `worker: stale`, `scheduler: stale`, HTTP 200; after restart: `ok`.
- Worker logs show periodic `jobs.tasks.process_outbox` and `scheduler_heartbeat` execution; Beat logs show scheduled task dispatch.
- Role checks in the running stack: `aip_app` DML works and `CREATE TABLE` denied; `aip_backup` dumped 221,212 bytes; `aip_reporting` read migrations (37 rows) and DDL denied.

Teardown (only for this disposable acceptance project; never for the development project):

```bash
docker compose -f compose.staging.yaml -f compose.staging.local.yaml --env-file .env.staging down -v
```
