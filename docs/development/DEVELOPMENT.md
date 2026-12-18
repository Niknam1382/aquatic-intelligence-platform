# Developer Guide — Mission A1 Foundation

This guide covers local development for the Aquatic Intelligence Platform foundation. It does not replace the architecture documents in `docs/architecture/`.

## Prerequisites

| Tool | Version used in A1 | Notes |
| --- | --- | --- |
| Python | 3.14.11 | Pinned in `.python-version` and `pyproject.toml`; installed through `uv` |
| uv | 0.13.17 | Installs the pinned Python and syncs `uv.lock` |
| Node.js / npm | 24.21.0 / 10.9.3 | Builds frontend assets from `package-lock.json` |
| Docker + Compose | Docker 25.0.3, Compose 2.24.6 | Runs PostgreSQL 18.7, Redis 8.2.13, web, worker, scheduler |
| Git | Current | Windows commands here use Git Bash syntax |

No SQLite fallback exists. Tests and development use real PostgreSQL and Redis.

## Initial setup

```bash
uv sync --frozen
npm ci
npm run build
python tools/compile_messages.py
```

Create a local `.env` from `.env.example` and replace every placeholder. Generate secrets with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

`.env` is gitignored. Never commit real credentials.

Minimum local variables:

- `DJANGO_SECRET_KEY` — unique random value (production requires at least 50 characters).
- `DJANGO_ALLOWED_HOSTS` — for example `localhost,127.0.0.1` (explicit hosts; `*` is rejected in production).
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`.
- `REDIS_PASSWORD`, `REDIS_URL`, `CELERY_BROKER_URL`.
- Optional outbox, retention, session, and media settings are listed in `.env.example`. Image decoding uses pinned `pillow==13.0.0` from `pyproject.toml`/`uv.lock`.
- Retention settings: `AIP_OUTBOX_PROCESSED_RETENTION_DAYS` (30), `AIP_OUTBOX_ARCHIVE_BATCH_SIZE` (500), `AIP_OUTBOX_ARCHIVE_INTERVAL_SECONDS` (86400), `AIP_LOGIN_ATTEMPT_RETENTION_SECONDS` (86400), `AIP_LOGIN_ATTEMPT_CLEANUP_BATCH_SIZE` (1000), `AIP_LOGIN_ATTEMPT_CLEANUP_INTERVAL_SECONDS` (3600). Celery Beat schedules both cleanup tasks; see `tests/test_retention.py` and the operations guide.

Do not set `DJANGO_DEBUG=true` in production settings; production settings refuse it. Production settings also fail closed when `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, or `POSTGRES_PASSWORD` is missing or invalid.

## Database migrations

Start PostgreSQL first (see Compose below), then apply migrations from the host:

```bash
set -a; source .env; set +a
.venv/Scripts/python.exe manage.py migrate --settings=config.settings.development
```

Useful commands:

```bash
# Check for model/migration drift
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test

# Inspect migration state
.venv/Scripts/python.exe manage.py showmigrations --settings=config.settings.test
```

The custom user model is created in `identity.0001_initial`. `audit.0002_append_only_trigger` adds the PostgreSQL append-only trigger. Do not edit applied migrations; create a new migration instead.

For a disposable migration test, create a separate database and override `POSTGRES_DB`; never test reverse migrations against a database with data you need.

## Docker Compose development stack

`compose.yaml` defines five services on an internal bridge network:

| Service | Image / build | Host port | Purpose |
| --- | --- | --- | --- |
| `postgres` | `postgres:18.7` | `127.0.0.1:55432` | Primary data store |
| `redis` | `redis:8.2.13-alpine` | `127.0.0.1:56379` | Cache, login-throttle counters, Celery broker |
| `web` | local `Dockerfile` | `127.0.0.1:8000` | Django development server |
| `worker` | local `Dockerfile` | none | Celery worker for `default` and `outbox` queues |
| `scheduler` | local `Dockerfile` | none | Celery Beat scheduler |

Commands:

```bash
docker compose config
docker compose up -d --build
docker compose ps
docker compose logs -f web worker scheduler
docker compose stop
docker compose down
```

Apply migrations inside the web container after first start:

```bash
docker compose exec web python manage.py migrate --settings=config.settings.development
```

