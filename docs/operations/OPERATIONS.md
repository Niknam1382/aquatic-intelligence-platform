# Operations Guide — Mission A1 Foundation

This guide covers the A1 development stack and its operational behavior. Production deployment, backups, TLS termination, and monitoring infrastructure are outside Mission A1.

## Health and readiness endpoints

| Endpoint | Purpose | Behavior |
| --- | --- | --- |
| `GET /healthz` | Liveness | Returns HTTP 200 `{"status": "ok"}` with no dependency calls. |
| `GET /readyz` | Readiness | Checks PostgreSQL, Redis cache, worker heartbeat, and scheduler heartbeat separately. |

`/readyz` responses:

- **`ok` (HTTP 200)** — database, cache, worker, and scheduler are all healthy.
- **`degraded` (HTTP 200)** — database is healthy, but Redis or asynchronous capability is unavailable/stale. Web requests still work.
- **`unavailable` (HTTP 503)** — database check failed. Web capability is reported unavailable.

Readiness never includes secrets, credentials, or tracebacks. HTTP 200 with `degraded` is intentional: Redis is an accelerator, not a source of truth. Sessions and permissions live in PostgreSQL.

Worker and scheduler liveness use `jobs_worker_heartbeat` (owned by `jobs`):

- Celery worker connects on startup through `worker_ready` and writes a heartbeat.
- Celery Beat dispatches `jobs.tasks.scheduler_heartbeat` every 15 seconds by default.
- Celery Beat also dispatches `jobs.tasks.worker_heartbeat` every 30 seconds by default; the worker writes that heartbeat.
- A heartbeat older than `AIP_WORKER_HEARTBEAT_MAX_AGE_SECONDS` (default 120 seconds) is reported as `stale`.

## Compose services

| Service | Health check | Notes |
| --- | --- | --- |
| `postgres` | `pg_isready` | Volume `postgres_data`; only `127.0.0.1:55432` is published. |
| `redis` | authenticated `redis-cli ping` | Volume `redis_data`; only `127.0.0.1:56379` is published. |
| `web` | HTTP `GET /healthz` | Development server; not a production web server. |
| `worker` | `celery -A config inspect ping` | Consumes `default` and `outbox` queues, concurrency 1. |
| `scheduler` | Process check for `celery beat` | Runs Celery Beat with schedule `/tmp/celerybeat-schedule`. |

All services use `restart: unless-stopped`. Inspect state and logs:

```bash
docker compose ps
docker compose logs --tail=100 web worker scheduler postgres redis
```

## Outbox operations

The transactional outbox lives in PostgreSQL (`jobs_outbox_event`, `jobs_processed_event`). Producers must call `jobs.outbox.publish(...)` inside the same `transaction.atomic()` block as the business change. Do not publish from outside a transaction.

Worker processing:

- Celery Beat queues `jobs.tasks.process_outbox` every `AIP_OUTBOX_POLL_INTERVAL_SECONDS` (default 2 seconds).
- Workers claim due rows with `SELECT ... FOR UPDATE SKIP LOCKED` and a lease (`AIP_OUTBOX_LEASE_SECONDS`, default 60).
- Handlers are idempotent; `ProcessedEvent` rows deduplicate handler execution.
- Transient failures retry with exponential backoff plus jitter (`AIP_OUTBOX_BACKOFF_BASE_SECONDS`, `AIP_OUTBOX_BACKOFF_MAX_SECONDS`) until `AIP_OUTBOX_MAX_ATTEMPTS`.
- Permanent errors and exhausted retries move to `dead_letter`.
- Handlers must not perform external network calls inside handler transactions. Create a separate Celery task for external side effects.
- Celery Beat queues `jobs.tasks.archive_outbox` every `AIP_OUTBOX_ARCHIVE_INTERVAL_SECONDS` (default 86400 seconds). It archives one bounded batch (`AIP_OUTBOX_ARCHIVE_BATCH_SIZE`, default 500) of `processed` rows older than `AIP_OUTBOX_PROCESSED_RETENTION_DAYS` (default 30) into `jobs_outbox_archive` in the same transaction, then deletes only the live copy. Pending, processing, and dead-letter rows are never archived or deleted by this task. `ProcessedEvent` deduplication rows are never deleted by this task, including financial/stock handler markers; archive rows are durable and not auto-purged.

Operational commands:

```bash
docker compose exec web python manage.py outbox_status --settings=config.settings.development
docker compose exec web python manage.py outbox_status --json --settings=config.settings.development
docker compose exec web python manage.py process_outbox --settings=config.settings.development
docker compose exec web python manage.py replay_outbox <event-uuid> --actor <operator-public-uuid> --reason "operator reason" --settings=config.settings.development
```

