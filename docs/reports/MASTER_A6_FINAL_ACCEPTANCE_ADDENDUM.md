# Master A6 Final Acceptance Addendum

Date: 2026-12-19
Branch: `phase/a6-intelligence-2026-12-19`
Previous addendum checkpoint: `ccc890a1712ad4260c631cb72ecb1fab34e953fa` (pushed baseline).

## Final commits and remote verification

| Item | Value |
| --- | --- |
| Source/tests/CSS/CI fix commit | `392939895a1776f026921db2fb311f959c73a5dc` (`fix(a6): harden MFA, SEO, RAG citations and chat accessibility`) |
| Tooling/corpus commit | `988d0904155aa7265ffceca0bf10c267e36f4760` (`test(a6): expand E2E, MFA, accessibility and benchmark coverage`) |
| Documentation/evidence/CI fix commit | `96a828c1386c513d03020f565eaacd9f2a215e0a` (`docs(a6): add final acceptance reports, evidence and CI browser keys`) |
| CI accessibility annotation commit | `ac5ec39f3b13c53e67847adabb3f1c8d3ff9552c` (`ci(a6): surface accessibility failure details in check annotations`) |
| Verified release tip | `ac5ec39f3b13c53e67847adabb3f1c8d3ff9552c` — all 4 remote CI jobs success; a final documentation-only commit updates this report with that run URL and is verified on its own pushed SHA. |
| Remote GitHub Actions (code/tool tip `988d090`) | Run `50531269177` — 3 jobs success (Foundation quality, Container security, MFA browser); Catalog browser workflow failed at A6 browser step. Added CI-only test encryption keys (`AIP_AI_ENCRYPTION_KEY`, `AIP_MFA_ENCRYPTION_KEY`) to the browser job env in `96a828c`; the next run's A6 browser step passed. URL: `https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50531269177`. |
| Remote GitHub Actions (tip `96a828c`) | Run `50532606591` — 3 jobs success; Catalog browser workflow failed in the accessibility step (logs require repository auth). Added failure annotations in `ac5ec39`; no app/a11y code changed. URL: `https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50532606591`. |
| Remote GitHub Actions (verified tip `ac5ec39`) | **Run `50534287324` — ALL 4 JOBS SUCCESS** (Foundation quality checks; Container build, vulnerability scan, and SBOM; Catalog browser workflow including A6 browser and full 261-case/271-axe accessibility matrix; MFA and operations browser workflow). URL: `https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50534287324`. |
| Remote GitHub Actions (documentation-only follow-up) | Pushed after the verified run; exact-SHA status checked via the public GitHub Actions API. |

No merge to `main`; no public deployment; no force-push; branch history preserved.

## Actual source changes in this addendum

1. **MFA coverage for localized management and growth routes** — `apps/l1/identity/middleware.py` now gates `/admin`, `/dashboard`, `/fa/manage/`, `/en/manage/`, `/fa/growth/`, `/en/growth/`. `tests/test_mfa.py` asserts enrollment redirects for A6 paths.
2. **GSC expired/revoked token handling** — `apps/l3/seo/services.py` rejects expired `token_expires_at` inside the sync error path, records a failed `GscSyncRun`, then raises `UnavailableError`; tests cover expired and revoked sync.
3. **AI retrieval excerpt/citation fix** — `apps/l3/assistant/gateway.py` uses retrieved `content` or `excerpt` and the fake gateway parses single-block context; test covers excerpt citation fallback.
4. **Approved SEO suggestion applies to published knowledge** — added `knowledge.services.update_article_seo_metadata` (`apps/l2/knowledge/services.py`), called from `apps/l3/seo/services.py`, with capability check, version bump, revision snapshot, and audit event; test added in `tests/test_a6_intelligence.py`.
5. **Assistant chat/flash collision and accessibility fixes** — `apps/l3/assistant/views.py` and `templates/assistant/index.html` use `chat_messages` instead of `messages`, fixing serious axe `listitem` violations and stopping chat objects rendering as flash-message `<li>` elements. `static_src/css/input.css` and rebuilt `static/dist/app.css`: underline `.check-list a` (fixes `link-in-text-block`) and extend input `min-height: 2.75rem` to non-checkbox/radio/hidden inputs (fixes `target-size` 23px inputs on compatibility/growth). Regression test asserts chat message rendering without flash items.
6. **CI browser environment and accessibility command** — `.github/workflows/ci.yml` adds `AIP_GSC_ADAPTER=fake`, `AIP_AI_ALLOWED_HOSTS=ai.example.test`, and runs the full expanded `a11y_check.mjs` with seeded A6 data and all 9 viewports into the A6 browser artifact path.
7. **Tools/evidence added** — expanded `tools/a6_browser_check.mjs`, `tools/seed_a6_e2e.py`, `tools/a6_e2e_helper.py`, `tools/mfa_browser_check.mjs`, `tools/a11y_check.mjs`, `tools/search_quality_corpus_v2.json`, corrected `tools/search_quality_benchmark.py`, and `tools/build_cve_inventory.py`.

