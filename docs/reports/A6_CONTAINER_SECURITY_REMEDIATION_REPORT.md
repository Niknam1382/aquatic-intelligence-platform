# A6 Container Security Remediation Report

**Date:** 2026-12-19
**Branch:** `phase/a6-intelligence-2026-12-19`
**Scope:** A6 continuation acceptance. Rebuild, rescan, and remediate the production image. No public production deployment.

## 1. Exact current image (before remediation)

- Dockerfile: `Dockerfile.production` at base commit `08a40fa0d614066a233e2c84e05bb490482e5d77` (checkpoint tag `checkpoint/a6-pre-acceptance-08a40fa`).
- Base images: `node:24-bookworm-slim` (assets build stage), `python:3.14.11-slim-bookworm` (runtime), `ghcr.io/astral-sh/uv:0.13.17`.
- Built image: `aip-a6-acceptance:08a40fa`, image ID `sha256:b833f0a4360676b7e0a8d4b6083fafb8ea00a0aad362a75c986754e92d446dad`, size `494,636,482` bytes.
- OS: Debian 12.15 (Bookworm). Python 3.14.11. `libsqlite3-0 3.40.1-2+deb12u2`; `zlib1g 1:1.2.13.dfsg-1+deb12u1`.
- Scanner: Trivy `aquasec/trivy:0.58.2`, scan input saved image tar. Vulnerability DB was downloaded fresh on 2026-12-19 from `mirror.gcr.io/aquasec/trivy-db:2`; Trivy JSON metadata does not contain a separate DB timestamp field.
- Complete scan: `docs/reports/artifacts/a6-acceptance/trivy-bookworm-baseline.json` (schema 2, 823 KB).
- SBOM: `docs/reports/artifacts/a6-acceptance/sbom-bookworm-baseline.json` (CycloneDX 1.6, 163 components).
- Full findings: **255** (CRITICAL 2, HIGH 17, MEDIUM 123, LOW 102, UNKNOWN 11); 51 HIGH/CRITICAL rows but 15 unique CVEs. Python and Node.js package findings: 0.
- Fresh-scan gate (`--severity HIGH,CRITICAL --ignore-unfixed --exit-code 1`): exit 0, `Total: 0 (HIGH: 0, CRITICAL: 0)`.

## 2. Critical and High investigation (Bookworm baseline)

### 2.1 CRITICAL dispositions

| CVE | Package / installed | Fixed version | Debian/Trivy status | Evidence and disposition |
|---|---|---|---|---|
| CVE-2025-7458 | `libsqlite3-0` `3.40.1-2+deb12u2` | Debian 12: none in tracker at investigation; SQLite 3.42.0; Debian 13: `3.46.1-7+deb13u2` per Debian tracker | affected | Integer overflow in `sqlite3KeyInfoFromExprList` requires arbitrary SQL. Image contains `/usr/lib/x86_64-linux-gnu/libsqlite3.so.0.8.6`; Python `sqlite3` reports SQLite `3.40.1`. Production Django uses PostgreSQL only (`config.settings.production` has no SQLite fallback). **Disposition:** fixed by base switch to Debian 13 (`libsqlite3-0 3.46.1-7+deb13u2`); finding is absent from the final Trixie scan. Tracked as applicable to the old base, not a false positive. |
| CVE-2023-45853 | `zlib1g` `1:1.2.13.dfsg-1+deb12u1` | none for Bookworm zlib; separate `minizip` source is fixed `1.1-8+deb12u1` | will_not_fix / Debian tracker `<ignored>` for Bookworm zlib source (`contrib/minizip not built and src:zlib not producing binary packages`) | Upstream describes MiniZip (`zipOpenNewFileInZip4_6`) and states MiniZip is not a supported part of zlib. Image check: `grep -a -c zipOpenNewFileInZip /usr/lib/x86_64-linux-gnu/libz.so.1` returned **0**; Debian does not build contrib/minizip in Bookworm's zlib binary. **Disposition:** vulnerable MiniZip code is not present in the shipped binary; not applicable as built. Also absent in the final Debian 13 image (`zlib1g 1:1.3.dfsg+really1.3.1-1+deb13u1`, same binary symbol check returned 0). Not suppressed; removed by base-image change. Sources: Debian Security Tracker CVE-2023-45853 and source-package zlib note; upstream CVE note. |

