# Mission A5 Staging Readiness Report — Final Acceptance Addendum (2026-12-18)

This addendum supersedes the A5 "Limitations / unverified" browser item and records the final staging acceptance results. Full evidence is in `FINAL_STAGING_ACCEPTANCE_REPORT.md` and `MASTER_A1_A5_FINAL_VERIFICATION_REPORT.md`.

- Browser E2E gap closed: A1 shell (normal + English-disabled), A2 catalog, A3 inventory, A4 commerce and a new MFA/operations browser workflow all passed on the current A5 code using Chrome 159.0.8154.59 and `playwright-core` 1.66.0 against isolated databases. Artifacts: `docs/reports/artifacts/a5-acceptance/`. Viewport simulation is not physical-device testing.
- Final full Pytest: 198 passed, 0 failed, 0 skipped, 0 errors (210.98 s final run; 182.63 s initial independent run).
- Isolated staging Compose stack was actually started and verified: Gunicorn non-root UID 10001, read-only root filesystem, internal PostgreSQL/Redis with no host ports, loopback-only web port, migration + collectstatic with least-privilege `aip_migrate`, healthy worker and Beat, MFA enforced, checkout/test adapter forced off, TestGateway unavailable, strict hosts, secure headers. Disposable project was removed after acceptance.
- Defects fixed during acceptance: `setup_db_roles.sql` target-database connection (database-local default privileges), staging migrate entrypoint, staging bootstrap admin vs least-privilege migrate role, staging healthcheck proxy header, loopback local override, backup key-file boundary and restore pre-validation/sidecar checks.
- Independent backup key-storage boundary implemented (`AIP_BACKUP_ENCRYPTION_KEY_FILE`); backup/restore with key stored outside repo and backup/media directories passed, including 6 negative checks and repeated restore.
- Real SQL role tests passed for migrate/app/backup/reporting roles, including negative DDL/role creation/write tests.
- Readiness degradation verified live for Redis and worker outages with recovery; PostgreSQL outage covered by automated tests.
- Staging load measurement: 0 errors at concurrency 1/4/8; 51.25/168.79/175.02 RPS; p95 33.45/41.67/81.30 ms on public/health endpoints with an empty staging database; no SLO claimed.
- Remote GitHub Actions still not executed (uncommitted source, no push). CI workflow updated locally with pinned Chromium install, new MFA browser job and new tools in Ruff list; YAML parsed locally.
- Public production remains not approved. Open decisions remain: ODD-02, ODD-03, ODD-04, ODD-17, ODD-18, ODD-26, ODD-28, backup retention, KMS/vault vendor, monitoring vendor, MFA recovery procedure/owner, deployment authorization. ADR-012 multiples-of-10-Rial rule remains in force.
- No commit, push, deploy, reset, clean or branch switch occurred.