The web container runs Django's development server. It is not a production web server. Compose publishes ports on `127.0.0.1` only.

## Owner bootstrap

There is no default owner, username, or password. Run the command once with an explicit email. The password comes from an interactive prompt or from the environment, never from a command-line argument.

Interactive:

```bash
set -a; source .env; set +a
.venv/Scripts/python.exe manage.py bootstrap_owner --email owner@example.com --full-name "Owner"
```

Non-interactive (set the variable only for this single invocation, then unset it):

```bash
AIP_BOOTSTRAP_OWNER_PASSWORD='<strong-password>' .venv/Scripts/python.exe manage.py bootstrap_owner --email owner@example.com
```

The command refuses to run when an active owner already exists and refuses to promote an existing email silently. Passwords must pass Django's validators and be at least 12 characters. Do not put the password in shell history, scripts, documentation, or commits.

## Running tests and quality checks

Run these from the repository root. Do not source `.env` for pytest; test settings provide safe local defaults for port 55432/56379, or set explicit environment variables for another test database.

```bash
.venv/Scripts/python.exe -m pytest -ra
.venv/Scripts/ruff.exe check apps config tests tools/compile_messages.py tools/scan_secrets.py
.venv/Scripts/mypy.exe apps config
.venv/Scripts/lint-imports.exe --no-cache --no-logo
.venv/Scripts/python.exe tools/scan_secrets.py
.venv/Scripts/pip-audit.exe
.venv/Scripts/python.exe manage.py check --settings=config.settings.test
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test
npm run build
npm run validate
npm audit --audit-level=high
```

Browser verification uses the local Edge/Chrome executable through `playwright-core`:

```bash
node tools/browser_check.mjs --base-url http://127.0.0.1:8000
```

To test the server-side English disable path, disable English with `manage.py toggle_language en --disable`, run the browser script with `--english-disabled`, and re-enable English afterwards. Viewport simulation is not physical mobile-device testing.

## Catalog staff and storefront verification (Mission A2)

The catalog lives in `apps/l2/catalog`; media lives in `apps/l0/media`. See [Catalog Foundation Guide](../catalog/CATALOG_FOUNDATION.md) for staff workflows, data model, URLs, multilingual rules, and limitations.

For the real browser staff-to-visitor workflow, use a disposable database such as `aip_e2e` (do not point this script at data you want to keep):

```bash
# create disposable database once (example uses the Compose PostgreSQL container)
docker exec aquatic-intelligence-platform-postgres-1 psql -U aip -d postgres -c "CREATE DATABASE aip_e2e OWNER aip"
POSTGRES_DB=aip_e2e .venv/Scripts/python.exe manage.py migrate --settings=config.settings.development --noinput
POSTGRES_DB=aip_e2e .venv/Scripts/python.exe tools/seed_catalog_e2e.py
POSTGRES_DB=aip_e2e .venv/Scripts/python.exe manage.py runserver 127.0.0.1:8010 --noreload --settings=config.settings.development
# second terminal:
node tools/catalog_browser_check.mjs --base-url http://127.0.0.1:8010
```

Development settings require environment variables from `.env` (`set -a; . ./.env; set +a` in bash) for management commands. For an isolated browser run, the script creates product types, categories, attribute definitions, products, translations, attribute values, and valid PNG media through Django Admin; it checks the upload redirects successfully and that the published product page serves an image that decodes in the browser. It also checks all viewports 320, 360, 375, 390, 430, 768, 1024, 1280, 1440 in Persian RTL and English LTR. Screenshots and JSON results go to `docs/reports/artifacts/a2-browser/`.

Controlled Redis outage check against the real Redis container and a disposable verification server:

```bash
.venv/Scripts/python.exe tools/redis_outage_throttle_check.py http://127.0.0.1:8010
```

The script stops and restarts the Compose `redis` service. Use only in a controlled local environment. Credentials seeded by `tools/seed_catalog_e2e.py` are local test-only accounts (`owner@example.com`, `editor@example.com`, `customer@example.com`); never reuse those passwords elsewhere.

After editing translations, run `.venv/Scripts/python.exe tools/compile_messages.py`. Persian translations for catalog UI strings are stored in `locale/fa/LC_MESSAGES/django.po`; English uses source strings (empty `django.po` catalog).

