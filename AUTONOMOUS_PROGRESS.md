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

## A6 final acceptance addendum — in progress (2026-12-19)

- **Branch / HEAD:** `phase/a6-intelligence-2026-12-19` at `ccc890a1712ad4260c631cb72ecb1fab34e953fa` (synced with `origin/phase/a6-intelligence-2026-12-19`). All addendum changes below are **uncommitted**; nothing pushed yet.
- **Completed and verified locally:**
  - MFA gate extended to `/fa/manage/`, `/en/manage/`, `/fa/growth/`, `/en/growth/` (`apps/l1/identity/middleware.py`, `tests/test_mfa.py`).
  - GSC sync rejects expired tokens and records failed run (`apps/l3/seo/services.py`, `tests/test_a6_intelligence.py`).
  - Fake AI gateway single-citation fallback fixed and retrieved excerpts included in prompts (`apps/l3/assistant/gateway.py`, `tests/test_a6_intelligence.py`).
  - Approved SEO suggestion now applies to published knowledge articles through `knowledge.services.update_article_seo_metadata` (`apps/l2/knowledge/services.py`, `apps/l3/seo/services.py`, test added).
  - Search benchmark v2: `tools/search_quality_corpus_v2.json` (108 queries), `tools/search_quality_benchmark.py`; V1 rerun preserved in `tmp/a6-scan/search-benchmark-v1-rerun.json`, V2 result in `tmp/a6-scan/search-benchmark-v2.json`: P@5 0.9500, R@5 0.9594, MRR 0.9663, nDCG 0.9600, no-result 13/14, mean 11.065 ms, p95 21.888 ms.
  - Expanded browser E2E (`tools/a6_browser_check.mjs`, `tools/seed_a6_e2e.py`, `tools/a6_e2e_helper.py`): local run passed 30 workflow steps, 36 viewport cases, 0 failures (`tmp/a6-scan/browser-out/results-a6.json`).
  - CI browser env updated: `AIP_GSC_ADAPTER=fake`, `AIP_AI_ALLOWED_HOSTS=ai.example.test` (`.github/workflows/ci.yml`).
  - Targeted pytest: `tests/test_a6_intelligence.py` + `tests/test_mfa.py` passed (33 tests) on disposable PostgreSQL.
- **Working tree:** 11 modified tracked files + 2 new tool files (`tools/a6_e2e_helper.py`, `tools/search_quality_corpus_v2.json`); no reports or commits yet for addendum.
- **Remaining:** expanded `tools/a11y_check.mjs` and full accessibility run; expanded MFA browser run; CVE inventory/report; benchmark validation report; E2E coverage matrix; full regression; final image rebuild/rescan/SBOM; reports; progress; commit/push/remote CI.
- **Next exact action:** complete `tools/a11y_check.mjs` and run it against isolated PostgreSQL + seeded browser data.

## Next exact actions

- A6 scope is complete; A7 and Priority C were not started.
- Remaining external blockers are owner/provider decisions (ODD-09/10 and all commerce/payment ODDs), acceptance of residual unfixed Debian 13 HIGH CVEs, and owner production approval. Public production is not approved.

## A6 final acceptance addendum — final verification checkpoint (2026-12-19)

