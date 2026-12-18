# ADR-017 — Deployment topology and growth path

- **Status:** Proposed (revised in Mission A0.1)
- **Date:** 2026-12-15

## Context

The platform must be economical and simple to operate. The mission proposes one VPS with Docker Compose and rejects Kubernetes and microservices. State must be externalized so the app can scale beyond one process or server later. Growth triggers must be concrete.

## Decision

**Production initial topology (one VPS, Docker Compose):**
- `caddy` — reverse proxy, automatic TLS, serves static files (collected Django static and built assets), request size limits, edge rate limits.
- `web` — Django 6.1 via gunicorn (2–4 sync workers, configurable). Runs storefront, custom dashboard, Django Admin, payment callbacks, and HTMX endpoints.
- `worker` — Celery worker consuming outbox and task queues (ADR-005).
- `scheduler` — Celery Beat dispatching periodic jobs (reservation expiry, payment reconciliation, outbox cleanup, index refresh, SEO audit, report snapshots, backup dispatch).
- `postgres` — PostgreSQL 18 with the business database and the separate `aip_private` database (ADR-013). Data on a named volume.
- `redis` — cache, rate-limit counters, Celery broker. Internal network only, password-protected. Sessions are stored in PostgreSQL (ADR-007), not in Redis; no Redis distributed locks are used (ADR-006).
- Volumes for PostgreSQL data and, if the chosen media backend is local (ODD-06), media; otherwise media goes to object storage.
- **Private ledger boundary:** in Stage 1 the `web` process holds both the business DB role and the owner-ledger DB role (separate credentials). The separate database is not a full process boundary; the accepted residual risk and the Stage 2 isolated owner-ledger process are defined in ADR-013 and ODD-27.

All containers run in a private Docker network. Only `caddy` publishes ports 80 and 443. Databases and Redis are never exposed to the internet. Containers run as non-root users with minimal Linux capabilities. Secrets are injected as environment variables from a `.env` file outside Git (owner-only file permissions) or Docker secrets; no secret is baked into images.

**Environments:**
- **Development:** Docker Compose with web, database, Redis, worker (no TLS, debug settings, local media, mock payment gateway, AI disabled or pointed to a local stub).
- **Staging:** Same image composition as production on a small VPS or the same VPS with separate project name and databases. Zarinpal sandbox and test data only. Backups tested here.
- **Production:** as above, single VPS, monitored, backed up.

Settings are split by environment via environment variables and separate settings modules (`config/settings/base.py`, `dev.py`, `staging.py`, `prod.py`). No environment-specific code paths in domain modules.

**Lifecycle:**
- Build: immutable image tagged with Git commit SHA.
- Migrations: pre-deploy step runs `manage.py migrate` (and `migrate --database=private_ledger`), then restarts web/worker/scheduler. Migration and deploy logs are recorded.
- Static: `collectstatic` during image build or release to the served volume.
- Rollback: redeploy previous image tag. Migrations must be backward-compatible for one release (expand/contract pattern) so the previous version still runs. Destructive migrations are a separate later release.
- Health checks: `/healthz` (process alive, web), `/readyz` (database, Redis reachability, migration state). Docker Compose health checks and external uptime monitoring.
- Logging: JSON structured logs to stdout, collected by the Docker logging driver or a small log shipper; rotated.
- Database connections: gunicorn workers use persistent connections with `CONN_MAX_AGE` and health checks; connection pooling (PgBouncer) is added only when connection count becomes a bottleneck.

**Private ledger isolation stages (ADR-013, ODD-27):**
- Initial stage: one application process family with per-component narrow business roles; **only the `web` process holds the `aip_private` credential** (owner routes only); `worker` and `scheduler` have no private credential or connection alias; backup/migration use separate credentials and keys; residual risk of `web`-process or host compromise is explicitly accepted by the owner before production.
- Stronger stage (not built now): move `private_ledger` and its route to a separate owner-ledger process/container with independent credentials and network policy; the business web/worker/scheduler lose private DB credentials.

**Growth path (no rewrite):**
- Stage 1: one VPS. Scaling trigger: p95 server response time above budget under normal load, or CPU sustained above 70% at peak, or memory pressure causing database eviction.
- Stage 2: move PostgreSQL to a separate managed host or second VPS (externalized state already). Update connection env vars only. Trigger: database CPU or disk IO becomes the bottleneck.
- Stage 3: run two or more `web` instances behind a load balancer with shared PostgreSQL, Redis, and object storage. Sessions are in PostgreSQL and cache is in Redis, so no code changes are needed. Trigger: web CPU saturation with database healthy.
- Stage 4: move `worker` to its own host if task load competes with web resources. Trigger: queue latency exceeds the configured target or worker CPU starves web.
  - Only one VPS is assumed for backups destination; offsite backup storage is external and encrypted.
- Customer-facing payment result pages are served by the `web` process, never by a worker; workers reconcile payments and send notifications.

## Alternatives considered

1. **Kubernetes.** Rejected: operational cost far exceeds current needs.
2. **Platform-as-a-service (managed containers).** Possible, but provider availability and cost inside Iran are uncertain; Compose on a VPS is portable and cheap.
3. **Separate DB host from day one.** Rejected for initial cost. The path exists without redesign.
4. **SQLite / no Redis.** Rejected: concurrency, full-text, and multi-process needs.

## Advantages

- Simple, reproducible, low cost.
- Clear scaling triggers and a migration path.
- One artifact per environment with config separation.

## Disadvantages

- Single VPS is a single point of failure. Accepted for initial stage; downtime recovery relies on backups and image redeploy.
- Manual operations for deploy (documented procedure; can be scripted later).

## Consequences

- Every stateful component is externalized or on a named volume.
- The private ledger database is handled in the same backup procedure but encrypted separately.

## Security implications

- Only reverse proxy exposed; container isolation; non-root; secrets outside Git; firewall allows only 80/443 and SSH restricted.
- Payment callbacks reach the web container through Caddy with body size limits.

## Performance implications

- Gunicorn worker count tuned by CPU; static served by Caddy/object storage; image variants offloaded to storage.

## Operational implications

- Backup procedure: nightly `pg_dump` (business and private separate, encrypted) and media sync, to offsite storage; retention schedule; restore test monthly (a backup is not reliable until restore is tested).
- Monitoring: uptime check on `/healthz`, alert on `/readyz` failure, worker heartbeat, disk usage, backup success.

## Migration implications

- Moving to stage 2–4 is configuration and DNS/load-balancer work, not application code.

## Conditions that justify revisiting

- Single-VPS downtime becomes unacceptable for the business (uptime requirement stated).
- Traffic or database size exceeds single-VPS capacity.
- A second data-sensitive requirement forces physical separation of the private ledger.
