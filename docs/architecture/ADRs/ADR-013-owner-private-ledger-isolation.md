# ADR-013 — Owner private ledger isolation

- **Status:** Proposed (revised in Mission A0.4: no module imports `private_ledger`; `admin_console` link only; Stage 1/Stage 2 matrix unchanged)
- **Date:** 2026-12-16
- **Verified on:** 2026-12-16 (design verification only; no deployment or test was run)

## Context

The owner private ledger holds personal investments, withdrawals, transactions, accounts, assets, liabilities, and private reports. Only the owner may access it. It must never be exposed through public APIs, customer interfaces, staff permissions, AI retrieval, public documentation, or demo data. Personal finances must not mix with business accounting.

Mission A0 described a separate database and database role, and the Mission A0.1 text stated that the primary web and worker processes held credentials for both databases. Mission A0.1 stated that threat boundary honestly and defined two stages. Mission A0.2 applies least privilege to each process: **the private-ledger credential must not be granted to every process automatically.** Only the `web` process that serves the owner route holds it; `worker` and `scheduler` do not.

## Decision

Use this design at both stages:

1. **Separate database.** The `private_ledger` app uses a second PostgreSQL database `aip_private` on the same PostgreSQL server (separate database, separate owner role, separate connection alias in Django `DATABASES["private_ledger"]`). A database router sends all `private_ledger` models only to this alias. No foreign keys cross between databases. The normal application database role has no privileges on `aip_private`; a dedicated role is used only by the private ledger connection.
2. **Separate code module.** `apps/private_ledger` is a self-contained Django app with its own models, admin, views, migrations path, and services. It has no dependency on any other app except `identity` for the owner user ID check (by UUID comparison, not a cross-database FK). No module imports it. Its URLs are mounted from its own app in the project URL configuration; `admin_console` renders a plain link to `/owner/ledger/` only.
3. **Authorization gate.** Access requires: authenticated owner flag + `private_ledger.access` permission assigned only to the owner role + TOTP MFA on the owner session + recent re-authentication (password confirmation within the session; re-auth valid for 15 minutes). URLs live under a separate path (`/owner/ledger/`) protected by middleware that denies all non-owner accounts. No customer-facing endpoint, no JSON API, no AI tool registration, no search indexing, no reporting join.
4. **Data hygiene.** Private ledger data is excluded from AI retrieval, reporting, public search, demo data seeds, general exports, logs, and analytics. Private ledger data is excluded from demo data and from general exports. It is excluded from fixtures and from serialized backups that leave the server (its dump is encrypted separately with a different key). Its media (if any) goes to a private prefix with signed access. Audit events for access and changes are written to the business audit log but contain no amounts.

### Process credential matrix (least privilege)

**Stage 1 (actual design now: one application process family on one VPS):**

| Process / role | Business DB `aip` role | Private DB `aip_private` role | Reason |
| --- | --- | --- | --- |
| `web` (gunicorn/Django) | `aip_app` (read/write on business tables only) | `aip_private_app` (SELECT/INSERT/UPDATE on private tables only) | Serves `/owner/ledger/` for the owner; no other process needs private data |
| `worker` (Celery) | `aip_worker` (domain reads/writes needed by tasks; outbox updates; payment reconciliation) | **No credential, no connection alias access** | No worker task reads or writes private ledger. Cross-database events are forbidden; private ledger has no async jobs |
| `scheduler` (Celery Beat) | `aip_scheduler` (read task schedule state, dispatch marks) | **No credential** | Periodic jobs are business expiry, reconciliation, indexing, reporting; none touch private ledger |
| backup job (host cron/script) | `aip_backup` (pg_dump read-only on `aip`) | `aip_private_backup` (pg_dump read-only on `aip_private`) | Runs as a separate script with separate credentials and separate encryption keys; not part of the `web` runtime |
| migration step (deploy) | `aip_migrate` (DDL on `aip`) | `aip_private_migrate` (DDL on `aip_private`) | Runs during deploy only; credentials not available to runtime containers |
| PostgreSQL superuser | not used by application | not used by application | Administrative boundary, documented in threat model |

