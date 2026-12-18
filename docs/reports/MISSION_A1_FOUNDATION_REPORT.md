# Mission A1 — Foundation Report

**Status:** locally implemented and verified; awaiting independent review and approval.  
**Date:** 2026-12-17  
**Scope:** engineering foundation only. No business modules were implemented. No commit, push, deployment, reset, clean, branch switch, or unrelated project change was performed.

## 1. Repository baseline

| Item | Value |
| --- | --- |
| Repository | `D:/GitHub Desktop/aquatic-intelligence-platform` |
| Branch | `main` |
| HEAD | `9f685435b9915d6788eb852b43fe45023f438ab1` |
| Remote | `origin` (GitHub) |
| Baseline state | `README.md` modified by A1; all A1 code untracked; prior A0/A0.1/A0.2/A0.4/A0.5 architecture, product, report, and validator files preserved |

Baseline commands executed before editing:

```text
git rev-parse --abbrev-ref HEAD   -> main
git rev-parse HEAD                -> 9f685435b9915d6788eb852b43fe45023f438ab1
git status --porcelain            -> M README.md plus untracked A1 work and preserved A0 files
```

## 2. Final Git status

No commit, push, deployment, reset, clean, or branch switch occurred. `.env` exists locally, contains local secrets, and is ignored by `.gitignore` (`git check-ignore -v .env` returned `.gitignore:7:.env`).

Final working tree has **186 entries** in `git status --porcelain -uall`:

- **1 modified tracked file:** `README.md`.
- **142 new A1 files** (source, config, templates, assets, tests, tools, docs, browser artifacts, and this report).
- **43 pre-existing untracked A0 files** preserved unchanged: `docs/architecture/**`, `docs/product/**`, `docs/reports/MISSION_A0*`, and `tools/validate_docs_a0*.py`.

A1 verification did not modify existing A0 architecture documents. The only tracked diff is `README.md`.

## 3. Files created and modified

### Modified

- `README.md` — status, implemented stack table, A1 stage, project status, and links to developer, operations, and A1 report documents. Existing architecture history was preserved.

### Created — A1 source, configuration, tooling, docs, and artifacts (141 files listed below, plus this report = 142 new A1 files)

