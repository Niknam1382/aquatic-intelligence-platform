# A6 Final CVE Disposition Report

Date: 2026-12-19
Branch: `phase/a6-intelligence-2026-12-19`
Scope: final A6 acceptance image, rebuilt from the addendum working tree before the final regression run.

## Verdict

**Public production is blocked.** The final image contains **15 unique HIGH CVEs (51 affected package rows), all unfixed by Debian 13 Trixie at scan time**. No CRITICAL vulnerabilities and no Python/Node.js findings were reported. The fixable-only vulnerability gate exits 0 because none of the 15 HIGH CVEs have a fixed version available; this is **not** a public-production approval.

No vulnerability was suppressed, ignored, or removed from the JSON artifacts.

## Image and scan identity

| Item | Value |
| --- | --- |
| Image | `aip-a6-acceptance:final-trixie` |
| Image digest | `sha256:51c38a12edbd860d8a57198c48eecb1f9496f09587e9f9dd58c2815a343d1e44` |
| Image size | `496,566,786` bytes |
| OS | Debian 13.8 (Trixie), amd64 |
| Runtime Dockerfile | `Dockerfile.production` |
| Base image | `python:3.14.11-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76` |
| Assets stage | `node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6` |
| uv stage | `ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9` |
| Runtime user | `appuser` (uid 10001), non-root |
| Trivy | `aquasec/trivy:0.58.2` |
| Trivy DB | `UpdatedAt` `2026-12-19T13:11:26.326022121Z` (`NextUpdate` `2026-12-20T13:11:26Z`); cached DB reused with `--skip-db-update` because the refresh download was too slow |
| Scan time | `2026-12-19T19:08:31.588937306Z` |
| Image rebuild | `docker build -f Dockerfile.production -t aip-a6-acceptance:final-trixie .`; build exit 0 |
| Scan input | `docker save aip-a6-acceptance:final-trixie` tar, scanned read-only inside Trivy container |
| SBOM | CycloneDX 1.6, 153 components |
| OS packages detected | 87 (Trivy scan log) |

The image was rebuilt after the addendum application changes (assistant view/template isolation of chat messages from Django flash messages, accessibility CSS fix, and `static/dist/app.css` rebuild). The previous acceptance image digest `sha256:d71e3f58…` remains in historical artifacts and is superseded by this digest.

Evidence:
- `docs/reports/artifacts/a6-acceptance/trivy-trixie-final-rebuilt.json`
- `docs/reports/artifacts/a6-acceptance/sbom-trixie-final-rebuilt.json`
- `docs/reports/artifacts/a6-acceptance/cve-inventory-final.json`
- `docs/reports/artifacts/a6-acceptance/cve-tracker/` (saved Debian Security Tracker pages for all 17 reviewed CVEs)
- Historical pre-rebuild evidence: `trivy-trixie-final.json`, `sbom-trixie-final.json`, `trivy-bookworm-baseline.json`, `sbom-bookworm-baseline.json` (preserved unchanged).

## Inventory summary

| Measure | Count |
| --- | --- |
| Total vulnerability rows | 202 |
| Unique vulnerability IDs | 103 |
| CRITICAL rows / unique | 0 / 0 |
| HIGH rows / unique | 51 / 15 |
| MEDIUM rows / unique | 72 / 42 |
| LOW rows / unique | 68 / 35 |
| UNKNOWN rows / unique | 11 / 11 |
| Python findings | 0 |
| Node.js findings | 0 |
| HIGH affected package occurrences | 51 |

By disposition:

| Disposition | Count | Notes |
| --- | --- | --- |
| Fixed | 2 | Historical CRITICAL CVEs verified fixed/not flagged in final image |
| Not applicable with evidence | 0 | No HIGH finding was dismissed as not applicable |
| Unfixed by upstream/distribution | 15 | All unique HIGH CVEs; Debian 13 has no fixed version |
| Unresolved and applicable | 15 | Affected OS package and vulnerable code are installed |
| Blocked pending further validation | 0 | Reachability constraints are documented, but not claimed as non-applicability |