- **Branch:** `phase/a6-intelligence-2026-12-19`. **Pushed commits:** `392939895a1776f026921db2fb311f959c73a5dc` (fix: MFA/SEO/RAG/chat a11y) and `988d0904155aa7265ffceca0bf10c267e36f4760` (test/tools: E2E/MFA/a11y/benchmark/CVE inventory); documentation/evidence commit follows on the same branch.
- **Accessibility:** expanded `tools/a11y_check.mjs` run passed: 261 matrix cases (18 public + 11 admin paths × 9 widths 320,360,375,390,430,768,1024,1280,1440), 271 axe runs, 116 screenshots, 72 keyboard, 4 menu, 4 dialog, 2 form-error, 4 reduced-motion, conversation/compatibility/aquarium/knowledge/growth scenarios; 0 serious/critical axe violations, 0 overflow, 0 unlabeled, 0 clipping, all 261 status 200. Fixed serious `target-size`, `link-in-text-block`, and `listitem` defects (assistant `messages` context collision with Django flash messages); added regression test. Evidence: `docs/reports/artifacts/a6-acceptance/a11y-results-a6-final.json`; report: `docs/reports/A6_FINAL_ACCESSIBILITY_MFA_REPORT.md`.
- **MFA browser:** passed 21 steps, 12 viewport cases, 0 failures on isolated `aip_mfa` DB with `AIP_MFA_ENFORCED=true`; no secrets in artifacts. Evidence: `mfa-results-a6-final.json`.
- **Search V2 validated:** 108 queries (catalog 32, knowledge 32, species 12, RAG 32; en 41, fa 40, mixed 27; 94 positive, 14 no-result; 71 tuning, 37 held-out); P@5 0.9500, R@5 0.9594, MRR@5 0.9663, nDCG@5 0.9600, no-result 13/14, mean 11.065 ms, p95 21.888 ms; V1 rerun P@5 0.9565/R@5/MRR/nDCG 1.0. Limitations documented (catalog OR fallback no-result failure, accessories ranked above shrimp, misspellings, partial multi-term coverage). Evidence: `search-benchmark-v2-final.json`, `search-benchmark-v1-rerun.json`; report: `A6_SEARCH_BENCHMARK_FINAL_VALIDATION.md`.
- **E2E matrix:** `A6_FINAL_E2E_COVERAGE_MATRIX.md`; browser 30 steps/36 viewport cases/0 failures rerun on final runtime tree after a11y source fixes (`browser-results-a6-final.json`); flow-by-flow levels (browser vs Django/API vs service/unit vs blocked) documented.
- **CVE inventory:** final local image rebuilt after runtime changes: `sha256:51c38a12edbd860d8a57198c48eecb1f9496f09587e9f9dd58c2815a343d1e44`, 496,566,786 bytes, Debian 13.8, Trivy 0.58.2, DB updated `2026-12-19T13:11:26Z`, scan `2026-12-19T19:08:31Z`: 202 rows, 0 CRITICAL, 51 HIGH rows / 15 unique unfixed HIGH CVEs, 0 Python/Node; SBOM 153 components. Historical `CVE-2025-7458` and `CVE-2023-45853` fixed/not flagged; all 15 HIGH unresolved/applicable; public production remains blocked. Evidence: `trivy-trixie-final-rebuilt.json`, `sbom-trixie-final-rebuilt.json`, `cve-inventory-final.json`, `cve-tracker/`; report: `A6_FINAL_CVE_DISPOSITION_REPORT.md`.
- **Full local regression (final tree):** pytest **224 passed in 286.46s, 0 skipped** on real PostgreSQL 18.7 + Redis 8.2.13 with `config.settings.test`; Ruff pass; MyPy 232 files pass; import-linter 19/0; Django check pass; production deploy check pass; migration drift no changes; frontend validate pass (61 templates); `npm run build:css` pass; compile messages pass; secret scan pass (432 files); pip-audit no known vulnerabilities; npm audit 0; docs A0.2/A0.4/A0.5/A4 pass.
- **Remote CI for code/tools tip `988d090`:** run `50531269177` (`https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50531269177`): Foundation quality, Container security, and MFA jobs completed success; Catalog browser workflow still in progress at this checkpoint; status verified via public GitHub API.
- **Remaining:** finish catalog browser CI check on `988d090`; commit/push docs/evidence commit (master addendum in `docs/reports/MASTER_A6_FINAL_ACCEPTANCE_ADDENDUM.md`), verify its remote CI on exact pushed SHA; no A7, no main merge, no public deployment.
- **Next exact action:** verify catalog browser job for run `50531269177`, then commit documentation/evidence, push, verify final tip CI.
- **CI failure/fix on `988d090`:** run `50531269177` failed in Catalog browser workflow at `Run A6 intelligence browser workflow`; the other 3 jobs succeeded. Root cause: browser job env lacked `AIP_AI_ENCRYPTION_KEY`/`AIP_MFA_ENCRYPTION_KEY` needed by secret encryption paths exercised in the expanded workflow. Added both public CI-only test keys to `.github/workflows/ci.yml` browser env; reproduced CI-equivalent local run with fresh `aip_ci_browser` DB passed 30 steps / 36 viewport cases / 0 failures (`tmp/a6-scan/ci-like-out/results-a6.json`). Documentation/evidence commit follows and its exact-SHA CI run must pass before mission completion.
- **Remote CI verified on `ac5ec39f3b13c53e67847adabb3f1c8d3ff9552c`:** run `50534287324` (`https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50534287324`) — **all 4 jobs success**: Foundation quality checks; Container build, vulnerability scan, and SBOM; Catalog browser workflow (including A6 browser and full 261-case/271-axe accessibility matrix); MFA and operations browser workflow. Earlier run `50532606591` on `96a828c` had a transient a11y failure not reproducible locally with full CI-equivalent seed data; `ac5ec39` added failure annotations and the next run passed with identical app/a11y code. A documentation-only follow-up records this run; public production remains blocked by 15 unfixed Debian 13 HIGH CVEs and open owner decisions. No A7 started, no merge to main, no public deployment.