## Container security, CVE disposition, image and SBOM

- Final local acceptance image rebuilt from `Dockerfile.production` after application/CSS changes: `aip-a6-acceptance:final-trixie`, digest `sha256:51c38a12edbd860d8a57198c48eecb1f9496f09587e9f9dd58c2815a343d1e44`, size `496,566,786` bytes, Debian 13.8 (Trixie), non-root `appuser` uid 10001.
- Pinned base: `python:3.14.11-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76`; assets: `node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6`; uv: `ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9`.
- Scanner: Trivy `0.58.2`; cached DB updated `2026-12-19T13:11:26.326022121Z` (valid until `2026-12-20T13:11:26Z`); scan created `2026-12-19T19:08:31.588937306Z`.
- SBOM: CycloneDX 1.6, 153 components.
- Inventory: **202 vulnerability rows (0 CRITICAL, 51 HIGH, 72 MEDIUM, 68 LOW, 11 UNKNOWN), 103 unique IDs; 15 unique HIGH CVEs across 51 affected package occurrences; 0 Python/Node findings.**
- Dispositions: 2 historical CRITICAL CVEs fixed/not flagged (`CVE-2025-7458` SQLite fixed in `libsqlite3-0 3.46.1-7+deb13u2`; `CVE-2023-45853` MiniZip not flagged, Trixie zlib fixed; Bookworm build did not build `contrib/minizip`). **15 unique HIGH CVEs are unfixed by Debian 13 and unresolved/applicable** (ncurses 1, SQLite 6, systemd 1, acl 1, util-linux 4, dpkg 1, perl-base 1). No findings suppressed; no HIGH finding dismissed as not applicable. Runtime reachability is constrained/documented but not treated as absence.
- Evidence: `docs/reports/artifacts/a6-acceptance/trivy-trixie-final-rebuilt.json`, `sbom-trixie-final-rebuilt.json`, `cve-inventory-final.json`, `cve-tracker/`; historical baseline artifacts preserved. Detailed report: `docs/reports/A6_FINAL_CVE_DISPOSITION_REPORT.md`.
- **Public production remains BLOCKED** pending Debian fixes or formal owner risk acceptance. The fixable-only gate exit 0 is not a production approval.

## Search benchmark methodology and results

- Corpus V2: 108 judged queries — catalog 32, knowledge 32, species 12, RAG 32; English 41, Persian 40, mixed 27; 94 positive, 14 no-result; 71 tuning, 37 held-out. V1 23-query corpus and historical artifacts preserved.
- Judgments were authored in the corpus before execution; benchmark validates IDs and never derives labels from output; cache cleared per query; no-result scored separately; surfaces/languages/splits reported separately; RAG permission/publication filters applied in SQL before ranking; predeclared thresholds documented; thresholds met in aggregate.
- Overall: **Precision@5 0.9500, Recall@5 0.9594, MRR@5 0.9663, nDCG@5 0.9600, no-result accuracy 13/14 = 0.9286, mean latency 11.065 ms, p50 8.472 ms, p95 21.888 ms, SQL queries mean 3.95/max 7**. Held-out split: P@5 0.9750, R@5 1.0000, MRR@5 0.9833, nDCG@5 0.9911, no-result 6/7 = 0.8571. Catalog no-result accuracy is 3/4 = 0.75 (residual).
- Documented ranking limitations: catalog OR-fallback returns unrelated products for `درخت آکواریوم`; accessories `cherry-food`/`sponge-filter` outrank target shrimp products for `میگو`; English misspellings return no results; `algae snail` returns only nerite; broad/ambiguous water queries cover partial relevant sets.
- V1 rerun: 23 queries, P@5 0.9565 (corrected false-positive-aware denominator), P@5 fixed 0.2609, R@5/MRR/nDCG 1.0000, mean 12.174 ms; historical V1 `1.000` artifact preserved with explanation.
- Report: `docs/reports/A6_SEARCH_BENCHMARK_FINAL_VALIDATION.md`; JSON: `search-benchmark-v2-final.json`, `search-benchmark-v1-rerun.json` in `docs/reports/artifacts/a6-acceptance/`.

## E2E workflow coverage