Replay requires a dead-letter event, a non-empty reason, and an actor UUID. It resets the event to `pending` with the same `event_id`, so existing `ProcessedEvent` markers remain effective. `--requeue-handler <handler-name>` deliberately deletes one handler marker and is audited separately; use it only after a fix.

Catalog publishes `catalog.product.published`, `catalog.product.unpublished`, and `catalog.product.updated` into the outbox. A catalog-owned temporary consumer validates the payload and writes an audited `catalog.event.delivered` receipt until the future `seo`, `assistant`, `media`, and reporting consumers exist. Unregistered event types still dead-letter with `No handler is registered for event type ...`. Handler success, retry, dead-letter, replay, expired-lease recovery, and idempotent duplicate delivery are verified by the real-worker test `tests/test_worker_integration.py` (isolated test-only handler in `tests/support/outbox_worker_app.py`; never registered in production runtime).

## Redis degradation

Redis is not a source of truth. If Redis is unavailable:

- `/healthz` stays HTTP 200 `ok`.
- `/readyz` returns HTTP 200 with `status=degraded`, `checks.database=ok`, `checks.cache=unavailable`, `capabilities.web=ok`, `capabilities.asynchronous=degraded`.
- Ordinary pages such as `/fa/` continue to render from PostgreSQL.
- Login throttling stays protective. Redis is the primary counter store; when Redis fails, the application falls back to bounded, hashed `identity_login_attempt` rows in PostgreSQL using atomic upsert (`5` failures per `15`-minute window, `15`-minute bounded lockout, `24`-hour retention cleanup). A successful login or a Redis-recovered failure clears stale fallback rows. If both Redis and PostgreSQL throttle checks fail, login returns HTTP 503 (fail closed). Raw usernames, IPs, passwords, and tokens are never stored. The login form is not left unprotected. Celery Beat queues `identity.tasks.cleanup_login_attempts` every `AIP_LOGIN_ATTEMPT_CLEANUP_INTERVAL_SECONDS` (default 3600 seconds) to delete one bounded batch (`AIP_LOGIN_ATTEMPT_CLEANUP_BATCH_SIZE`, default 1000) of fallback rows older than `AIP_LOGIN_ATTEMPT_RETENTION_SECONDS` (default 86400 seconds). Cleanup never deletes a row whose failure window or lockout is still open, even if its update timestamp is old or retention is set too short.

After Redis starts again and becomes healthy, `/readyz` returns to `ok` with `cache=ok` and `asynchronous=ok` without restarting the web service.

## Security operations

- Secrets come from environment variables; `.env` is gitignored and never baked into images.
- Run `python tools/scan_secrets.py` before sharing changes.
- Production settings fail closed when required secrets or explicit hosts are missing. Do not run `config.settings.development` in production.
- Django admin is restricted by model permissions; use `bootstrap_owner` once for the first owner, then assign roles through the identity role service or admin.
- Audit rows are append-only in application code and protected by a PostgreSQL trigger against `UPDATE` and `DELETE`.
- Do not add `unsafe-inline` or `unsafe-eval` to the Content Security Policy. Browser checks fail on console CSP violations.

## A1.1/A2 updates

- `WorkerHeartbeat` is owned by the `jobs` module (`jobs_worker_heartbeat`, model `apps.l0.jobs.models.WorkerHeartbeat`). `observability` reads worker/scheduler health through the shared `core.hooks` health provider and does not import `jobs` directly. Migration `jobs.0002_workerheartbeat` copies existing heartbeat rows forward; `observability.0002_delete_workerheartbeat` removes the old table. Reverse and forward migration preserve data.
- Catalog media is stored locally under `AIP_MEDIA_ROOT` through the storage abstraction. Public delivery at `/media/assets/<uuid>/` requires a ready asset attached to a published active product in a publicly visible category with a Persian translation. Uploads are decoded with pinned Pillow `13.0.0` and re-encoded from decoded pixels with metadata and trailing payloads removed. Dimensions, pixel count (12M limit), animation frames/pixels, format (PNG/JPEG/GIF/WebP), and decoding integrity are validated. SVG, markup, executables, malformed/truncated files, trailing payloads, decompression bombs, and oversized files are rejected.
- English can be disabled at platform level; stored English translations and media alt text are preserved. Browser script `tools/catalog_browser_check.mjs` exercises staff and visitor catalog flows at viewports 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 in Persian RTL and English LTR.

## Known boundaries