## A7 Business OS — checkpoint 2026-12-20 (implementation, tests, pre-push)

- **Branch / HEAD:** `phase/a7-business-os-2026-12-20`, base `95ab3d461b85ed19d0806776750204179422ebdb`; A7 work uncommitted at checkpoint.
- **Completed modules:** livestock, breeding, support, accounting (incl. `0002_ledger_triggers`, handlers, tasks, command, views/templates), reporting (services/views/URLs/7 templates/fixed handlers/CSV injection guard), private_ledger foundation (router/middleware/views/URLs/2 templates, no business models), identity capabilities/roles, settings/test/production gates and private alias/router, Celery schedule, URL wiring, 9 new import-linter contracts, migration `0001_initial` for livestock/breeding/support/accounting/reporting.
- **Dependency audit:** no `shipping` module/ShipmentItem, so DOA `shipment_item_ref` is rejected with ConflictError; no `customers` module, support uses identity user UUID. Accounting handlers consume real events; reporting registers receipts for real events without another consumer; placeholder `REPORTING_EVENTS` constant removed.
- **Disposable infrastructure:** containers `aip_a7_pg` (PostgreSQL 18.7, 127.0.0.1:12448) and `aip_a7_redis` (127.0.0.1:12449); existing owner/A5 containers untouched. `manage.py migrate` applied cleanly incl. 12 accounting triggers.
- **Executed checks:** compileall pass; Django `check` pass; `makemigrations --check --dry-run` no changes; `pytest tests/test_a7_business_os.py` 20 passed; full `pytest` 1 failed only in outdated `tests/test_identity.py::test_non_privileged_roles_have_no_foundation_capabilities` (support role now has support.* + reporting.view) — test updated to assert A7 least privilege; rerun pending. Ruff all pass; MyPy 296 files pass; import-linter 28 kept/0 broken; frontend validation pass (88 templates); secret scan pass (523 files); docs validators A0.2/A0.4/A0.5/A4 pass.
- **Reports written:** all nine `docs/reports/A7_*.md` (honest about gaps) plus `docs/operations/PRIVATE_LEDGER_BACKUP_BOUNDARY.md`; README, traceability, threat model updated.
- **Not done / residual gaps:** browser E2E (`tools/a7_browser_check.mjs`, seed) and accessibility/RTL/LTR viewport checks; true parallel-thread concurrency tests; N+1/query-count and export benchmarks; migration 0002 reverse/reapply drill; split-role private DB integration; pip-audit/npm audit; `.env.example` A7 vars; production deploy-check final run; commit, push, remote CI verification.
- **Open decisions preserved:** ODD-03, ODD-04, ODD-11, ODD-14, ODD-23, ODD-24, ODD-25, ODD-26, ODD-27. No A8, no main merge, no public deployment.
- **Next exact action:** rerun `tests/test_identity.py` and full regression, finalize reports addendum, commit and push branch, verify remote CI on exact pushed SHA, fix any CI failures.