## Unique HIGH CVE dispositions

All 15 rows are `affected` or `fix_deferred` in Trivy, have no `FixedVersion`, and have no fixed Debian 13 Trixie version in the Debian Security Tracker snapshot. Every affected package is an operating-system package in the final image. "Reachability constrained" below means no request-path reachability was demonstrated in the web or worker entrypoints; it does **not** mean the package or vulnerable code is absent, so each row remains unresolved and applicable.

| CVE | Affected package(s) / installed version | Rows | Trivy status | Debian 13 Trixie tracker status | Disposition and runtime reachability |
| --- | --- | ---: | --- | --- | --- |
| `CVE-2025-69720` | `libncursesw6`, `libtinfo6`, `ncurses-base`, `ncurses-bin` `6.5+20250216-2` | 4 | affected | ncurses `6.5+20250216-2` vulnerable; `[trixie] Minor issue` (crash in CLI tool) | Unfixed by Debian; unresolved applicable. ncurses CLI/tooling is installed, not invoked by web/worker entrypoints; reachability constrained. |
| `CVE-2026-119373` | `libsqlite3-0` `3.46.1-7+deb13u2` | 1 | affected | sqlite3 `3.46.1-7+deb13u2` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. Application uses PostgreSQL, not SQLite; no exposed endpoint executes attacker SQLite SQL. Library code present. |
| `CVE-2026-119374` | `libsqlite3-0` `3.46.1-7+deb13u2` | 1 | affected | sqlite3 `3.46.1-7+deb13u2` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. FTS5 index code present; PostgreSQL is the application database; reachability constrained. |
| `CVE-2026-119379` | `libsqlite3-0` `3.46.1-7+deb13u2` | 1 | affected | sqlite3 `3.46.1-7+deb13u2` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. Session-changeset code present; no attacker-controlled SQLite session input; reachability constrained. |
| `CVE-2026-119586` | `libsqlite3-0` `3.46.1-7+deb13u2` | 1 | affected | sqlite3 `3.46.1-7+deb13u2` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. `.recover` CLI path present; not invoked by the service; reachability constrained. |
| `CVE-2026-154739` | `libsqlite3-0` `3.46.1-7+deb13u2` | 1 | affected | sqlite3 `3.46.1-7+deb13u2` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. FTS heap overflow code present; PostgreSQL is used by the application; reachability constrained. |
| `CVE-2026-154740` | `libsqlite3-0` `3.46.1-7+deb13u2` | 1 | affected | sqlite3 `3.46.1-7+deb13u2` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. FTS heap overflow code present; PostgreSQL is used by the application; reachability constrained. |
| `CVE-2026-16742` | `libsystemd0`, `libudev1` `257.13-1~deb13u1` | 2 | affected | systemd `257.13-1~deb13u1` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. systemd-homed is not used and container PID 1 is gunicorn; library code present; reachability constrained. |
| `CVE-2026-54369` | `libacl1` `2.3.2-2+b1` | 1 | affected | acl `2.3.2-2` vulnerable; `[trixie] Will be fixed first in unstable, then point release update; not to be backported by individual patches` | Unfixed by Debian; unresolved applicable. Application performs no ACL operations on attacker-controlled paths; library code present; reachability constrained. |
| `CVE-2026-76642` | `bsdutils`, `libblkid1`, `liblastlog2-2`, `libmount1`, `libsmartcols1`, `libuuid1`, `login`, `mount`, `util-linux` `1:2.41.5-0+deb13u1` (login `1:4.16.0-2+really2.41.5-0+deb13u1`) | 9 | affected | util-linux; `[trixie] Minor issue` (tracker table has no fixed trixie row) | Unfixed by Debian; unresolved applicable. Container runs as non-root appuser without CAP_SYS_ADMIN and does not mount filesystems or invoke X-mount helpers; package code present; reachability constrained. |
| `CVE-2026-78408` | Same 9 util-linux-family packages, `1:2.41.5-0+deb13u1` | 9 | affected | util-linux; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. nsenter/cgroup join path not invoked by the service; non-root without CAP_SYS_ADMIN; reachability constrained. |
| `CVE-2026-78409` | Same 9 util-linux-family packages, `1:2.41.5-0+deb13u1` | 9 | affected | util-linux; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. X-mount.subdir detached-tree path not exposed; non-root without CAP_SYS_ADMIN; reachability constrained. |
| `CVE-2026-78410` | Same 9 util-linux-family packages, `1:2.41.5-0+deb13u1` | 9 | affected | util-linux; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. Restricted bind-mount path not exposed; non-root without CAP_SYS_ADMIN; reachability constrained. |
| `CVE-2026-91094` | `dpkg` `1.22.22` | 1 | affected | dpkg `1.22.22` vulnerable; `[trixie] Minor issue` | Unfixed by Debian; unresolved applicable. Package manager is not invoked at runtime and is not exposed by application endpoints; package code present; reachability constrained. |
| `CVE-2026-9538` | `perl-base` `5.40.1-6+deb13u1` | 1 | fix_deferred | perl `5.40.1-6+deb13u1` vulnerable; `[trixie] Minor issue; wait for regressions upstream sorted out` | Unfixed by Debian; unresolved applicable. Application is Python and does not invoke Perl Archive::Tar; module code present; reachability constrained. |