```text
.dockerignore
.env.example
.github/workflows/ci.yml
.gitignore
.python-version
Dockerfile
compose.yaml
manage.py
package.json
package-lock.json
pyproject.toml
uv.lock

apps/__init__.py
apps/l0/__init__.py
apps/l0/core/__init__.py
apps/l0/core/admin.py
apps/l0/core/apps.py
apps/l0/core/context_processors.py
apps/l0/core/correlation.py
apps/l0/core/env.py
apps/l0/core/errors.py
apps/l0/core/flags.py
apps/l0/core/hooks.py
apps/l0/core/i18n.py
apps/l0/core/migrations/0001_initial.py
apps/l0/core/migrations/__init__.py
apps/l0/core/models.py
apps/l0/core/redaction.py
apps/l0/core/services.py
apps/l0/core/views.py

apps/l0/audit/__init__.py
apps/l0/audit/admin.py
apps/l0/audit/apps.py
apps/l0/audit/migrations/0001_initial.py
apps/l0/audit/migrations/0002_append_only_trigger.py
apps/l0/audit/migrations/__init__.py
apps/l0/audit/models.py
apps/l0/audit/services.py

apps/l0/jobs/__init__.py
apps/l0/jobs/admin.py
apps/l0/jobs/apps.py
apps/l0/jobs/errors.py
apps/l0/jobs/management/__init__.py
apps/l0/jobs/management/commands/__init__.py
apps/l0/jobs/management/commands/outbox_status.py
apps/l0/jobs/management/commands/process_outbox.py
apps/l0/jobs/management/commands/replay_outbox.py
apps/l0/jobs/migrations/0001_initial.py
apps/l0/jobs/migrations/__init__.py
apps/l0/jobs/models.py
apps/l0/jobs/outbox.py
apps/l0/jobs/registry.py
apps/l0/jobs/tasks.py

apps/l0/observability/__init__.py
apps/l0/observability/admin.py
apps/l0/observability/apps.py
apps/l0/observability/celery_signals.py
apps/l0/observability/checks.py
apps/l0/observability/logging.py
apps/l0/observability/middleware.py
apps/l0/observability/migrations/0001_initial.py
apps/l0/observability/migrations/__init__.py
apps/l0/observability/models.py
apps/l0/observability/services.py
apps/l0/observability/tasks.py
apps/l0/observability/urls.py
apps/l0/observability/views.py

apps/l1/__init__.py
apps/l1/identity/__init__.py
apps/l1/identity/admin.py
apps/l1/identity/apps.py
apps/l1/identity/capabilities.py
apps/l1/identity/forms.py
apps/l1/identity/management/__init__.py
apps/l1/identity/management/commands/__init__.py
apps/l1/identity/management/commands/bootstrap_owner.py
apps/l1/identity/management/commands/toggle_language.py
apps/l1/identity/middleware.py
apps/l1/identity/migrations/0001_initial.py
apps/l1/identity/migrations/__init__.py
apps/l1/identity/models.py
apps/l1/identity/queries.py
apps/l1/identity/roles.py
apps/l1/identity/services.py
apps/l1/identity/throttle.py

config/__init__.py
config/asgi.py
config/celery.py
config/settings/__init__.py
config/settings/base.py
config/settings/development.py
config/settings/production.py
config/settings/test.py
config/shell.py
config/urls.py
config/wsgi.py

templates/404.html
templates/base.html
templates/partials/footer.html
templates/partials/header.html
templates/partials/status_panel.html
templates/shell/home.html
templates/shell/language_unavailable.html
static_src/css/input.css
static_src/js/main.js
static/favicon.svg
static/dist/app.css
static/dist/app.js
locale/en/LC_MESSAGES/django.po
locale/en/LC_MESSAGES/django.mo
locale/fa/LC_MESSAGES/django.po
locale/fa/LC_MESSAGES/django.mo

tests/__init__.py
tests/conftest.py
tests/test_audit.py
tests/test_core.py
tests/test_frontend.py
tests/test_identity.py
tests/test_import_rules.py
tests/test_infra.py
tests/test_outbox.py

tools/browser_check.mjs
tools/compile_messages.py
tools/scan_secrets.py
tools/validate_frontend.mjs

docs/development/DEVELOPMENT.md
docs/operations/OPERATIONS.md
docs/reports/artifacts/a1-browser/results.json
docs/reports/artifacts/a1-browser/results-english-disabled.json
docs/reports/artifacts/a1-browser/fa-320.png
docs/reports/artifacts/a1-browser/fa-390.png
docs/reports/artifacts/a1-browser/fa-768.png
docs/reports/artifacts/a1-browser/fa-1440.png
docs/reports/artifacts/a1-browser/en-320.png
docs/reports/artifacts/a1-browser/en-390.png
docs/reports/artifacts/a1-browser/en-768.png
docs/reports/artifacts/a1-browser/en-1440.png
docs/reports/artifacts/a1-browser/english-disabled-320.png
docs/reports/artifacts/a1-browser/english-disabled-390.png
docs/reports/artifacts/a1-browser/english-disabled-768.png
docs/reports/artifacts/a1-browser/english-disabled-1440.png
docs/reports/MISSION_A1_FOUNDATION_REPORT.md
```

## 4. Dependencies and lock files

Environment actually used:

```text
Python 3.14.11
uv 0.13.17
Node.js v24.21.0
npm 10.9.3
Docker version 25.0.3, build 4debf41
Docker Compose version v2.24.6-desktop.1
PostgreSQL 18.7 (Compose service postgres)
Redis 8.2.13-alpine (Compose service redis)
Django 6.1.4
Celery 5.7.0
redis-py 8.2.1
psycopg 3.3.10
```