## A7 Business OS — final verification checkpoint (2026-12-20)

- Full `pytest -q` on final tree: exit=0, 242 tests collected on disposable PostgreSQL 18.7 (`aip_a7_pg`, port 12448) + Redis (`aip_a7_redis`, port 12449). Initial full run failed only `tests/test_identity.py::test_non_privileged_roles_have_no_foundation_capabilities` because the support role now has A7 support/reporting-view capabilities; test updated to assert exact A7 least-privilege set and denied accounting/private/export caps. Rerun passed.
- `tests/test_a7_business_os.py`: 20 passed. `tests/test_identity.py` + A7 rerun: 30 passed.
- Ruff: All checks passed. MyPy: Success, no issues in 297 files. Import-linter: 28 kept, 0 broken. Django check: pass. Production deploy check (CI-equivalent env): pass. Migration drift: no changes. Frontend validation: pass (88 templates). Secret scan: pass (523 files). Docs validators A0.2/A0.4/A0.5/A4: pass. pip-audit: no known vulnerabilities. npm audit --omit=dev: 0 vulnerabilities.
- Master report addendum updated. Remaining gaps documented honestly in `docs/reports/MASTER_A7_FINAL_VERIFICATION_REPORT.md` and `A7_BROWSER_AND_E2E_ACCEPTANCE_REPORT.md` (no browser E2E/a11y run, no parallel concurrency test, no benchmark, no 0002 reverse drill, no split-role private DB integration).
- Next exact action: commit all A7 source, tests, templates and reports; push branch `phase/a7-business-os-2026-12-20`; verify remote GitHub Actions on exact pushed SHA.

## A7 Business OS — commit, push and remote CI verified (2026-12-20)

- **Commit:** `83f27270a9a8878b1742588baf40a44240f74b6c` — `feat(a7): add business OS modules, accounting ledger, reporting and private ledger isolation foundation` (117 files). Branch `phase/a7-business-os-2026-12-20` pushed to `origin` with upstream tracking.
- **Remote CI:** run `50562985728` on SHA `83f27270a9a8878b1742588baf40a44240f74b6c` — status `completed`, conclusion `success`; jobs: Foundation quality checks success, Container build/vulnerability scan/SBOM success, MFA and operations browser workflow success, Catalog browser workflow success. Verified from GitHub Actions API (`https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50562985728`).
- **Open gaps preserved honestly:** A7 browser E2E/a11y not implemented; parallel-thread concurrency, query/export benchmarks, migration 0002 reverse drill and split-role private DB integration not executed; ODD-03/04/11/14/23/24/25/26/27 remain open; no A8, no main merge, no public deployment.

## A7 Business OS — acceptance hardening closure (2026-12-20)

