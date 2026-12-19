# AIP Disk Cleanup Report

**Date:** 2026-12-19
**Project:** `D:/GitHub Desktop/aquatic-intelligence-platform`
**Branch at time of cleanup:** `phase/a6-intelligence-2026-12-19` (base `7ce3586`, A6 stash applied)

## 1. Scope and authorization

The owner authorized removal of obsolete, disposable files and Docker resources belonging **only** to the Aquatic Intelligence Platform (AIP). Global cleanup, Docker daemon restarts, and any action affecting Smart Business containers were explicitly prohibited. No global Docker prune command was run.

## 2. Docker inventory (blocked)

Docker engine access failed before any inventory or deletion:

```
error during connect: Get "http://%2F%2F.%2Fpipe%2Fdocker_engine/v1.24/version":
open //./pipe/docker_engine: The system cannot find the file specified.
```

Commands attempted: `docker version`, `docker ps -a`, `docker images`, `docker volume ls`, `docker network ls`, all failed with the same pipe error (the earlier HTTP 500 engine failure had progressed to an unreachable engine pipe). Per the owner's rules, the Docker engine / Docker Desktop was **not** restarted, no other project's containers were touched, and no daemon-based cleanup was attempted.

- Docker disk usage before: **not measurable** (engine unreachable).
- Docker disk usage after: **not measurable** (engine unreachable).
- Docker containers/images/volumes/networks deleted: **none** (all blocked by engine unavailability; no ownership evidence could be collected).
- Items deliberately preserved: every Docker resource, including `aip_a5_staging-*` containers and any shared base images/cache, because ownership/usage could not be verified and any restart risked Smart Business containers.

## 3. Filesystem cleanup (completed)

Measured with `du -sb tmp` before and after (Windows Git Bash). Target directory `tmp/` is gitignored and contains only AIP-generated scratch artifacts from A1–A5 verification runs.

- Before: `tmp/` = **565,004,896 bytes (~538.9 MiB)**.
- After: `tmp/` = **10,838 bytes (~10.6 KiB)**.
- Reclaimed: **564,994,058 bytes (~538.8 MiB)** plus `.mypy_cache` (~14 MiB) and 42 `__pycache__` directories.

### Deleted files (exact paths, all under repo `tmp/` or caches)

| Path | Size | Why safe to remove |
|---|---:|---|
| `tmp/aip-a5-image.tar` | 515 MiB | Local `docker save` export of the A5 image. The image was already rescanned remotely by CI; only the scan JSON/SBOM evidence under `docs/reports/artifacts/a5-closure/` is referenced by reports. No script or doc references the tar as an input. |
| `tmp/browser-artifact.zip` | 7.6 MiB | Downloaded CI browser artifact; final evidence already stored in `docs/reports/artifacts/`. |
| `tmp/mfa-artifact.zip`, `tmp/container-artifact.zip`, `tmp/ci2-container.zip` | ~0.7 MiB | Downloaded CI artifacts/extractions, superseded by committed evidence. |
| `tmp/ci-artifacts/`, `tmp/ci2-container/`, `tmp/pyyaml/` | ~11.9 MiB | Extracted copies of CI artifacts / vendored wheel scratch; only paths appear inside evidence JSON strings, not required at runtime. |
| `tmp/*.log`, `tmp/*.txt`, `tmp/mfa-job.html`, `tmp/checkruns.json`, `tmp/ci-jobs.json`, `tmp/readyz.json` | ~6 MiB total | Temporary logs and CI metadata from A1–A5 runs; results are recorded in committed reports/evidence. |
| `tmp/update_a5_reports.py`, `tmp/update_docs.py` | ~28 KiB | One-off throwaway scripts used during A5 report editing. |
| `.mypy_cache/` | 14 MiB | Regenerable type-check cache (gitignored). |
| `apps/**/__pycache__`, `config/**/__pycache__`, `tests/**/__pycache__` (42 dirs) | small | Regenerable bytecode caches (gitignored). |

### Deliberately preserved under `tmp/`

- `tmp/staging.env` — local staging secrets (not deleted as a cleanup shortcut).
- `tmp/a5-drill.override.yaml` — isolated staging compose override used for A5 outage drills.
- `tmp/a5_seed_staging.py`, `tmp/run_a5_browser.sh`, `tmp/inspect_browser.mjs` — reusable isolated-staging/drill helper scripts.
- `tmp/a3-e2e-seed.json`, `tmp/a4-e2e-seed.json` — seed outputs referenced by local browser scripts.
- `tmp/ci3-run-id.txt` — small note file.

### Deliberately preserved elsewhere

- `.git/`, source code, migrations, tests, docs, reports, CI evidence under `docs/reports/artifacts/`, A6 files, A6 stash `fc1586cb...`, `.venv/`, `node_modules/`, `.env`, media (`mediafiles/` ~1.8 MiB), `static/dist/`.

## 4. Final state

- Final project `tmp/` size: **10,838 bytes**.
- Final Docker usage: **not measurable (engine unreachable)** — recorded as an external blocker.
- No files outside the project directory were modified.
- No Smart Business file, container, volume, or network was touched.