Declared and locked frontend tools: HTMX 2.0.11, `@alpinejs/csp` 3.17.6, Tailwind CSS 4.3.5, `@tailwindcss/cli` 4.3.5, esbuild 0.28.2, `playwright-core` 1.66.0.

Lock-file status:

- `pyproject.toml` pins Python `==3.14.11` and runtime/dev dependencies; `uv.lock` exists (136,684 bytes). `uv` reported `0.13.17`.
- `package.json` pins dev dependencies; `package-lock.json` exists (51,691 bytes). `npm ci` completed with exit 0 and `found 0 vulnerabilities`.

## 5. Migration results

Migrations were verified on a disposable PostgreSQL database `aip_migration_check` owned by `aip`. The main development database was not used for reverse migration.

Commands and results:

```text
docker compose exec -T postgres psql -U aip -d postgres -q -c "CREATE DATABASE aip_migration_check OWNER aip;"   -> exit 0
POSTGRES_DB=aip_migration_check .venv/Scripts/python.exe manage.py migrate --settings=config.settings.test --noinput
  -> exit 0
  Applied contenttypes, auth, identity.0001_initial, admin, audit.0001_initial,
  audit.0002_append_only_trigger, core, jobs, observability, sessions.
```

Reverse migration was run in dependency order:

```text
for app in sessions observability jobs core audit admin identity auth contenttypes:
    .venv/Scripts/python.exe manage.py migrate $app zero --settings=config.settings.test --noinput
  -> sessions EXIT=0
  -> observability EXIT=0
  -> jobs EXIT=0
  -> core EXIT=0
  -> audit EXIT=0 (unapplied audit.0002_append_only_trigger and audit.0001_initial)
  -> admin EXIT=0
  -> identity EXIT=0
  -> auth EXIT=0
  -> contenttypes EXIT=0
```

After reversal, `showmigrations` applied count was `0`. Reapplication:

```text
POSTGRES_DB=aip_migration_check .venv/Scripts/python.exe manage.py migrate --settings=config.settings.test --noinput
  -> MIGRATE_REAPPLY_EXIT=0
  -> Reapplied all migrations, including audit.0002_append_only_trigger.
```

Consistency and trigger checks:

```text
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test
  -> No changes detected (DRIFT_EXIT=0)
docker compose exec -T postgres psql -U aip -d aip_migration_check -tAc \
  "SELECT tgname FROM pg_trigger WHERE tgrelid='audit_auditevent'::regclass AND NOT tgisinternal;"
  -> audit_auditevent_append_only_trigger
DROP DATABASE aip_migration_check -> exit 0
```

A defect was found and fixed during reversal: the identity `post_migrate` receiver queried `identity_role` after the table was dropped. `apps/l1/identity/apps.py` now checks table existence before synchronizing roles. A second attempt to use `migrate zero` as a single command returned `CommandError: No installed app with label 'zero'`; per-app reversal was used instead.

## 6. Final test results

Command:

```text
.venv/Scripts/python.exe -m pytest -ra
```

Output:

```text
.................................................................        [100%]
65 passed in 21.29s
```

Final counts: **65 passed, 0 failed, 0 skipped**. The previously skipped secret-scanner test now runs and passes (the scanner exists). No test was skipped or hidden.

## 7. Static analysis, security, and frontend validation

