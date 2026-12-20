# A7 Private Database Isolation Report

## Status

**PASS locally for split-role PostgreSQL privilege isolation, router behavior, fail-closed settings, and browser gate enforcement.** ODD-14 (private ledger domain) and ODD-27 (isolation stage / residual-risk acceptance) remain open; no private ledger business models or data exist.

## Environment and command

- Disposable PostgreSQL 18.7 at `127.0.0.1:12448`
- `.venv/Scripts/python.exe -m pytest tests/test_a7_private_isolation.py -q` — 3 passed
- Full `pytest -q` — 251 collected, exit `0`
- Browser private ledger check executed against disposable `aip_private_browser` DB / role `aip_private_app`; see `A7_BROWSER_E2E_ACCEPTANCE_REPORT.md`

CI quality job runs these tests on the PostgreSQL 18.7 service; CI catalog-browser job creates `aip_private`/`aip_private_app` with `tools/a7_browser_db_setup.py` and sets the private env values before starting the dev server.

## Test 1 — Split-role database privileges and no cross-DB FK

Fixture `isolated_databases` creates, per test run, two disposable databases (`aip_biz_<suffix>`, `aip_priv_<suffix>`) and two dedicated non-superuser roles:

- `aip_biz_<suffix>`: `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT`
- `aip_priv_<suffix>`: same attributes

The admin `aip` connection is used **only** to provision and drop databases/roles/probe tables. All access checks run through the dedicated non-superuser roles.

Verified:

- **Business role on business DB:** connect, insert/select `business_probe` works; `CREATE TABLE` denied (`InsufficientPrivilege`).
- **Business role on private DB:** connect allowed only to reach the schema; `SELECT`, `INSERT`, `UPDATE`, `DELETE` on `private_probe` all denied; `CREATE TABLE` denied. Schema usage was granted only to the private role, and private table DML only to the private role.
- **Private role on private DB:** insert/select/update/delete `private_probe` works; `CREATE TABLE` denied.
- **Private role on business DB:** connection/access raises `InsufficientPrivilege` or `OperationalError` (no database CONNECT grant).
- **No cross-database FK:** `ALTER TABLE private_probe ADD CONSTRAINT cross_fk FOREIGN KEY (id) REFERENCES business_probe(id)` fails; PostgreSQL cannot reference a table in the other database and the private role also lacks rights to the business table.
- Database-level `REVOKE ALL ... FROM PUBLIC` is applied before granting CONNECT to the selected roles.

## Test 2 — Router and actual Django connection separation

With `django_db(databases=["default", "private_ledger"])`:

- Router `allow_migrate` decisions: `private_ledger` models migrate only on alias `private_ledger`; other apps are refused on `private_ledger`; private models are refused on `default`; unrelated app/alias pairs are allowed on `default`.
- Router rejects relations between private and business models (`allow_relation` false).
- Actual Django connections are inspected after replacing test alias settings dicts via a pytest-django-allowed override with the disposable databases/roles:
  - default connection runs as the business role against the business DB;
  - private connection runs as the private role against the private DB;
  - user names and database names are distinct; private connection cannot query business probe and vice versa.
- This verifies more than unit-level router return values: the configured Django aliases actually use distinct credentials and databases.

## Test 3 — Fail-closed configuration and non-owner denial

- Missing private alias (`private_alias_ready()` false) fails closed.
- Alias reusing the business database name fails closed.
- Gate disabled fails closed (status page returns 503 before touching private DB).
- Non-owner authenticated user with MFA session is denied with 403 on `/owner/ledger/`; owner session without recent re-auth is redirected to `/owner/ledger/reauth/`; wrong password returns 400 and does not set re-auth; correct password sets the session marker and status page returns 200 with `private_ledger`/ODD-14 text; audit metadata for private ledger events contains no amount text.

## Browser-level private ledger evidence

- Support user: `403` on `/owner/ledger/`.
- Owner: login + TOTP MFA enrolment; `/owner/ledger/` redirects to `/owner/ledger/reauth/`; wrong password rejected; correct password returns status `200`; page contains `private_ledger` and `ODD-14` and no amount-like text; axe serious violations `0`.
- Customer: `403` on `/owner/ledger/`.
- No private ledger tables are created or seeded; the router has no business models to migrate while ODD-14 is open.

## Residual risks and limitations

- **Stage 1 residual risk (ADR-013, ODD-27):** the web process holds both business and private database credentials; a web-process compromise can reach both databases. Worker/scheduler credential exclusion is a deployment requirement and was not tested against a live deployed stack in this run.
- Production settings force `AIP_PRIVATE_LEDGER_ENABLED=False`; public production remains blocked.
- Tests use disposable PostgreSQL on a single server; network-level database separation/firewalling is deployment scope.
- The CI browser private DB uses the admin `POSTGRES_*` credentials only to provision the private role/database; application requests use `aip_private_app`.