- **Branch / base:** `phase/a7-business-os-2026-12-20` on top of `20ea6c40d8eaa7d60e5c4cbff31e00355cfbfbb2`; hardening changes initially uncommitted at this checkpoint.
- **Implemented:** `tests/test_a7_concurrency.py` (3 true two-thread PostgreSQL tests), `tests/test_a7_private_isolation.py` (3 split-role DB/router/fail-closed tests), `tests/test_a7_performance.py` (3 query/export/bounded-memory tests writing `docs/reports/artifacts/a7-query-performance.json`), `tools/a7_migration_reverse_drill.py` (forward/6-step reverse/reapply + integrity probe writing `docs/reports/artifacts/a7-migration-reverse-drill.json`), `tools/seed_a7_e2e.py`, `tools/a7_browser_check.mjs`, `tools/a7_browser_db_setup.py`, `tools/a7_e2e_helper.py`; fixed `accounting.services.post_entry`/`reverse_entry` atomic wrapper; added supplier price input to livestock manage template; wired A7 migration drill + private browser DB + A7 seed/browser run/artifacts into `.github/workflows/ci.yml`.
- **Local browser result:** on disposable `aip_a7_e2e` + `aip_private_browser`/`aip_private_app` with Edge 159.0.4402.72 and axe-core 4.10.3: `passed: true`, 9 workflow steps, 40 viewport cases (375/390/768/1280; English LTR and Persian RTL for public passport and owner management pages), 8 axe runs with 0 serious violations, 0 failures, 0 page errors, 0 failed requests; 7 console errors all from deliberate 403/400 denial checks. Evidence: `docs/reports/artifacts/a7-browser-local/{results-a7.json,A7_BROWSER_REPORT.md}` (PNGs gitignored, uploaded in CI).
- **Local checks:** full `pytest -q` exit 0, 251 tests collected; compileall, Django check, migration drift, production deploy check (with `REDIS_URL`), Ruff, MyPy (295 files), import-linter (28 kept, 0 broken), secret scan (533 files), frontend validation (88 templates), docs validators A0.2/A0.4/A0.5/A4, pip-audit (no known vulnerabilities), npm audit full and `--omit=dev` (0 vulnerabilities) all passed. Migration drill `passed: true` (32 tables/12 triggers/11 functions -> 0 -> restored, `REVERSAL_OK`, drift 0).
- **Documents written:** `A7_BROWSER_E2E_ACCEPTANCE_REPORT.md`, `A7_POSTGRES_CONCURRENCY_REPORT.md`, `A7_PRIVATE_DATABASE_ISOLATION_REPORT.md`, `A7_MIGRATION_REVERSIBILITY_REPORT.md`, `A7_QUERY_AND_EXPORT_PERFORMANCE_REPORT.md`, `A7_FINAL_SECURITY_AND_DATA_INTEGRITY_AUDIT.md`, `MASTER_A7_ACCEPTANCE_CLOSURE_REPORT.md`; README, traceability, threat model, prior A7 reports and master report updated with supersession addenda.
- **Verdict:** `A7 IMPLEMENTED WITH EXPLICIT OWNER/RELEASE GATES` (ODD-03/04/11/14/23/24/25/26/27 and A6 residual CVE/production release approval remain open; no A8, no main merge, no deployment).
- **Remaining:** commit hardening files/tools/reports, push branch, verify remote CI on exact pushed SHA (quality drill + browser A7 job), then record SHA/run addendum and verify final docs commit CI.
- **Next exact action (future continuation):** create `tools/seed_a7_e2e.py` and `tools/a7_browser_check.mjs`, run RTL/LTR viewport and axe matrix, wire into CI; add parallel-thread concurrency and query benchmarks; run split-role private-ledger integration drill.

## A7 Business OS — remote CI verified and a11y favicon race fixed (2026-12-20)