| Check | Command | Result |
| --- | --- | --- |
| Ruff | `.venv/Scripts/ruff.exe check apps config tests tools/compile_messages.py tools/scan_secrets.py` | `All checks passed!` (exit 0) |
| MyPy | `.venv/Scripts/mypy.exe apps config` | `Success: no issues found in 84 source files` (exit 0) |
| Import-linter | `.venv/Scripts/lint-imports.exe --no-cache --no-logo` | 84 files, 80 dependencies; **6 kept, 0 broken** (exit 0) |
| Secret scan | `.venv/Scripts/python.exe tools/scan_secrets.py` | `Secret scan passed (163 files checked).` (exit 0) |
| Django check | `.venv/Scripts/python.exe manage.py check --settings=config.settings.test` | `System check identified no issues (0 silenced).` (exit 0) |
| Production deploy check | `DJANGO_SETTINGS_MODULE=config.settings.production ... manage.py check --deploy` with strong secret, explicit host, DB/Redis env | `System check identified no issues (0 silenced).` (exit 0) |
| Migration drift | `.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test` | `No changes detected` (exit 0) |
| Translation compile | `.venv/Scripts/python.exe tools/compile_messages.py` | Compiled fa (57 entries) and en (1 entry) (exit 0) |
| Frontend build | `npm run build` | CSS and JS bundles built (exit 0) |
| Frontend validation | `npm run validate` | `Frontend validation passed (7 templates, CSS and JS bundles checked).` (exit 0) |
| Python audit | `.venv/Scripts/pip-audit.exe` | `No known vulnerabilities found` (exit 0) |
| Node audit | `npm audit --audit-level=high` | `found 0 vulnerabilities` (exit 0) |

**MyPy fixes made during continuation:** removed invalid `noqa`/indexed settings mutations by using environment-driven settings; added accurate generic manager/query types for the custom user and audit models; matched Django `Model.save` signatures; guarded nullable actor UUID; used `__dict__` attribute storage for request correlation/language context; typed identity form cleaned data; typed jobs admin queryset and actor handling. No configuration checks were disabled and no broad ignores remain.

**Import-linter contracts:** core shared kernel, audit/jobs/observability imports limited to core, identity limited to approved downward edges, and no cycles. All 6 contracts kept.

**Production fail-closed behavior:** the test suite also verifies that importing production settings without `DJANGO_SECRET_KEY` fails with the expected missing-secret error (exit non-zero).

**Historical A0 document validators:** `tools/validate_docs_a02.py`, `validate_docs_a04.py`, and `validate_docs_a05.py` exited 1 because they assume a documentation-only repository. A02 reports unexpected implementation files (`manage.py`, `pyproject.toml`, `package.json`, `Dockerfile`); A04/A05 report unexpected implementation files, and A04 also reports the README verdict is not updated. Their architecture-content checks printed PASS. These are pre-existing A0 doc-only validators and were not modified or weakened.

## 8. Docker Compose services and health

`docker compose config` completed with exit 0.

Final `docker compose up -d --build` completed with exit 0. Live status:

```text
postgres running Up 2 hours (healthy)
redis running Up 32 minutes (healthy)
scheduler running Up 5 minutes (healthy)
web running Up 5 minutes (healthy)
worker running Up 5 minutes (healthy)
```

Endpoints:

```text
GET /healthz -> HTTP 200 {"status": "ok"}
GET /readyz  -> HTTP 200
{"status": "ok", "checks": {"database": "ok", "cache": "ok", "worker": "ok", "scheduler": "ok"}, "capabilities": {"web": "ok", "asynchronous": "ok"}}
```

Services use loopback host ports `127.0.0.1:55432` (PostgreSQL), `127.0.0.1:56379` (Redis), and `127.0.0.1:8000` (web). Postgres and Redis volumes are named; no unrelated `kasb*` containers were touched.

## 9. Celery worker and scheduler verification

- `docker compose exec -T worker celery -A config inspect ping --timeout 5` returned `-> worker@3172a27d60a2: OK / pong / 1 node online`.
- Worker startup logs show app `aquatic_intelligence_platform`, queues `default` and `outbox`, concurrency 1, and registered tasks:
  - `jobs.tasks.process_outbox`
  - `observability.tasks.scheduler_heartbeat`
  - `observability.tasks.worker_heartbeat`