- The `worker` and `scheduler` containers do **not** receive `PRIVATE_DATABASE_URL` or the private role password. The private connection alias is configured only in the `web` container (and the private migrate/backup steps). This reduces the credential exposure surface: a compromised worker or scheduler cannot connect to `aip_private` with its own environment.
- If a future feature needs a private-ledger background job, it must run in the `web`-owned private process context or move to Stage 2; the worker must not be given the credential silently. Such a change updates this ADR and the threat model.
- The `web` process still holds both credentials. That is the Stage 1 residual risk (see below).

**Stage 2 (not built now):**

| Process / role | Business DB | Private DB | Reason |
| --- | --- | --- | --- |
| `web` / `worker` / `scheduler` | `aip_app` / `aip_worker` / `aip_scheduler` | **No credential** | Private ledger is served by an isolated process |
| `owner_ledger` (separate process/container, optionally separate host) | none (or read-only identity check through a tightly scoped API/DB role) | `aip_private_app` only | Owns `/owner/ledger/` route, its own credentials, and a restrictive network policy |
| backup job | separate business backup role | separate private backup role and key | Independent custody |

### Threat boundary: what the separate database actually protects

The separate database and role **do**:

- prevent an ordinary business-database query, ORM model, report, join, or migration from touching private tables;
- prevent SQL injection or an SQL error that only uses the business database role from reading `aip_private`;
- prevent a business-database credential leak or a leaked business-only dump from exposing private data;
- keep backups, restore, grants, and encryption keys independent;
- make accidental cross-module reads fail loudly;
- in Stage 1 with the credential matrix above, keep the private credential out of the worker and scheduler processes.

The separate database and role **do not**:

- protect the private ledger if the **web process is fully compromised or remote code execution (RCE)** occurs, because that process legitimately holds both connection credentials and serves `/owner/ledger/`;
- protect against a malicious or compromised **deployment shell, host, root/owner account, or `.env` reader**, because that party can read all database credentials and both dumps;
- protect against an authenticated **owner session compromise** that also passes MFA and re-authentication; MFA, session hardening, and re-authentication reduce but do not eliminate this;
- protect against a privileged database superuser or someone with the migration role.

An unauthorized **employee or staff account** without the owner flag/capability cannot enter through the application; that is an application authorization control with separate database support.

### Stage 1 — Initial deployment (accepted residual risk)

- One application process family (`web`, `worker`, `scheduler`) connects to `aip` with per-component narrow roles. **Only `web` connects to `aip_private`**, with a dedicated narrow role used only for owner-ledger routes. The private connection is opened lazily and only inside the owner route/service; no startup query, no model import outside `private_ledger`, no reporting join.
- Credentials are separate per role (separate env vars/secrets), least privilege, rotated on a defined schedule, and never logged. The `web` container's environment holds the private credential; `worker` and `scheduler` do not.
- **Accepted residual risk:** a full `web`-process compromise (RCE) or host/deployment-shell compromise can reach both databases. The owner accepts this residual risk for the initial stage in **ODD-27**. Mitigations in Stage 1: minimal exposed services, container least privilege and read-only filesystem where possible, dependency patching, no debug in production, restricted SSH, separate backup keys, audit of private access, monitoring, and the worker/scheduler credential exclusion above.
- This stage is the **actual** design. The stronger stage is not implemented now.

### Stage 2 — Stronger future isolation (not built now)

- A separate owner-ledger process or service with its own deployment/container (and optionally its own host), its own credentials and database (or same server with a network policy that only that process can reach), and a separate entry route authenticated at the edge, holding only the private connection.
- The business web/worker/scheduler processes then have **no** private-database credentials. Compromise of the business process no longer exposes the private ledger; compromise of the owner-ledger process is the new boundary.
- Trigger to design and build it: ODD-27 selects stronger isolation; more than one person needs access; a regulatory or personal risk assessment requires physical separation; or a security review finds the Stage 1 residual risk unacceptable.
- Until then, no document may claim that the private ledger is isolated from a compromised web process or host.