- **Commits on `phase/a7-business-os-2026-12-20`:** `64f8150` fix(accounting) atomic posting/reversal; `a144f6a` concurrency/private-isolation/performance tests; `09da9a4` browser E2E workflow, migration drill, CI wiring; `3318bfc` acceptance reports and docs; `a63ac0d` reporting mobile overflow CSS fix; `41491e1` fix(a11y) settle network before route diagnostics.
- **Remote CI history:** run `50573786374` on `3318bfc` failed in the A7 browser step due to reporting dashboard horizontal overflow at 375/390 px (57/42 px) with long CI metric keys; fixed in `a63ac0d`. Run `50574787481` on `a63ac0d` passed quality, container security, MFA browser and the A7 browser step, but failed the A6 accessibility step on three 430 px cases reporting `/static/favicon.svg (net::ERR_ABORTED)` (`public:/en/compatibility/@430`, `public:/fa/assistant/@430`, `public:/en/assistant/@430`).
- **Root cause:** `static/favicon.svg` is committed, referenced in `templates/base.html`, and served as HTTP 200 `image/svg+xml` (249 bytes). The favicon failure was a navigation-lifecycle race in `tools/a11y_check.mjs`: rapid route iteration navigated away while the previous page's favicon request was still in flight, so Chromium aborted it and the harness attributed `net::ERR_ABORTED` to the next route. Local trace with 300 ms delayed favicon reproduced 53 aborts; with network-idle wait there were 0 aborts.
- **Fix (`41491e1`):** `tools/a11y_check.mjs` waits for `networkidle` after matrix/scenario navigations and `clickWait` form navigations; added `tests/test_infra.py::test_favicon_static_asset_is_referenced_and_served`. Failure policy unchanged (real HTTP/network failures still fail).
- **Local checks after fix:** focused favicon test passed; full `pytest -q` exit 0, 252 tests; local a11y run `passed: true`, `failures: []`, 261 matrix cases (9 viewports, 18 public + 11 admin paths), 271 axe runs, 72 keyboard checks, all interactive scenarios, Edge 159.0.4402.72, axe-core 4.10.3; Ruff on changed test passed.
- **Remote CI verified on exact pushed code-fix tip `41491e124c639fa6e269bf501ae33adba8172645` (`git ls-remote` matched local HEAD):** run `50639020327` (https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50639020327) completed `success`; jobs all `success`: Foundation quality checks (14:42:51Z–14:46:39Z), Catalog browser workflow (14:42:49Z–14:51:27Z), MFA and operations browser workflow (14:43:05Z–14:44:40Z), Container build, vulnerability scan, and SBOM (14:42:50Z–14:44:07Z).
- **Open gates preserved:** ODD-03/04/11/14/23/24/25/26/27, A6 residual Debian 13 CVEs and production release approval remain open; no A8, no main merge, no deployment, no live customer/animal/payment/financial data. Verdict remains `A7 IMPLEMENTED WITH EXPLICIT OWNER/RELEASE GATES`.
- **Documentation closure verified:** docs commit `79b1dce6dba5b28a87b78cfa48b974e29893dc8b` (`docs(a7): record verified CI and a11y favicon race closure`) pushed; run `50640733146` (https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50640733146) on exact tip `79b1dce` completed `success`, all four jobs `success`: Foundation quality checks (14:59:21Z–15:02:12Z), Catalog browser workflow (14:59:22Z–15:09:18Z), MFA and operations browser workflow (14:59:37Z–15:01:10Z), Container build, vulnerability scan, and SBOM (14:59:21Z–15:00:39Z).
- **Final documentation-only addendum commit:** records `79b1dce` and run `50640733146`; its own remote CI run is verified after push and reported in the final closure summary. Final branch HEAD is `phase/a7-business-os-2026-12-20`.

## A7.1 Post-Acceptance Hardening — checkpoint 1: Persian PDF export (2026-12-21)

