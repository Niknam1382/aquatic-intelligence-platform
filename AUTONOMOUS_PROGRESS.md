# Autonomous Progress

## Current checkpoint — A6 intelligence layer complete and remote CI green

- **Phase:** A6 Intelligence Layer complete (species, knowledge, compatibility, aquariums, AI gateway/RAG/conversations, SEO growth/GSC/learning assistant).
- **Branch:** `phase/a6-intelligence-2026-12-19`
- **Verified source HEAD:** `d076e6eeca5bb97062fa3f9e19cd980e76fa6394` (pushed).
- **Final documentation commit:** `5fb1235bd053bafe7d11979d79fe71f1d0b9374d` (pushed).
- **A6 commits on branch:**
  - `b2ca1df` feat(a6): integrate intelligence layer modules, wiring, migrations and tests (94 files, +12,529)
  - `add5db6` fix(a6): use AuditEvent model in A6 tests
  - `d076e6e` fix(a6): allow owner-scoped RAG sources and fix test and CI fixtures
  - `5fb1235` docs(a6): add intelligence reports, disk cleanup report and updated architecture docs
- **Remote CI verified:**
  - Run `50490174269` on `d076e6e`: **all 4 jobs success** — Pytest `220 passed in 100.18s`, A6 browser 6 steps / 36 viewport cases / 0 failures, axe a11y 10 paths passed (`browserVersion 160.0.8195.19`), Trivy fixable HIGH/CRITICAL gate `Total: 0`, MFA browser passed.
  - Run `50491177470` on `5fb1235`: **all 4 jobs success** (quality, catalog browser, MFA browser, container security).
- **A5 verified baseline:** branch `phase/a5-final-closure-2026-12-19`, tip `7ce3586a40ea7b4461e06b24637c912f39784292`, remote CI run `50420035898` all 4 jobs success.
- **A6 preservation stash:** `fc1586cb5fcf3333855edc12363fa05244d18cb3` — verified every stash untracked file exists in branch HEAD, tracked changes committed (`apps/l2/catalog/queries.py`, `services.py`; package files identical to A5), source CI green; stash **dropped**. `git stash list` is empty.
- **Working tree:** clean except gitignored scratch after final progress commit.

## Disk cleanup (2026-12-19)

- Docker engine unreachable (named pipe `//./pipe/docker_engine` missing; earlier HTTP 500). Docker inventory/pruning blocked; Docker engine **not restarted** (Smart Business containers untouched). Docker resources deleted: none.
- Filesystem cleanup completed in project `tmp/`: before `565,004,896` bytes (~538.9 MiB), after `10,838` bytes (~10.6 KiB) — reclaimed ~538.8 MiB of disposable A5 artifacts (image tar, CI zip/extractions, temp logs, throwaway scripts), plus `.mypy_cache` (~14 MiB) and 42 `__pycache__` dirs. Preserved `tmp/staging.env`, drill override/scripts, seed JSONs.
- Report: `docs/reports/AIP_DISK_CLEANUP_REPORT.md`.

## A6 implementation summary

- Wiring: `apps/l0/core/search.py` (Persian/English normalization), `apps/l0/core/crypto.py` (Fernet secret encryption using `AIP_AI_ENCRYPTION_KEY` with `AIP_MFA_ENCRYPTION_KEY` fallback), `apps/l3/assistant/__init__.py` + `apps.py` (registers outbox handlers), six apps in `INSTALLED_APPS`, capabilities + roles, `FOUNDATION_APPS`, settings gates (defaults off), URLs, Celery autodiscover + Beat schedules, import-linter contracts (19 kept, 0 broken).
- Migrations: initial migrations for species, knowledge, compatibility, aquariums, assistant, seo; PostgreSQL append-only triggers for `knowledge_articlerevision` and `compatibility_evaluation`; GIN full-text indexes for knowledge translation search and assistant chunks.
- Management views/templates added for species and knowledge (`/fa/manage/species/`, `/fa/manage/knowledge/`).
- A6 tests: `tests/test_a6_intelligence.py` (25 tests covering species, knowledge, compatibility, aquariums, AI gateway/claims/RAG/injection, SEO/GSC, capabilities, HTTP views).
- A6 browser: `tools/seed_a6_e2e.py`, `tools/a6_browser_check.mjs`; CI catalog-browser job runs A6 workflow and extends axe paths.

## Local check results (exact)

- `compileall apps config`: pass.
- Django check (`config.settings.test`): no issues.
- Production deploy check (`config.settings.production`, MFA enforced): no issues.
- Migration drift (`makemigrations --check --dry-run`): no changes.
- Ruff: All checks passed (incl. `tests/test_a6_intelligence.py`, `tools/seed_a6_e2e.py`).
- MyPy: Success, no issues in 230 source files.
- Import-linter: 19 kept, 0 broken.
- Frontend validation: passed (61 templates, CSS/JS bundles).
- Secret scan: passed (423 files).
- Docs validators A0.2/A0.4/A0.5: pass.
- Local Pytest: **not runnable** — Docker engine unreachable so PostgreSQL container is inaccessible. Remote CI is the test path.

## Remote CI