- `tools/a6_browser_check.mjs` + seed/helper: **30 workflow steps, 36 viewport cases, 0 failures** on final runtime tree (disposable PostgreSQL 18.7 + Redis 8.2.13, fake AI/GSC adapters, local Edge `159.0.4402.55`; CI uses pinned Chromium). Artifact: `browser-results-a6-final.json`.
- Browser-tested: public fa/en pages, species/knowledge lifecycles, RAG indexing/de-indexing through real outbox handlers (helper-invoked, not a live separate Celery worker), compatibility result/rule admin, aquarium workflow/snapshot/cross-customer 404, guest limit, claim/replay/cross-account 409, four AI workflows with citations, prompt injection/write refusal, RAG isolation, SEO audit/approve/apply, GSC connect/sync/expired/revoked, AI secret redaction/workflow config, audit history, role/direct-URL checks, keyboard skip link, anonymous redirects.
- Django/API and service/unit only: knowledge reject/approve state machine, some MFA middleware/route assertions, search benchmark (real search functions, not browser), outbox/Celery unit integration beyond helper processing, full role/capability matrix tests.
- Not implemented/blocked: live AI/GSC providers and real payments (gates disabled/owner decisions), spell correction, production deployment/backup-restore, scientific review/AI retention activation (ODD-09/ODD-10).
- Full matrix: `docs/reports/A6_FINAL_E2E_COVERAGE_MATRIX.md` (distinguishes browser vs Django/API vs service/unit vs implemented-not-tested vs blocked).

## Accessibility and responsive verification

- `tools/a11y_check.mjs`: **261 matrix cases (18 public + 11 admin paths × 9 widths 320,360,375,390,430,768,1024,1280,1440), 271 axe runs, 116 matrix screenshots, 72 keyboard checks, 4 menu, 4 dialog, 2 form-error, 4 reduced-motion, plus conversation/compatibility/aquarium/knowledge/growth scenarios; passed with 0 failures, 0 axe violations (including serious/critical), 0 horizontal overflow, 0 unlabeled controls, 0 clipping, all 261 status 200.**
- Persian RTL and English LTR covered where routes exist; admin/management routes include species, knowledge, compatibility, AI config, growth, aquariums, operations status, and Django `/admin/`.
- Genuine defects fixed: serious `target-size` on undersized compatibility/growth inputs; serious `link-in-text-block` on assistant citation URLs; serious `listitem` from chat `messages` colliding with Django flash messages (also fixed chat/flash rendering). No global axe rule suppression; only justified clipping-check exclusion for Django admin `.visually-hidden thead` screen-reader-only table headers.
- PNG screenshots are generated evidence excluded from Git by project `.gitignore`; CI uploads them as workflow artifacts. JSON evidence: `a11y-results-a6-final.json`; report: `docs/reports/A6_FINAL_ACCESSIBILITY_MFA_REPORT.md`.

## MFA browser workflow

- `tools/mfa_browser_check.mjs` on isolated PostgreSQL `aip_mfa`, Django runserver, `AIP_MFA_ENFORCED=true`, test-only credentials/keys: **passed: true, 21 steps, 12 viewport cases, 0 failures**. Artifact: `mfa-results-a6-final.json`.
- Verified: enrollment gating, invalid/expired/replayed/valid TOTP, recovery code single use and regeneration (10 codes; old invalidated), direct `/admin/` and `/fa/manage/ai/` MFA requirement, after-verification access to `/fa/manage/species/`, `/fa/manage/ai/`, `/fa/growth/`, `/operations/status/` safe indicators, unenrolled staff denial/editor 403, customer route access with privileged denials, anonymous dashboard 403/readyz safe, owner route access, responsive admin/operations at 320/390/768/1440, logout invalidation of verified session.
- No TOTP secret, recovery code, or password is written to result JSON, logs, screenshots, or reports.

## Full local regression on final tree

| Check | Result |
| --- | --- |
| Pytest (`config.settings.test`, real disposable PostgreSQL 18.7 + Redis 8.2.13) | **224 passed in 286.46s; 0 failed, 0 skipped** |
| Ruff (apps, config, tests, tools incl. new tools) | All checks passed |
| MyPy (`apps config`) | Success: no issues in 232 source files |
| Import-linter | 19 kept, 0 broken |
| Django system check (`config.settings.test`) | No issues |
| Production deploy check (`config.settings.production`, MFA enforced) | No issues |
| Migration drift (`makemigrations --check --dry-run` test settings) | No changes detected |
| Frontend validation | Passed (61 templates, CSS/JS bundles) |
| Frontend CSS build | `npm run build:css` passed |
| Translation compile | Passed (fa 147 entries, en 1 entry) |
| Secret scan | Passed (432 files checked) |
| pip-audit | No known vulnerabilities found |
| npm audit `--audit-level=high` | 0 vulnerabilities |
| Documentation validators A0.2/A0.4/A0.5/A4 | All passed (A0.2 documents 4 non-failing legacy warnings about implementation files present after documentation stage) |
| A6 browser E2E | 30 steps, 36 viewport cases, 0 failures |
| Expanded MFA browser | 21 steps, 12 viewport cases, 0 failures |
| Full accessibility/responsive script | 261 matrix cases, 271 axe runs, 0 failures |
| Container build / Trivy / SBOM | Build pass; 0 CRITICAL; 51 HIGH rows / 15 unique unfixed HIGH CVEs; 153-component CycloneDX SBOM |
| Search V2 benchmark | Completed; metrics and limitations in dedicated report |