- **Branch / base:** `phase/a7.1-post-acceptance-hardening-2026-12-20` created from verified remote A7 tip `dad75d3d7a530c3847752eaf6c805e7f717cb9b7`; A7 branch `phase/a7-business-os-2026-12-20` preserved unchanged.
- **Investigations:** A7 `export_pdf` used Helvetica Type1 and `ascii, replace`, so Persian/Arabic text, Persian digits and ZWNJ became `?`; no shaping, bidi or embedded Unicode font (documented A7 limitation). CSV/XLSX already preserved UTF-8.
- **Implemented:** `apps/l4/reporting/exports.py` PDF export now uses ReportLab `5.1.3` (`invariant=1`, PDF 1.4, uncompressed deterministic output), embedded `Vazirmatn-Regular.ttf` (OFL license bundled at `apps/l4/reporting/fonts/OFL.txt`), `arabic-reshaper` `3.1.0` shaping and `python-bidi` `0.6.12` bidi; paragraph direction from first strong character (Persian RTL right-aligned, key-value LTR left-aligned); fit-to-width truncation with `...`; 2,000-line cap, 48 lines/page, `Page X of Y` footer; fail-closed if font missing. Added `reportlab==5.1.3`, `arabic-reshaper==3.1.0`, `python-bidi==0.6.12` runtime deps and `pypdf==7.4.2` dev dep; regenerated `uv.lock`.
- **Tests:** new `tests/test_a7_1_persian_pdf_export.py` (5 passed): bundled font/license, valid PDF with embedded `FontFile2`/`ToUnicode`, pypdf NFKC extraction recovers Persian title and rows with no `?`, deterministic bytes, special characters, 5,000-row bound (42 pages) and truncation, CSV/XLSX Persian preservation. `tests/test_a7_performance.py` PDF assertions updated to check extracted text and embedded font. Related tests (`test_a7_business_os.py`, `test_a7_performance.py`, new file): 26 passed.
- **Full local checks (A7.1):** full `pytest` exit 0 (257 tests collected); Ruff pass; MyPy success (295 files); import-linter 28 kept/0 broken; docs validators A0.2/A0.4/A0.5/A4 exit 0; secret scan passed (535 files); `uv lock --check` pass; `pip-audit` no known vulnerabilities.
- **Measurements (fresh):** HTTP exports 100 synthetic expenses/8 rows: CSV 20 queries/213 bytes, XLSX 20/1,766, PDF 20/15,960. Direct 5,000 rows: PDF 179,581 bytes/0.2208 s/1,002,933 peak tracemalloc bytes; CSV and XLSX values recorded in `docs/reports/A7_1_POST_ACCEPTANCE_HARDENING_REPORT.md`.
- **Reports:** added `docs/reports/A7_1_POST_ACCEPTANCE_HARDENING_REPORT.md`; marked the A7 non-ASCII PDF limitation as superseded in the A7 reporting, security/audit, browser and performance reports.
- **Residual:** report labels/data keys remain English (no translation or policy invented); PDF checked by structure + pypdf extraction, not human viewer; single Regular weight; not PDF/A; remaining A7.1 mission scope beyond Persian PDF was not available in this chat or repo and is not claimed done.
- **Next exact action:** commit code and docs in logical commits, push `phase/a7.1-post-acceptance-hardening-2026-12-20`, verify remote CI on exact pushed SHAs, then record results here and in the A7.1 report; request the remaining A7.1 mission scope.

- **A7.1 commits and remote CI verified (2026-12-21):** code commit `49fc28e10883bbb7e73a3072a3794c9476dfdf10` (`feat(a7.1): render Persian PDF exports with embedded Unicode font`) pushed first; run `50823718842` on exact SHA completed `success`, all four jobs `success` (Foundation quality 14:35:24Z–14:38:31Z, Catalog browser 14:35:25Z–14:44:54Z, MFA browser 14:35:25Z–14:36:46Z, Container security 14:35:26Z–14:36:46Z). Docs commit `e08b1e7e13a14323f47f8dec37cb4c3bb3d53f02` (`docs(a7.1): record Persian PDF export hardening checkpoint`) pushed next; run `50825888253` on exact SHA completed `success`, all four jobs `success` (Foundation quality 14:46:42Z–14:50:28Z, Catalog browser 14:46:53Z–14:56:04Z, MFA browser 14:46:41Z–14:47:57Z, Container security 14:46:40Z–14:47:56Z). Remote `phase/a7-business-os-2026-12-20` remains `dad75d3d7a530c3847752eaf6c805e7f717cb9b7`. This CI-evidence addendum is a documentation-only commit whose own run is verified after push.