CI mirrors these checks in `.github/workflows/ci.yml` with PostgreSQL and Redis service containers. Local results do not prove that GitHub Actions ran remotely.

## Inventory verification (Mission A3)

Inventory lives in `apps/l2/inventory`; see [Inventory Foundation Guide](../inventory/INVENTORY_FOUNDATION.md). Tests are `tests/test_inventory_domain.py`, `test_inventory_concurrency.py`, `test_inventory_admin.py`, `test_inventory_queries.py`, and `test_inventory_failure_injection.py`; all use real PostgreSQL.

Real forward/reverse/reapply migration check on a disposable database (requires the Compose PostgreSQL container and `.env`):

```bash
bash tools/inventory_migration_check.sh aip_a3_mig
```

The script drops and recreates only `aip_a3_mig`, confirms `inventory.0001_initial` is unapplied, applies all migrations, verifies tables/triggers/functions/constraints/indexes, seeds pooled and unit stock (including reservation), checks database guards directly (append-only movements, negative buckets, reserved > on_hand, shipping invariant, item immutability, tracking-mode and product triggers), reverses `inventory` while applied, verifies unrelated apps remain, reapplies, checks drift, and drops the disposable database.

Inventory browser workflow (disposable database only; do not point at data you want to keep):

```bash
# create a clean disposable database
docker exec -i aquatic-intelligence-platform-postgres-1 psql -U aip -d postgres -c "DROP DATABASE IF EXISTS aip_e2e;" -c "CREATE DATABASE aip_e2e OWNER aip;"
set -a; . ./.env; set +a
export POSTGRES_DB=aip_e2e REDIS_URL=redis://:aip_dev_redis_password@127.0.0.1:56379/11 CELERY_BROKER_URL=redis://:aip_dev_redis_password@127.0.0.1:56379/11 CACHE_KEY_PREFIX=aip-a3-e2e
.venv/Scripts/python.exe manage.py migrate --noinput --settings=config.settings.development
.venv/Scripts/python.exe tools/seed_inventory_e2e.py a3-e2e-seed.json
.venv/Scripts/python.exe manage.py runserver 127.0.0.1:8011 --noreload --settings=config.settings.development
# second terminal:
node tools/inventory_browser_check.mjs --base-url http://127.0.0.1:8011 --out-dir docs/reports/artifacts/a3-browser --seed-file a3-e2e-seed.json
```

The browser script logs in as an inventory manager, receives grouped and individual stock through admin forms, creates a UUID submission-key reservation, checks idempotent retry and over-reservation conflict, commits, stages committed stock to `ready_for_shipping`, packs, dispatches once, repeats dispatch (duplicate protection), delivers with zero delta, inspects movements, exercises the individual unit lifecycle and competing reservation, verifies content-editor/customer/anonymous/forged-POST denials, and checks Persian RTL and English LTR at 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 pixels. Screenshots and `results-inventory.json` go to `docs/reports/artifacts/a3-browser/`. Viewport simulation is not physical-device testing.

## Common troubleshooting

- **`Required environment variable is missing`** — load `.env` for management commands, or use `--settings=config.settings.test` for test commands.
- **Cannot connect to PostgreSQL/Redis** — check `docker compose ps`; both services must be `healthy`. Host ports are 55432 and 56379; container ports are 5432 and 6379.
- **Port already in use** — check for another process or another Compose project using port 8000, 55432, or 56379. Do not stop unrelated containers.
- **`/readyz` reports `degraded`** — read each check separately. `database=error` is a real outage; `cache=unavailable` means Redis is down; `worker`/`scheduler` `unknown` or `stale` means the corresponding heartbeat is missing. Redis outage must not be reported as a database failure.
- **Worker or scheduler stale** — check `docker compose logs worker scheduler`; confirm Beat is dispatching tasks and the worker consumes `default` and `outbox`.
- **CSP errors in the browser** — do not add `unsafe-inline` or `unsafe-eval`. Keep JavaScript in `static_src/js/main.js`, styles in `static_src/css/input.css`, and disable libraries that inject inline styles.
- **Frontend assets missing or validation fails** — run `npm ci && npm run build`, then verify `static/dist/app.css` and `static/dist/app.js` exist.
- **Translation strings unchanged** — compile `.po` files with `python tools/compile_messages.py` after editing `locale/`.
- **Windows line endings** — Git may report LF/CRLF conversion warnings; this is not a test failure. Do not commit generated caches or `.env`.