Total affected package occurrences in the table: `4 + 6×1 + 2 + 1 + 4×9 + 1 + 1 = 51`, matching the Trivy HIGH row count. Every unique HIGH CVE carries `CVSS` metadata in the JSON inventory where Trivy provided it.

## Historical CRITICAL CVEs reviewed

| CVE | Historical Bookworm baseline | Final Trixie image evidence | Disposition |
| --- | --- | --- | --- |
| `CVE-2025-7458` | CRITICAL in `libsqlite3-0` `3.40.1-2+deb12u2` | Final image installs `libsqlite3-0` `3.46.1-7+deb13u2`. Debian tracker marks trixie fixed at that version (`sqlite3 3.46.1-7+deb13u2 fixed`). Trivy final scan does not include this CVE. | **Fixed** |
| `CVE-2023-45853` | CRITICAL in Bookworm `zlib1g`; MiniZip heap overflow | Final image installs `zlib1g` `1:1.3.dfsg+really1.3.1-1+deb13u1`. Debian tracker marks trixie fixed at that version. On Bookworm, tracker notes `contrib/minizip not built and src:zlib not producing binary packages`; the separate `minizip` package was fixed. Trivy final scan does not include this CVE. | **Fixed** (and Bookworm build was not-applicable with evidence) |

## Reproducibility notes

- The scan did not use ignore files, waivers, or severity filters; all severities are retained in the JSON.
- The Debian tracker snapshots were retrieved on 2026-12-19 and saved under `docs/reports/artifacts/a6-acceptance/cve-tracker/`. Future point releases can change these statuses; rerun `tools/build_cve_inventory.py` after refreshing tracker pages and the Trivy DB.
- The rebuild used the same pinned base image digests as the prior acceptance image. `apt-get upgrade` was run during the build; the resulting OS package versions were scanned and match the versions listed above.
- Node/Python dependency audits are separate: `pip-audit` reported no known vulnerabilities and `npm audit --audit-level=high` reported 0 vulnerabilities on the final tree.

## Required owner decision

Public production remains **blocked** until either:

1. Debian 13 Trixie publishes fixed packages for all applicable HIGH CVEs and the image is rebuilt and rescanned clean of them; or
2. The owner formally accepts the residual risk in writing with an expiration/monitoring condition.

Until then, the A6 acceptance is limited to controlled local/staging verification with feature gates disabled and no public deployment.