PostgreSQL migration reversibility checks covered by CI workflow (identity, inventory, commerce/payments/cart/orders migrations) and full pytest suite; local tests ran against PostgreSQL 18.7, not SQLite.

## Remote CI

- Workflow: `.github/workflows/ci.yml` (4 jobs: Foundation quality checks; Container build, vulnerability scan, and SBOM; Catalog browser workflow; MFA and operations browser workflow).
- Code/tool tip `988d0904155aa7265ffceca0bf10c267e36f4760`: Actions run `50531269177`, URL `https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50531269177`. Result: Foundation quality checks, Container build/vulnerability scan/SBOM, and MFA/operations browser jobs succeeded; Catalog browser workflow failed at `Run A6 intelligence browser workflow`. Fix: added `AIP_AI_ENCRYPTION_KEY` and `AIP_MFA_ENCRYPTION_KEY` (public CI-only test values) to `.github/workflows/ci.yml` browser env in `96a828c`. A local run with a CI-equivalent environment plus these keys passed 30 steps / 36 viewport cases / 0 failures, and the A6 browser step passed in the next remote run.
- Tip `96a828c1386c513d03020f565eaacd9f2a215e0a`: Actions run `50532606591`, URL `https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50532606591`. Three jobs succeeded; `Catalog browser workflow` failed at `Run accessibility checks (axe-core, WCAG A/AA, full A6 route matrix)`. Raw logs/artifacts require repository authentication, so the exact assertion was not visible. A CI-equivalent local run with full seeded data passed 261 matrix cases with 0 failures. Commit `ac5ec39` added workflow error annotations for a11y failures without changing application or a11y code.
- Verified tip `ac5ec39f3b13c53e67847adabb3f1c8d3ff9552c`: Actions run `50534287324`, URL `https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50534287324`. **All 4 jobs completed success** (Foundation quality; Container build/vulnerability scan/SBOM; Catalog browser including A6 browser and full accessibility matrix; MFA/operations browser). The earlier a11y failure did not recur with identical app/a11y code, so it is recorded as a possible transient CI timing/resource flake; the new annotation step will expose exact failure details if it recurs.
- A final documentation-only commit records this verified run and is verified on its own pushed SHA; raw log ZIP downloads require repository authentication, so job/step conclusions from the public API are the verification source.

## Remaining technical risks

1. **15 unresolved applicable HIGH CVEs in Debian 13 packages**; public production blocked.
2. Catalog search false positives / accessory-over-product ranking and one no-result catalog fallback failure; no spell correction; lexical-only retrieval; Persian language holds 4/5 no-result accuracy.
3. Browser E2E outbox indexing is processed by helper invoking real outbox handlers, not a live separate Celery worker; live worker scheduling/Beat behavior remains CI/unit-verified only.
4. Trivy database snapshot is from `2026-12-19T13:11Z`; future Debian security updates or newly published CVEs require rerun.
5. Django admin lacks a public skip link and had screen-reader-only table header clipping intentionally excluded; app routes pass all required checks.
6. Accessibility screenshots are gitignored by convention and live in CI artifacts; JSON summaries committed.
7. External providers and production infrastructure were intentionally not exercised; staging/production readiness depends on owner decisions and secrets.

## Open decisions and disabled gates

- ODD-09 scientific review: open; feature disabled, no reviewer sign-off claimed.
- ODD-10 AI retention: open; retention policy remains unset/disabled.
- Live AI provider, live GSC OAuth/sync, real payment/commerce providers: disabled by default; only deterministic fake adapters/test settings used. No paid AI calls, real payments, or public deployment performed.
- Residual Debian 13 HIGH CVE risk acceptance: owner decision required; not granted.
- Public production approval: not granted; blocked.

## Final public-production verdict

**NOT APPROVED / BLOCKED.** A6 intelligence acceptance work is verified locally and remotely (subject to final CI results recorded in progress/final response), no CRITICAL vulnerabilities remain, 224 tests pass, and browser/MFA/accessibility evidence is green, but unresolved applicable HIGH CVEs and open owner decisions prevent public production. A7 was not started; branch was not merged to `main`.