## Commerce verification (Mission A4)

Commerce lives in `apps/l3/cart`, `apps/l3/checkout`, `apps/l2/orders`, and `apps/l2/payments`; see [Commerce Foundation Guide](../commerce/COMMERCE_FOUNDATION.md). Tests: `tests/test_commerce_domain.py`, `tests/test_commerce_views.py`, `tests/test_commerce_concurrency.py` (real PostgreSQL).

Commerce flags are forced off in production. Test settings enable `AIP_COMMERCE_CHECKOUT_ENABLED` and `AIP_PAYMENT_TEST_ADAPTER_ENABLED`; for local development set them only for the disposable runserver process.

Migration forward/reverse/reapply check on a disposable database (requires Compose PostgreSQL and `.env`):

```bash
bash tools/commerce_migration_check.sh aip_a4_mig
```

Commerce browser workflow (disposable database only; never point at the main `aip` development database):

```bash
set -a; . ./.env; set +a
export POSTGRES_DB=aip_commerce_e2e AIP_COMMERCE_CHECKOUT_ENABLED=true AIP_PAYMENT_TEST_ADAPTER_ENABLED=true
docker exec aquatic-intelligence-platform-postgres-1 psql -U aip -d postgres -c "DROP DATABASE IF EXISTS aip_commerce_e2e WITH (FORCE);" -c "CREATE DATABASE aip_commerce_e2e OWNER aip;"
.venv/Scripts/python.exe manage.py migrate --noinput --settings=config.settings.development
.venv/Scripts/python.exe tools/seed_commerce_e2e.py a4-e2e-seed.json
.venv/Scripts/python.exe manage.py runserver 127.0.0.1:8012 --noreload --settings=config.settings.development
# second terminal:
node tools/commerce_browser_check.mjs --base-url http://127.0.0.1:8012 --out-dir docs/reports/artifacts/a4-browser --seed-file a4-e2e-seed.json
```

The browser script seeds accounts and products first (`tools/seed_commerce_e2e.py`), logs in as a customer, adds/updates cart lines, confirms no stock is reserved, submits checkout with an idempotency key, verifies duplicate replay and conflicting-key rejection, initiates payment through the test adapter, rejects forged/invalid callbacks, performs server-side verification and capture, commits stock separately, inspects order history/detail snapshots, checks unauthorized access, archived/invalid products, invalid quantities, and the stock-shortfall-after-capture state, then checks Persian RTL and English LTR at 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 pixels. Screenshots and `results-commerce.json` go to `docs/reports/artifacts/a4-browser/`. Viewport simulation is not physical-device testing.

Other checks: `python tools/validate_docs_a4.py`; `ruff check apps config tests tools/compile_messages.py tools/scan_secrets.py tools/seed_inventory_e2e.py tools/inventory_migration_seed.py tools/seed_commerce_e2e.py tools/commerce_migration_seed.py tools/validate_docs_a4.py`.


## A5 Production Hardening and Staging Development

- Production/staging settings: `config/settings/production.py`, `config/settings/staging.py`; both fail closed on missing/invalid secrets, MFA key, DEBUG=true, wildcard hosts or missing CSRF origins.
- Production image: `Dockerfile.production` runs Gunicorn as non-root `appuser`. Local dev Compose remains unchanged and uses `runserver`.
- MFA: local development keeps `AIP_MFA_ENFORCED=False`. To test MFA locally use Django test settings/client or set `AIP_MFA_ENFORCED=True` and a valid Fernet `AIP_MFA_ENCRYPTION_KEY`; never commit generated keys.
- Staging: put required `STAGING_*` variables in a private `.env.staging` (never commit), then run `docker compose -f compose.staging.yaml --env-file .env.staging config`. Follow `docs/operations/STAGING_RUNBOOK.md`.
- Database roles: run `tools/setup_db_roles.sql` as admin using private passwords; runtime uses `POSTGRES_APP_USER`/`POSTGRES_APP_PASSWORD` while migrations use `POSTGRES_USER`/`POSTGRES_PASSWORD`.
- Backup/restore: `python tools/backup_restore.py backup ...` and `restore ...`; set `AIP_BACKUP_ENCRYPTION_KEY` from an independent secret source. Repeatable verification: `python tools/backup_restore_check.py`.
- Load procedure: start a disposable local server, then `python tools/load_test.py --base-url http://127.0.0.1:8019 --levels 1,4,8 --requests 30`. It is GET-only and non-destructive.
- New checks: `tests/test_mfa.py`, `tests/test_mfa_boundary.py`, `tests/test_a5_hardening.py`; CI includes MFA migration reverse/reapply and production settings check.


