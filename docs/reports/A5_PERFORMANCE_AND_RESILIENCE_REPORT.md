# A5 Performance and Resilience Report

**Date:** 2026-12-18 / 2026-12-19 (UTC + local)  
**Branch:** `phase/a5-final-closure-2026-12-19` (baseline `39151ff`)  
**Environment:** isolated staging Compose project `aip_a5_staging`, web on `127.0.0.1:8090` with `X-Forwarded-Proto: https`, PostgreSQL `aip_a5_staging-postgres-1`, Redis `aip_a5_staging-redis-1`, Worker `aip_a5_staging-worker-1`, Scheduler `aip_a5_staging-scheduler-1`. The development stack was not stopped or modified.

## 1. Live PostgreSQL outage and recovery

Tool: `tools/pg_outage_check.py` (stops only the isolated staging PostgreSQL container).  
Evidence: `docs/reports/artifacts/a5-closure/pg-outage-recovery.json` (`passed: true`, all 8 checks true).

| Check | Observed |
|---|---|
| Baseline `/readyz` | 200, status `ok` |
| PostgreSQL stopped | container `aip_a5_staging-postgres-1` stopped |
| `/healthz` during outage | 200 (liveness stays up) |
| `/readyz` during outage | **503**, `status: unavailable`, `database: error`, `cache: unavailable`, `worker: unknown`, `scheduler: unknown`, `capabilities.web: unavailable`, `capabilities.asynchronous: degraded` |
| Home `/fa/` during outage | request timed out (~15 s, status 0) — expected fail-closed, no stale data |
| Catalog during outage | request timed out (~15 s, status 0) |
| Worker during outage | process stayed running (survived DB outage) |
| PostgreSQL restart | healthy after restart |
| `/readyz` after recovery | **200**, `status: ok`, `database/cache/worker/scheduler: ok` |
| Home after recovery | 200 |
| Durable outbox roundtrip | Event `catalog.product.updated` created `pending` in web container, processed by worker after recovery: status `processed`, `attempts: 1`, `processed_markers: 1` |

Note: during the outage the readiness endpoint took ~7.8 s to return 503 and page requests waited until the client timeout because database connection attempts block without a short timeout; this is recorded as an observed limitation of the current runtime configuration, not a hidden issue.

## 2. Representative seeded load

Tool: `tools/staging_load_check.py` (GET-only), 80 requests per level, concurrency 1/4/8/16. Seeded data: 12 published bilingual products with ready-for-sale stock created inside the isolated staging database (via isolated web container; no primary DB used). Paths: `/fa/`, `/en/`, `/fa/catalog/`, `/fa/catalog/?q=shrimp`, `/fa/catalog/category/shrimp-category/`, `/fa/catalog/product/shrimp-neocaridina-1/`, `/fa/cart/`, `/static/dist/app.css`, `/healthz`, `/readyz`.  
Evidence: `docs/reports/artifacts/a5-closure/load-staging.json`.

| Concurrency | Requests | RPS | Mean ms | p50 ms | p95 ms | p99 ms | Errors | Statuses |
|---|---|---|---|---|---|---|---|---|
| 1 | 80 | 39.17 | 25.50 | 22.78 | 47.11 | 52.22 | 0 | 200 |
| 4 | 80 | 125.99 | 31.25 | 28.57 | 57.05 | 67.15 | 0 | 200 |
| 8 | 80 | 97.02 | 78.86 | 77.91 | 151.22 | 184.40 | 0 | 200 |
| 16 | 80 | 119.54 | 122.62 | 113.00 | 215.13 | 258.82 | 0 | 200 |

Server-side snapshots (instantaneous samples around each level, not peak):

- PostgreSQL connections: 3 before (1 active, 2 idle) → 5 after (1 active, 4 idle); `max_connections` 100; ungranted lock waits 0; longest transaction ~0 s.
- Container stats sample (first level): web 0.03% CPU / 159.8 MiB; worker 0.81% / 120.9 MiB; postgres 0.59% / 42.4 MiB; redis 0.44% / 6.34 MiB (host limit 7.622 GiB). Worker sample reached 24.12% CPU / 170.5 MiB during a later level.
- Outbox counters during load: `processed: 14`, `dead_letter: 12`, unchanged before/after (read-only load created no new events). The 12 dead-letter rows are the seeded `inventory.movement_posted` events: no production consumer handler is registered for inventory events on A5 (documented in A3), and the outbox policy (tested by `test_missing_handler_dead_letters_event`) records unhandled event types as permanent dead-letter for operator visibility/replay. No events were suppressed or deleted.
- `/readyz` after load: 200, status `ok`; operations exposed `outbox_dead_letter: 12`, other counters 0.

## 3. Limitations

- Load profile is GET-only against public shell/catalog/search/cart/static/health/ready endpoints. Staging policy intentionally keeps `AIP_COMMERCE_CHECKOUT_ENABLED=false` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED=false`, so cart writes, checkout preparation, reservations and order views were not load-tested in the production-style runtime; those flows were verified functionally in the isolated E2E browser profile (`A5` browser evidence).
- Measurements are single-host loopback samples on one host; no approved SLO exists and no capacity guarantee is claimed.
- Instantaneous `docker stats` samples are not peak CPU/memory measurements.