### 2.2 Bookworm HIGH findings (17 rows / 13 unique CVEs)

Trivy status for all Bookworm HIGH rows was `affected` or `fix_deferred`; no Bookworm fixed version was reported, so the fixable gate did not include them. Unique CVEs: `CVE-2025-69720` (ncurses packages), `CVE-2026-11822`, `CVE-2026-11824`, `CVE-2026-119373`, `CVE-2026-119379`, `CVE-2026-119586`, `CVE-2026-154739`, `CVE-2026-154740` (libsqlite3-0), `CVE-2026-16742` (libsystemd0/libudev1), `CVE-2026-41992` (gzip), `CVE-2026-54369` (libacl1), `CVE-2026-91094` (dpkg), `CVE-2026-9538` (perl-base). `CVE-2026-76642`, `CVE-2026-78408`, `CVE-2026-78409`, `CVE-2026-78410` (util-linux family) seen in Debian 13 were not present as HIGH rows in the Bookworm image scan. All rows are retained in the JSON artifact; none were suppressed.

## 3. Modern base image evaluation and decision

Candidate: official Python `3.14.11-slim-trixie` (Debian 13 "Trixie") with `node:24-trixie-slim` for the assets stage. Docker Hub metadata (2026-12-19) reports the official tag exists with index digest `sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76`. Debian 13 full support runs to 2028-08-09, LTS to 2030-06-30.

### Evaluation build and fresh scan

- Candidate image without digest pin (`aip-a6-trixie:eval`) built successfully; ID `sha256:437f7af22979342b5b0039d3790a26154d95fdf323635378904c6c9d1845ff26`, size `492,824,134` bytes.
- Fresh scan: Debian 13.8, **202 total** (CRITICAL 0, HIGH 51 rows / 15 unique CVEs, MEDIUM 72, LOW 68, UNKNOWN 11); 0 Python and 0 Node.js findings. Fixable HIGH/CRITICAL gate exit 0.
- Compared with Bookworm: both CRITICAL findings are gone (`CVE-2025-7458` fixed by SQLite 3.46.1; `CVE-2023-45853` no longer flagged), and total findings fall from 255 to 202. HIGH rows rise from 17 to 51 because four trivy-reported util-linux CVEs affect multiple packages on Trixie and six SQLite HIGH CVEs remain without a Debian 13 fixed version; unique HIGH CVEs remain 15 in both images.
- **Decision:** switch `Dockerfile.production` to Debian 13 Trixie with pinned digests, because it removes both CRITICAL findings, keeps the image small, and uses the newer security-maintained base. This is not a vulnerability-free claim: 15 unique HIGH CVEs remain unfixed in Debian 13 at scan time.

### Final pinned production image

- `Dockerfile.production` now uses:
  - `node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6`
  - `python:3.14.11-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76`
  - `ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9`
- Rebuilt image: `aip-a6-acceptance:final-trixie`, ID `sha256:d71e3f5808aa72126cbb7202c0220e0cee4ca334bbb2d3a03a33a1a56c4cebd3`, size `496,230,970` bytes.
- Runtime facts: `/etc/debian_version` = `13.8`; Python 3.14.11; `libsqlite3-0 3.46.1-7+deb13u2`; Python `sqlite3.sqlite_version` = `3.46.1`; `zlib1g 1:1.3.dfsg+really1.3.1-1+deb13u1`; MiniZip symbol check in `libz.so.1` = 0. Runs as non-root `appuser` UID 10001 via Gunicorn.
- Final fresh scan (`trivy-final.json`, scan time 2026-12-19T14:57Z): **202 total** (CRITICAL 0, HIGH 51, MEDIUM 72, LOW 68, UNKNOWN 11); 0 Python/Node.js findings; gate exit 0 with `Total: 0 (HIGH: 0, CRITICAL: 0)` unfixed-only.
- Artifacts: `docs/reports/artifacts/a6-acceptance/trivy-trixie-final.json` and `docs/reports/artifacts/a6-acceptance/sbom-trixie-final.json` (CycloneDX 1.6, 153 components).

## 4. Remaining HIGH findings in the final Debian 13 image (unresolved residual)

All 15 unique CVEs are unfixed by Debian 13 at scan time (`FixedVersion` empty; status `affected` except `CVE-2026-9538` = `fix_deferred`). None were suppressed or ignored in the report; the CI gate ignores only findings without a fixed version, matching the A5 gate.