- Beat logs show scheduler activity, for example:
  - `Scheduler: Sending due task drain-outbox (jobs.tasks.process_outbox)` every 2 seconds.
  - `Scheduler: Sending due task scheduler-heartbeat (observability.tasks.scheduler_heartbeat)` every 15 seconds.
  - `Scheduler: Sending due task worker-heartbeat (observability.tasks.worker_heartbeat)` every 30 seconds.
- Worker logs show successful execution of `observability.tasks.scheduler_heartbeat`, `observability.tasks.worker_heartbeat`, and `jobs.tasks.process_outbox`.
- No application tracebacks, CRITICAL entries, or unexpected restart loops were found in recent logs.

**Heartbeat defect fixed:** initially the worker heartbeat was written only at worker startup, so `/readyz` became `degraded` with `worker=stale` after 120 seconds. The existing `observability.tasks.worker_heartbeat` task was added to the Beat schedule (30 seconds default) and a test assertion was added. Heartbeat rows now include periodic `worker` (`celery-worker`) and `scheduler` (`scheduler`) updates, and `/readyz` remains `ok`.

**Outbox through the real worker:** a probe event (`foundation.probe`, event UUID `11111111-1111-4111-8111-111111111111`) was published inside `transaction.atomic()` in the web container. The real worker claimed it and logged `{'claimed': 1, 'processed': 0, 'retried': 0, 'dead_lettered': 1, 'skipped': 0}`. The row ended in `dead_letter` with `PermanentHandlerError`/`PayloadValidationError: No handler is registered for event type 'foundation.probe'`. This is expected in A1 because no business consumer modules or handlers are registered yet; handler success, retry, deduplication, lease recovery, permanent failure, dead-letter, and replay paths are covered by the test suite.

## 10. Redis degradation and recovery

Test performed against the running Compose stack:

1. `docker compose stop redis`.
2. With Redis stopped:
   - `GET /healthz` -> HTTP 200 `{"status": "ok"}`.
   - `GET /readyz` -> HTTP 200 `{"status": "degraded", "checks": {"database": "ok", "cache": "unavailable", "worker": "ok", "scheduler": "ok"}, "capabilities": {"web": "ok", "asynchronous": "degraded"}}`.
   - `GET /fa/` -> HTTP 200, `<html lang="fa" dir="rtl" ...>`.
   - `GET /admin/login/` -> HTTP 200.
   - Admin login POST with bad credentials -> HTTP 200; no HTTP 500.
   - Web logs showed structured `WARNING` messages `login.throttle.unavailable` from `aip.identity.throttle`; no traceback.
3. `docker compose start redis`; Redis became healthy.
4. With Redis restored:
   - `GET /readyz` -> HTTP 200 `{"status": "ok", "checks": {"database": "ok", "cache": "ok", "worker": "ok", "scheduler": "ok"}, "capabilities": {"web": "ok", "asynchronous": "ok"}}`.

Expected design behavior: Redis is an accelerator, not a source of truth. Sessions and permissions stay in PostgreSQL. A Redis outage degrades asynchronous capability and reports `cache=unavailable`; it must not be reported as a database failure or produce unrelated HTTP 500s. Login throttling fails open with an explicit warning when Redis is unavailable; `/readyz` still reports the degraded state rather than a false `ok`.

## 11. Browser results

Tool: `tools/browser_check.mjs` using `playwright-core` 1.66.0 and local Microsoft Edge (`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`), headless.

Commands:

```text
node tools/browser_check.mjs --base-url http://127.0.0.1:8000
  -> BROWSER_NORMAL_EXIT=0, {"passed": true, "checks": 9, "failures": []}

docker compose exec -T web python manage.py toggle_language en --disable --settings=config.settings.development
node tools/browser_check.mjs --base-url http://127.0.0.1:8000 --english-disabled
  -> BROWSER_DISABLED_EXIT=0, {"passed": true, "checks": 4, "failures": []}
docker compose exec -T web python manage.py toggle_language en --enable --settings=config.settings.development
GET /en/ -> 200
```