## Browser automation setup (A5 acceptance)

- Automation package: `playwright-core` 1.66.0, pinned in `package.json` and `package-lock.json`. Do not add a second Playwright package.
- Install the matching browser once:

```bash
npm ci
npx playwright-core install chromium
```

- Browser scripts resolve the executable in this order: `BROWSER_EXECUTABLE`, the Chromium installed by `playwright-core`, then documented system fallbacks (Microsoft Edge / Google Chrome). On the Windows acceptance host the `playwright-core` download did not complete, so Chrome 159.0.8154.59 was used through `BROWSER_EXECUTABLE`; automation was `playwright-core` 1.66.0. CI installs the pinned Chromium with `npx playwright-core install --with-deps chromium`.
- Viewport simulation is not physical mobile-device testing.

### MFA and operations dashboard browser workflow

Use a dedicated disposable database and run the server with MFA enforced:

```bash
set -a; . ./.env; set +a
export POSTGRES_DB=aip_accept_mfa REDIS_URL=redis://:aip_dev_redis_password@127.0.0.1:56379/12 CELERY_BROKER_URL=redis://:aip_dev_redis_password@127.0.0.1:56379/11 CACHE_KEY_PREFIX=aip-accept-mfa
.venv/Scripts/python.exe manage.py migrate --noinput --settings=config.settings.development
.venv/Scripts/python.exe tools/seed_catalog_e2e.py
# generate a local-only valid Fernet key for AIP_MFA_ENCRYPTION_KEY, then:
AIP_MFA_ENFORCED=true AIP_MFA_ENCRYPTION_KEY=<test-key> .venv/Scripts/python.exe manage.py runserver 127.0.0.1:8023 --noreload --settings=config.settings.development
# second terminal:
BROWSER_EXECUTABLE="C:/Program Files/Google/Chrome/Application/chrome.exe" node tools/mfa_browser_check.mjs --base-url http://127.0.0.1:8023 --out-dir docs/reports/artifacts/a5-acceptance/mfa-browser
```

The script covers enrollment, invalid code, valid TOTP, recovery codes, session verification, blocked direct admin URL, expired/replayed TOTP, recovery code use and duplicate rejection, regeneration, unenrolled staff block, customer routes, dashboard authorization, logout, and admin viewports 320/390/768/1440. Secrets and recovery codes stay in memory; they are not written to artifacts. Results go to `results-mfa.json`.

### Isolated staging acceptance and load test

Use `compose.staging.yaml` plus the loopback-only override `compose.staging.local.yaml` with a separate env file. See `docs/operations/STAGING_RUNBOOK.md`. For staging load measurement through the TLS proxy boundary:

```bash
.venv/Scripts/python.exe tools/load_test.py --base-url http://127.0.0.1:8090 --forwarded-proto https \
  --paths "/fa/,/en/,/fa/catalog/,/fa/catalog/?q=shrimp,/static/dist/app.css,/healthz,/readyz" \
  --levels 1,4,8 --requests 60 --output docs/reports/artifacts/a5-acceptance/load-staging.json
```

### Database role verification

```bash
set -a; . ./.env; set +a
.venv/Scripts/python.exe tools/db_roles_check.py --output docs/reports/artifacts/a5-acceptance/db-roles-check.json
```

Creates a disposable database and four roles through `tools/setup_db_roles.sql`, applies migrations with the migration role, tests positive/negative SQL privileges, and drops the database and roles.