Separation level: **separate database in the same PostgreSQL cluster** is justified over a schema-only split because database privileges, dumps, and encryption keys are simpler to reason about, and the cost is one connection alias and route config. A separate server is not justified for the initial stage; it is the Stage 2 path.

Migrations for `private_ledger` run with the `--database=private_ledger` flag in the deployment procedure. Tests use a dedicated test database alias and assert that the default connection role cannot query private tables. Tests also assert that staff roles, AI tools, reporting, search, exports, and demo fixtures do not include private data, and that worker/scheduler configuration contains no private credential.

## Alternatives considered

1. **Logical separation only (permission checks in one schema).** Weakest: a permission bug or a careless ORM query could expose data. Rejected.
2. **Separate schema in the same database.** Good improvement, but shares database role, connection, and backup path by default. Rejected in favor of a separate database.
3. **Separate database with both credentials injected into every container.** Rejected in Mission A0.2: least privilege removes the private credential from worker and scheduler; only the web process that serves the owner route needs it.
4. **Separate server or managed instance.** Strongest, but adds hosting cost and operations for a single user. Rejected for the initial stage; this is the Stage 2 option.
5. **External spreadsheet or password manager only.** Not part of this system; rejected if owner wants integrated reports.
6. **Two separate processes from day one (Stage 2 immediately).** Rejected for initial cost. The path exists and is recorded as ODD-27.

## Advantages

- Simple, testable isolation with real database privilege boundaries for ordinary access and business-role leaks.
- Least-privilege process credentials: worker and scheduler cannot reach private data.
- Backup and restore are separate with different encryption keys.
- Residual risk is stated, not hidden.

## Disadvantages

- Two databases to migrate and back up; slightly more deployment steps.
- Stage 1 does not isolate a fully compromised web process or host.
- Two role sets (`aip_app`, `aip_worker`, `aip_scheduler`, `aip_private_app`, backup/migrate roles) to manage.
- No ORM relationship between business and private data; any cross-reference is by stored external ID or manual entry.

## Consequences

- CI tests include negative tests: staff users, AI tools, reporting, search, fixtures, the default DB role, and a configured worker environment cannot read private tables or obtain the private credential.
- The accepted Stage 1 residual risk is recorded in ODD-27 and must be confirmed by the owner before production.
- Stage 2 is a deployment/architecture change, not a rewrite; it moves the connection and route to an isolated process and removes the credential from the web process.

## Security implications

- Multiple independent controls (database role, router, module boundary, middleware, MFA + re-auth, audit, per-process credential matrix) reduce ordinary exposure.
- They do not substitute for process isolation; see the threat boundary table above.
- Re-authentication: password confirmation within the session is valid for 15 minutes; after that the owner must re-enter the password. MFA is required on the owner session before `/owner/ledger/` is reachable; a session without MFA is redirected to the MFA step.
- Backups of `aip_private` use a separate encryption key stored separately from the business backup key.

## Performance implications

- Minimal; separate connection pool only inside the web process for owner routes. Owner-route queries are low volume.

## Operational implications

- Deployment script migrates both databases with separate migration roles; the runtime containers do not hold migration credentials.
- Restore procedure covers both databases with separate verification.
- Incident response must treat web-process or host compromise as potential private ledger exposure (THREAT_MODEL T-02, T-24, T-26, T-27, T-28). Worker/scheduler compromise does not by itself expose `aip_private` in Stage 1.

## Migration implications

- Moving to Stage 2 later requires changing the connection alias, moving the private dump, and deploying the isolated owner-ledger process and route; the private credential is removed from the business `web` container.

## Conditions that justify revisiting

- ODD-27 selects the stronger stage.
- More than one person needs access to personal finance data.
- A background job for the private ledger is requested (must not be added to the worker without updating this ADR).
- Regulatory or personal risk assessment demands physical separation.
- Backup encryption key management becomes centralized.