- MFA (ADR-007) is not implemented; `identity.services.require_mfa` returns `False`. Outside development/testing, `ProductionAdminMfaGateMiddleware` returns HTTP 403 for every `/admin*` route while `AIP_MFA_ENFORCED=False`, and Django system check `observability.E003` blocks a production check/deployment until approved MFA exists. Do not expose Django Admin publicly.
- Outbox processed-row archive retention is implemented (`jobs.tasks.archive_outbox`, archive table `jobs_outbox_archive`). Archive rows are durable and never auto-deleted; archive retention/deletion policy for the history table remains open under ODD-29 (ODD-11 is accounting retention). Deduplication markers (`jobs_processed_event`) are never deleted by retention.
- Catalog, the A3 inventory foundation, and the A4 test-commerce foundation are implemented; production checkout/payments stay disabled. Pricing (ODD-01/04/17/26), refunds/DOA (ODD-03), shipping (ODD-02), accounting, livestock, species profiles, breeding, compatibility, full SEO automation, and AI features are not implemented. Live Zarinpal/BalePay adapters are not implemented or claimed.
- GitHub Actions CI is configured (including catalog, inventory, and commerce browser jobs, migration reverse/reapply, docs validation, and quality gates) but was not executed remotely; local equivalents were run. Remote CI results must be verified separately.

## Inventory operations (Mission A3)

- Inventory is owned by `apps/l2/inventory`. Staff use Django Admin with capability checks; all stock changes go through inventory services and write movement, audit, and outbox records in one transaction. Admin model tables are read-only; receive, adjust, reclassify, and reservation actions use explicit custom POST forms. There is no public stock-quantity UI and no fake cart, checkout, payment, or shipping UI.
- Only `ready_for_sale` pool stock and `available` individual units can be reserved. Pool `available = on_hand - reserved - committed` only for `ready_for_sale`; `ready_for_shipping` is never saleable and always has `reserved = 0` and `committed = on_hand`. Physical stock stays present through commitment and packing. Dispatch decreases `on_hand` and `committed` once. Delivery has zero stock delta.
- Reservations use PostgreSQL row locks in deterministic order (inventory item ID, then pool/unit ID) and a per-submission advisory lock. `submission_key` is unique; an identical retry returns the original group and a different request with the same key is rejected. Pool allocation without an explicit pool ID uses ascending pool ID (ADR-010 §6). Individual stock requires an explicit `unit_id`.
- Automatic reservation expiry is approved by ADR-010 §7 and assumption A-03: default TTL 1200 seconds, grace 1800 seconds, maximum hold 3600 seconds, all configurable through `AIP_INVENTORY_RESERVATION_TTL_SECONDS`, `AIP_INVENTORY_RESERVATION_GRACE_SECONDS`, and `AIP_INVENTORY_RESERVATION_MAX_HOLD_SECONDS`. Celery Beat queues `inventory.tasks.expire_reservations` every `AIP_INVENTORY_EXPIRY_INTERVAL_SECONDS` (default 60 seconds, batch `AIP_INVENTORY_EXPIRY_BATCH_SIZE` default 100). The task uses `FOR UPDATE SKIP LOCKED`, expires due active groups atomically, skips active local payment holds, and never expires a captured-awaiting-commit group. `protect_reservation` and `mark_captured` are the payment-module contract; inventory never reads payment rows or Redis locks.
- `returned` unit physical presence is open (ODD-30). Customer-return transitions to `returned` are rejected; queries report returned units separately and exclude them from `physical`. Loss of reserved, committed, or packed stock is rejected pending the future orchestrator (ODD-31); `record_shortfall` records evidence only and does not touch orders or payments. Automatic individual-unit selection is not implemented (ODD-32).
- Outbox archive history-table retention is ODD-29, separate from accounting retention ODD-11. Deduplication markers and financial/stock idempotency keys are preserved. No archive deletion duration is invented.
- Production `/admin/` remains blocked by the MFA boundary; inventory admin is for development/authorized local verification only until approved MFA exists.

## Commerce operations (Mission A4)

