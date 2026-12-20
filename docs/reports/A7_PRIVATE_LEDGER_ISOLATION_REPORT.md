# A7 Private Ledger Isolation Report

## Status

Technical isolation foundation created in `apps/l4/private_ledger` per ADR-013. ODD-14 remains open; no personal ledger domain models, entry screens, transactions, accounts, asset valuation, or private reports exist. No private data was seeded.

## Components

- `apps.py`: `PrivateLedgerConfig`; registers no signals, admin, outbox handlers, or business models while ODD-14 is open.
- `router.py`: `PrivateLedgerRouter` sends reads/writes/migrations for app label `private_ledger` only to alias `private_ledger`; rejects migrations of any other app on the private alias and of private models on other aliases; rejects relations between private and business models.
- `config/settings/base.py`: adds `DATABASES["private_ledger"]` only when `PRIVATE_POSTGRES_DB` and a distinct `PRIVATE_POSTGRES_USER` are set (and the user differs from the business user); no fallback to the business database user or name. `DATABASE_ROUTERS` points to the private router. Gates: `AIP_PRIVATE_LEDGER_ENABLED` (default false), `AIP_PRIVATE_LEDGER_REAUTH_SECONDS` (default 900 = 15 minutes).
- `config/settings/test.py`: adds a disposable test alias (`PRIVATE_POSTGRES_DB`, default `aip_private`) and enables the gate for tests.
- `config/settings/production.py`: forces `AIP_PRIVATE_LEDGER_ENABLED = False`.
- `middleware.py`: `PrivateLedgerAccessMiddleware` protects `/owner/ledger/`. Checks in order: authenticated active user; `owner` role (or superuser) AND `private_ledger.access` capability; alias configured, distinct database name, and feature gate; confirmed MFA session (`mfa.session_mfa_verified`); recent password re-authentication within `AIP_PRIVATE_LEDGER_REAUTH_SECONDS`; reauth path `/owner/ledger/reauth/` is the only allowed path without a fresh re-auth timestamp. Failures return generic text (401->login redirect, 403, 503) without connection strings or credentials and record `private_ledger.access.denied` audit metadata (reason/path only).
- `views.py`: `status` performs only `SELECT 1` on the isolated alias after the gate; `reauth` re-authenticates the current user with password and stores a timestamp in the session. Audit events record action, route, and remaining seconds only; they never record amounts or personal details.
- `urls.py`: `/owner/ledger/` and `/owner/ledger/reauth/` mounted from `config/urls.py`.
- No admin registration, no JSON API, no AI tool, no catalog/knowledge/search integration, no reporting join.

## Tests and evidence

- Alias present in test settings; router refuses migrations for reporting on private alias and private models on default alias; cross-app relation returns False.
- Anonymous request redirects to login; administrator and support users get 403; owner without MFA session redirects to MFA flow.
- Owner with MFA session but no recent re-auth is redirected to `/owner/ledger/reauth/`; wrong password returns 400 and records failure audit; correct password sets session marker, redirects to `/owner/ledger/`, and the status page returns 200 with `private_ledger` and ODD-14 text; audit metadata for all `private_ledger.*` events contains no `amount` text.
- Gate disabled -> 503 safe denial. Missing alias -> `private_alias_ready()` false. Alias reusing the business database name -> false.
- Import-linter contract: no module except its own package imports private ledger; private ledger imports only audit/identity (indirect through those allowed), never jobs, media, observability, business modules, or config.
- Worker/scheduler credential exclusion is a deployment configuration requirement: `PRIVATE_POSTGRES_*` must be supplied only to the web process per ADR-013; this was not tested against a deployed stack in this continuation.

## Separate backup boundary (documented, not newly executed)

See `docs/operations/PRIVATE_LEDGER_BACKUP_BOUNDARY.md`. Existing backup tools were not modified or deleted. Separate backup invocation uses a separate database, artifact, encryption key, and role, and restores only into a disposable target; no combined business+private dump is permitted.

## Limitations

- Stage 1 residual risk from ADR-013 (web process compromise reaches both databases) and ODD-27 remain open.
- No separate owner database role integration test was executed against a live split-role cluster in this continuation; tests use the disposable alias with the same test server credentials.
- Only a foundation status page exists; no private ledger functionality is implemented while ODD-14 is open.

## Addendum — split-role isolation executed (2026-12-20)

The split-role limitation above was addressed by `tests/test_a7_private_isolation.py` (3 tests: dedicated non-superuser roles/databases, router, actual Django connections, fail-closed settings, non-owner denial) and the browser private ledger MFA/re-auth checks using `tools/a7_browser_db_setup.py` and disposable `aip_private_browser`/`aip_private_app`. See `A7_PRIVATE_DATABASE_ISOLATION_REPORT.md`. Stage 1 residual risk (web process holds both credentials) and ODD-27 remain open.