- Run `50488627648` on `b2ca1df`: Container security success; quality failed (wrong AuditLog import in new test); browser jobs cancelled by next push.
- Run `50488875945` on `add5db6`: Container security success; quality failed 4 tests (trigger row test, valid claim expectation, RAG private workflow sources, GSC refresh_token arg); catalog browser failed 2 A6 checks (overlapping species ranges gave "compatible"; fake AI adapter not enabled / chunks not indexed in browser env); MFA browser failed at background runserver cleanup.
- Fixes in `d076e6e`: added `aquarium`/`order` sources to owner-scoped workflows, fixed tests, disjoint species temperatures + direct RAG indexing in seed, `AIP_AI_FAKE_ADAPTER_ENABLED=true` for browser job, explicit `pkill` stop-web-server steps in both browser jobs.
- Run `50490174269` on `d076e6e`: **all 4 jobs success** (see verified results above).
- Run `50491177470` on `5fb1235`: **all 4 jobs success**.

## Blockers / residual limitations

- Docker engine is reachable again after the A6 implementation checkpoint; local disposable PostgreSQL/Redis and Trivy scans were run for the final acceptance continuation below. No Docker restart/prune or Smart Business container action was done. A5 staging containers remain untouched.
- Container remediation: production base moved to pinned Debian 13 Trixie; both A5 CRITICAL findings removed. 15 unique HIGH CVEs remain unfixed by Debian 13 at scan time and are disclosed in `docs/reports/A6_CONTAINER_SECURITY_REMEDIATION_REPORT.md`; public production remains not approved.
- Scientific review (ODD-09), AI retention (ODD-10), live AI/GSC providers, and all commerce/payment gates remain disabled by default.
- Public production remains not approved.

## A6 final acceptance continuation (2026-12-19)

- **Checkpoint tag:** `checkpoint/a6-pre-acceptance-08a40fa` at `08a40fa0d614066a233e2c84e05bb490482e5d77` (pushed before edits).
- **Container security:** rebuilt Bookworm baseline (255 findings: 2 CRITICAL, 17 HIGH rows); evaluated and switched `Dockerfile.production` to pinned Debian 13 Trixie (`node:24-trixie-slim`, `python:3.14.11-slim-trixie`, `uv:0.13.17` with digests). Final image `aip-a6-acceptance:final-trixie` ID `sha256:d71e3f5808aa72126cbb7202c0220e0cee4ca334bbb2d3a03a33a1a56c4cebd3`, size 496,230,970 bytes; final fresh Trivy 0.58.2 scan 202 total, 0 CRITICAL, 51 HIGH rows / 15 unique unfixed CVEs, 0 Python/Node findings; fixable gate exit 0. Evidence: `docs/reports/artifacts/a6-acceptance/`; report: `docs/reports/A6_CONTAINER_SECURITY_REMEDIATION_REPORT.md`.
- **Search quality:** added normalized `search_text` migrations (catalog 0002, species 0002), AND-first/OR fallback prefix queries, `@@` match filtering (fixed `ts_rank` epsilon bug returning all products for no-match queries), and benchmark corpus `tools/search_quality_corpus.json` + script + `tests/test_search_quality.py`. Fresh benchmark: 23 queries, all overall/surface/language precision@5, recall@5, MRR@5, nDCG@5 = 1.000. Report: `docs/reports/A6_SEARCH_QUALITY_BENCHMARK_REPORT.md`.
- **Browser E2E:** expanded `tools/a6_browser_check.mjs` to 12 workflow steps (owner login, species and knowledge management lifecycles, aquarium owner workflow, growth audit/approval/learning, AI configuration) with 36 viewport cases. Local run on final code: `passed: true`, failures/errors empty. Fixed aquarium detail template 500 for `measure_parameter` recommendations. Local axe a11y 10 paths / 20 cases passed. Evidence: `docs/reports/artifacts/a6-acceptance/{browser-results-a6,a11y-results}.json`; report: `docs/reports/A6_BROWSER_AND_E2E_REPORT.md`.
- **Local checks:** full pytest passed (222 tests) on disposable PostgreSQL 18.7 + Redis 8.2.13; compileall, Django check, production deploy check, migration drift, Ruff, MyPy (232 files), import-linter, frontend validation (61 templates), secret scan (429 files), docs validators A0.2/A0.4/A0.5/A4 all passed on final code.
- **Continuation commit:** `d42527d5179be28f79232b032d8e51a9df60df45` (pushed).
- **Remote CI for continuation:** run `50504031445` on `d42527d` — **all 4 jobs success** (Foundation quality checks; Container build, vulnerability scan, and SBOM; Catalog browser workflow; MFA and operations browser workflow). Exact CLI logs require repository auth, so the run result was verified from the GitHub Actions API job conclusions; local checks on the same tree gave 222 tests passed, 12 browser steps/36 viewport cases, 20 a11y cases, and final Trixie scan 0 CRITICAL / 15 unique unfixed HIGH CVEs.

## Next exact actions

- A6 scope is complete; A7 and Priority C were not started.
- Remaining external blockers are owner/provider decisions (ODD-09/10 and all commerce/payment ODDs), acceptance of residual unfixed Debian 13 HIGH CVEs, and owner production approval. Public production is not approved.