- Configuration: `AIP_COMMERCE_CHECKOUT_ENABLED` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED`. Both default to `false`; `config/settings/production.py` forces both to `False`. Test settings enable both. Development `.env` may enable them only for explicit local verification. The deterministic `TestGateway` (`code='test'`) is registered only when `AIP_PAYMENT_TEST_ADAPTER_ENABLED=true` AND (`TESTING` or `DEBUG`); it is never available in production and moves no money. `zarinpal` raises `UnavailableError` pending ODD-28/ODD-15; BalePay remains pending ODD-18.
- Customer routes: `/fa|en/account/login/`, `/fa|en/account/logout/`, `/fa|en/cart/`, `/fa|en/checkout/`, `/fa|en/orders/`, `/fa|en/orders/<uuid>/`, `/fa|en/orders/<uuid>/pay/`, `/fa|en/orders/<uuid>/pay/callback/`, `/fa|en/orders/<uuid>/cancel/`. An authenticated account is required; guest carts are not implemented.
- Orders are immutable commercial snapshots. Admin orders and payment records are read-only; only explicit capability-checked POST actions exist: server-side payment verification, reconciliation resolution with reason and evidence, settlement recording, and provider enable/disable. No admin edit can mark an order paid.
- Payment attempt ownership: only `payments.services.initiate` creates/claims a `PaymentAttempt`. Unresolved attempts (`initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`) block new attempts; duplicate initiation with the same request key returns the same attempt. Timeout/ambiguous responses become `unknown`, never failed.
- Callback handling is a verification trigger only. `Status=OK` query parameters never capture payment. Verification checks authority, amount, currency, and intent/attempt mapping; mismatches open reconciliation issues and block retries.
- Capture (step 3a) marks inventory `captured_awaiting_commit`, marks the order financially paid at `captured` amount, writes immutable attempt/intent capture evidence, and emits `payment.captured` and `order.paid`. Stock commitment (step 3b) is a separate transaction (`payments.services.fulfil_captured`). If commitment fails, the order stays paid, the capture fact remains, an `InventoryShortfall` and high-priority `stock_shortfall_after_capture` reconciliation issue are recorded, `order.needs_stock_resolution` is emitted, and order `stock_status` becomes `needs_stock_resolution`. No fake refund or automatic reversal occurs.
- Settlement facts are owned by `payments` (`payments_paymentsettlement`, unique provider/reference, append-only, `settlement.recorded` outbox). Capture is not revenue; no accounting journals exist in A4.
- Operational checks: `bash tools/commerce_migration_check.sh aip_a4_mig` (disposable PostgreSQL only), `docs/reports/artifacts/a4-browser/results-commerce.json` for the latest local browser evidence, and `python tools/validate_docs_a4.py`.
- Rollback/incident notes: do not delete payment attempts, captures, settlements, order lines, or status history (database triggers reject destructive changes). Resolve `amount_mismatch` or shortfall issues through documented reconciliation services with evidence; `resolved_refunded` is unavailable. Paid orders cannot be cancelled through customer cancellation; policy is open under ODD-03.
- Production remains blocked by open decisions ODD-02 (shipping), ODD-03 (refunds/DOA), ODD-04 (tax), ODD-17/26 (currency), ODD-18 (BalePay), ODD-28 (Zarinpal), and the MFA boundary.

## A6 intelligence layer operations

- Celery Beat schedules added in `config/settings/base.py` (queue `default`): `assistant-rag-reconcile` (daily), `assistant-rag-orphans` (hourly), `assistant-purge-conversations` (daily), `assistant-provider-health` (5 min), `seo-rebuild-audit` (daily), `seo-sync-gsc` (daily). Intervals can be overridden with the `AIP_AI_*_INTERVAL_SECONDS` and `AIP_SEO_*_INTERVAL_SECONDS` env vars.
- RAG indexing is driven by outbox handlers (`assistant.handlers.register`): `knowledge.article.published/unpublished`, `species.profile.published/unpublished`, and catalog product events. Re-index reconciliation and orphan sweep tasks guarantee de-indexing of unpublished content.
- Feature gates stay closed by default: `AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED=false`, `AIP_KNOWLEDGE_SCIENTIFIC_REVIEW_ENABLED=false`, `AIP_AI_FAKE_ADAPTER_ENABLED=false`, `AIP_GSC_ADAPTER=unavailable`, `AIP_AI_ALLOWED_HOSTS` empty. `AIP_AI_RETENTION_DAYS` is unset until ODD-10 is resolved, so the purge task skips.
- Provider/GSC secrets are encrypted with `AIP_AI_ENCRYPTION_KEY` (falls back to `AIP_MFA_ENCRYPTION_KEY`). Rotating the key requires re-entering provider API keys and GSC tokens through the management pages.
- Management pages (staff capability required): `/fa/manage/species/`, `/fa/manage/knowledge/`, `/fa/manage/compatibility/`, `/fa/manage/ai/`, `/fa/growth/`.
- PostgreSQL migrations add append-only triggers on `knowledge_articlerevision` and `compatibility_evaluation`, plus GIN full-text indexes on `knowledge_articletranslation.search_text` and `assistant_knowledgechunk.search_text`.