| CVE | Affected packages / installed | Trivy status | Applicability and reachability evidence |
|---|---|---|---|
| CVE-2025-69720 | libncursesw6, libtinfo6, ncurses-base, ncurses-bin `6.5+20250216-2` | affected | Terminal library present as base dependency; runtime is headless Gunicorn with no interactive terminal or untrusted terminfo input. Unresolved. |
| CVE-2026-119373 | libsqlite3-0 `3.46.1-7+deb13u2` | affected | FTS5 heap overflow. SQLite library present and importable via Python; production Django uses PostgreSQL only and never calls SQLite/FTS5. Unresolved. |
| CVE-2026-119374 | libsqlite3-0 `3.46.1-7+deb13u2` | affected | Corrupted FTS5 index arbitrary code execution. Same reachability as above: no SQLite use in application runtime. Unresolved. |
| CVE-2026-119379 | libsqlite3-0 `3.46.1-7+deb13u2` | affected | Crafted session changesets. Same: SQLite session extension not used. Unresolved. |
| CVE-2026-119586 | libsqlite3-0 `3.46.1-7+deb13u2` | affected | `.recover` command arbitrary command execution; CLI/shell not used in server image. Unresolved. |
| CVE-2026-154739 | libsqlite3-0 `3.46.1-7+deb13u2` | affected | FTS5 NEAR query heap overflow. No application SQLite use. Unresolved. |
| CVE-2026-154740 | libsqlite3-0 `3.46.1-7+deb13u2` | affected | FTS5 heap overflow. No application SQLite use. Unresolved. |
| CVE-2026-16742 | libsystemd0, libudev1 `257.13-1~deb13u1` | affected | systemd-homed signature verification issue; `systemd-homed` daemon is not installed or run in this container; libraries are transitive base packages. Unresolved. |
| CVE-2026-54369 | libacl1 `2.3.2-2+b1` | affected | Symlink traversal in libacl functions; application does not call libacl APIs; only transitive base tooling. Unresolved. |
| CVE-2026-76642 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux `2.41.5-0+deb13u1` family | affected | Privileged mount helper X-mount post-hooks; container runs as UID 10001 without mount privileges or external mount helpers. Unresolved. |
| CVE-2026-78408 | same util-linux package family | affected | `nsenter --join-cgroup` root cgroup migration; no namespaces/cgroup privilege in container runtime path. Unresolved. |
| CVE-2026-78409 | same util-linux package family | affected | X-mount.subdir symlink escape; no mount helper path in app. Unresolved. |
| CVE-2026-78410 | same util-linux package family | affected | Restricted bind mount source pinning; no mount privileges in app. Unresolved. |
| CVE-2026-91094 | dpkg `1.22.22` | affected | Symlink traversal in quilt packages; dpkg is a build/package-management tool, not invoked by runtime process. Unresolved. |
| CVE-2026-9538 | perl-base `5.40.1-6+deb13u1` | fix_deferred | Perl Archive::Tar denial of service; Perl not invoked by Django/Gunicorn runtime. Unresolved. |

References: Trivy JSON entries include AVD links `https://avd.aquasec.com/nvd/cve-<id>` for each CVE; Debian tracker URLs for the two critical CVEs: `https://security-tracker.debian.org/tracker/CVE-2025-7458`, `https://security-tracker.debian.org/tracker/CVE-2023-45853`, `https://security-tracker.debian.org/tracker/source-package/sqlite3`, `https://security-tracker.debian.org/tracker/source-package/zlib`, Debian release page `https://www.debian.org/releases/trixie`.

## 5. Local verification and residual risk

- Reproduced fresh scans locally with Trivy 0.58.2; no Docker prune or Smart Business container action was done. Disposable PostgreSQL and Redis containers were used only for acceptance verification.
- Full image boot smoke was not run locally because production settings need deployment secrets and an external database service; CI builds and scans the same pinned `Dockerfile.production`. Remote CI run `50504031445` on commit `d42527d` passed all 4 jobs, including Container build, vulnerability scan, and SBOM (GitHub Actions API conclusions; raw log download requires repository auth).
- Residual risk: 15 unique unfixed HIGH CVEs remain in the Debian 13 base. No "clean" or vulnerability-free claim is made. Public production remains not approved until the owner accepts these residuals and CI confirms the pinned image.