Normal checks: 4 viewport widths (320, 390, 768, 1440) × 2 languages (fa/rtl, en/ltr), plus one reduced-motion check at 390. Verified per combination:

- HTTP 200 and correct `<html lang>` / `dir`.
- Exactly one `h1`, `main#main`, skip link, no duplicate ids, active language link `aria-current="page"`, all buttons have accessible names.
- No horizontal overflow (`documentElement.scrollWidth` and `body.scrollWidth` within viewport).
- Theme tokens present; theme toggle sets `aip_theme=dark` with dark `--bg=#051211`, then `aip_theme=light` with light `--bg=#f3f7f6`.
- Menu opens; anchor navigation reaches `#foundation`; HTMX refresh requests `/fa/status/` or `/en/status/` with 200 and keeps the status panel; Alpine notice dismisses.
- Keyboard: first Tab focuses `.skip-link`; Enter moves focus to `main#main`.
- No console errors, page errors, failed requests, or unexpected HTTP error responses; CSP allows `'self'` only and still reports no violations.
- Reduced-motion media query matches and transition duration is reduced to `1e-06s`.

English-disabled checks at 320, 390, 768, 1440:

- `/en/` returns 404 with "This language is not available.".
- `/en/status/` returns 404.
- `/fa/` returns 200 and contains no `href="/en/"` link.
- No horizontal overflow; no unexpected console/request errors beyond the expected `/en/` 404.
- English re-enabled afterwards; `/en/` returned 200.

**Browser defects found and fixed:**

1. HTMX injected a `<style>` block for indicator classes, violating `style-src 'self'`. Fixed with `htmx.config.includeIndicatorStyles = false` in `static_src/js/main.js`.
2. Alpine `x-show` wrote inline `style="display:none"`, violating CSP. Replaced with CSP-safe `x-bind:data-visible` plus CSS `.notice:not([data-visible="true"])` in the components layer.
3. Favicon requests returned 404; added `static/favicon.svg` and a `<link rel="icon">`.

Artifacts saved in the project:

```text
docs/reports/artifacts/a1-browser/results.json
docs/reports/artifacts/a1-browser/results-english-disabled.json
docs/reports/artifacts/a1-browser/fa-320.png
docs/reports/artifacts/a1-browser/fa-390.png
docs/reports/artifacts/a1-browser/fa-768.png
docs/reports/artifacts/a1-browser/fa-1440.png
docs/reports/artifacts/a1-browser/en-320.png
docs/reports/artifacts/a1-browser/en-390.png
docs/reports/artifacts/a1-browser/en-768.png
docs/reports/artifacts/a1-browser/en-1440.png
docs/reports/artifacts/a1-browser/english-disabled-320.png
docs/reports/artifacts/a1-browser/english-disabled-390.png
docs/reports/artifacts/a1-browser/english-disabled-768.png
docs/reports/artifacts/a1-browser/english-disabled-1440.png
```

Viewport simulation is not physical iPhone or Android device testing. Only desktop Edge headless was used; Safari, Firefox, and physical devices were not tested.

## 12. CI workflow

Created `.github/workflows/ci.yml` with one job `quality` and 19 steps:

- `actions/checkout@v4`
- `astral-sh/setup-uv@v5` (uv `0.13.17`) and Python `3.14.11`
- `uv sync --frozen --python 3.14.11`
- `actions/setup-node@v4` with Node `24` and npm cache
- `npm ci`, `npm run build`, `npm run validate`
- compile translations, secret scan
- Ruff, MyPy
- Django system checks, migration drift check, migrate
- Pytest
- Import-linter
- `pip-audit`
- `npm audit --audit-level=high`

CI uses GitHub service containers `postgres:18.7` and `redis:8.2.13-alpine` with health checks, and explicit test environment variables. No `continue-on-error` is used.

Local validation: YAML parsed successfully (`jobs: ['quality'] steps: 19`). All equivalent checks listed in sections 6 and 7 passed locally. **The workflow was not executed by GitHub Actions**, so no remote CI pass is claimed.

## 13. Remaining defects, limitations, and unverified items

- GitHub Actions was not run remotely; only local equivalents were executed.
- Production deployment, production WSGI/ASGI server, TLS, external monitoring, and backups were not built or tested. Compose `web` uses Django's development server.
- Browser verification is viewport simulation on desktop Edge headless, not physical mobile devices, Safari, or Firefox.
- MFA (ADR-007) is not implemented. `identity.services.require_mfa` is a hook that returns `False`; no TOTP device model exists.
- Outbox archive/purge retention is not implemented; `AIP_OUTBOX_PROCESSED_RETENTION_DAYS` is configured but no purge task exists.
- No business consumer modules exist, so no production outbox handlers are registered. A real-worker probe event dead-letters with "No handler is registered"; success-path handling is tested in pytest only.
- Foundation/core and identity events write audit rows synchronously and do not publish outbox events in A1; outbox event publishing by foundation is deferred until consumer modules exist.
- Historical A0 doc-only validators (`validate_docs_a0*.py`) exit 1 because implementation files now exist (and A04 expects an old README verdict). Their architecture content checks pass; they were left unchanged.
- `npm ci` was run after lock creation; it reinstalled dev dependencies and built assets successfully. Docker Compose image builds use the same lock files.
- The development stack remains running after verification. No production or unrelated database was modified.

## 14. Architecture inconsistencies discovered

1. **`WorkerHeartbeat` ownership:** architecture documents assign `WorkerHeartbeat` to `jobs`, but the import contract forbids `observability -> jobs` and liveness reporting must not import outbox. Implemented in `observability` as table `observability_worker_heartbeat`; this documented deviation must be approved or the architecture/contracts reconciled.
2. **Periodic worker heartbeat:** architecture requires periodic worker and scheduler heartbeats; initial code only wrote a worker heartbeat at startup. Fixed by scheduling the existing `observability.tasks.worker_heartbeat` task from Beat. The row name from Beat is `celery-worker` (environment-based), while `worker_ready` records the hostname-based worker name; readiness checks the latest worker heartbeat across names.
3. **Foundation event publishing:** A1 foundation services (core settings, identity role changes, owner bootstrap) write audit rows directly and do not publish outbox events. This is consistent with "no consumer modules exist" in A1 but is less than the eventual event-driven module communication design; it must be revisited before modules rely on foundation events.
4. **MFA gap:** ADR-007 describes MFA, but A1 has only a disabled hook. This is deferred, not implemented.
5. **Historical document validators:** A0 validators assume no implementation files exist. They are not aligned with the post-A1 repository and fail on file presence checks, while architecture-content checks pass.

## 15. A1 acceptance verdict and next mission

**Verdict: ACCEPTED FOR INDEPENDENT REVIEW — locally verified, not yet approved.** The A1 engineering foundation is implemented and verified locally against PostgreSQL 18.7, Redis 8.2.13, and the full Compose stack. All 65 tests pass with 0 skipped and 0 failed; Ruff, MyPy, import-linter, frontend validation, secret scanning, dependency audits, migration forward/reverse/reapply checks, production deploy check, browser checks, Redis degradation/recovery, and real worker/scheduler checks passed. No business modules were started. Remaining limitations and architecture deviations are listed above and require reviewer disposition.

**Recommended next mission:** independent architecture and engineering review of Mission A1 (including the `WorkerHeartbeat` ownership deviation, periodic heartbeat approach, deferred MFA, and outbox retention). After approval, define and start Mission A2 from the approved roadmap (business-module foundation, starting with the smallest approved module slice). Do not begin A2 before that review.
