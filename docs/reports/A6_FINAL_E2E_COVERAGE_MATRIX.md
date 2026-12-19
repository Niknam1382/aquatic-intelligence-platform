# A6 Final E2E Coverage Matrix

Date: 2026-12-19
Branch: `phase/a6-intelligence-2026-12-19`
Primary artifacts:
- `docs/reports/artifacts/a6-acceptance/browser-results-a6-final.json` (30 workflow steps, 36 viewport cases, `passed: true`, `failures: []`)
- `docs/reports/artifacts/a6-acceptance/mfa-results-a6-final.json` (21 steps, 12 viewport cases, `passed: true`, `failures: []`)
- `docs/reports/artifacts/a6-acceptance/a11y-results-a6-final.json` (261 matrix cases, 271 axe runs, 116 matrix screenshots, `passed: true`)
- `docs/reports/artifacts/a6-acceptance/search-benchmark-v2-final.json`
- `docs/reports/artifacts/a6-acceptance/trivy-trixie-final-rebuilt.json`, `cve-inventory-final.json`

## Environment and evidence levels

- **Browser E2E:** `tools/a6_browser_check.mjs` + `tools/seed_a6_e2e.py` + `tools/a6_e2e_helper.py`, run against a real Django development server on `127.0.0.1` with disposable PostgreSQL 18.7 (`aip_browser`), Redis 8.2.13, deterministic fake AI/GSC adapters, and Microsoft Edge `159.0.4402.55` locally. CI runs the same script with pinned Chromium (GitHub Actions `catalog-browser` job).
- **MFA browser:** `tools/mfa_browser_check.mjs` run against isolated PostgreSQL database `aip_mfa`, `AIP_MFA_ENFORCED=true`, generated test-only credentials, 21 steps and 12 viewport cases.
- **Accessibility browser:** `tools/a11y_check.mjs`, 18 public paths + 11 admin paths × 9 viewports (`320, 360, 375, 390, 430, 768, 1024, 1280, 1440`), both Persian RTL and English LTR where routes exist, 261 matrix cases and 271 axe runs. See `docs/reports/A6_FINAL_ACCESSIBILITY_MFA_REPORT.md`.
- **Django/API vs service/unit:** full pytest suite (`224 passed in 286.46s`, zero skipped) on real PostgreSQL + Redis with `config.settings.test`; `pip-audit` clean; npm audit clean; container scan clean of CRITICAL but 15 residual HIGH CVEs.
- **Browser coverage counts:** 30 workflow steps and 36 viewport cases (6 public/storefront pages × 2 languages × 3 responsive widths: 320, 768, 1280; all `horizontalOverflow: false`).
- **Screenshots:** project `.gitignore` excludes `docs/reports/artifacts/**/*.png`; JSON summaries/result files are committed, while generated screenshots are uploaded by CI as workflow artifacts (local working copies may exist in the acceptance artifact folder).

Legend for evidence level:
- **Browser E2E** — executed in the real browser workflow against the running Django app.
- **Browser (MFA)** — executed by the separate MFA browser workflow under enforced MFA.
- **Django/API** — verified by HTTP-level tests in pytest, not through the browser script.
- **Service/unit** — verified by service/model tests only.
- **Implemented, not E2E tested** — code exists but no end-to-end browser path was exercised.
- **Not implemented / Blocked** — absent or gated by an owner/provider decision.

## Critical flow matrix

| # | Requirement / critical flow | Evidence level | Script / test reference and exact step(s) | Role | Language | Viewport | Result | Artifact |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Persian and English public A6 pages render (species, knowledge, compatibility, assistant) | Browser E2E | `a6_browser_check.mjs`: `public-pages-rendered` (fa, en); `browser-results` viewport cases | Guest | fa, en | 320, 768, 1280 | Pass | `browser-results-a6-final.json` |
| 2 | Published species listing and detail | Browser E2E | `public-pages-rendered`; 36 viewport cases include species-list/species-detail | Guest | fa, en | 320, 768, 1280 | Pass | `browser-results-a6-final.json` |
| 3 | Species management lifecycle (create/translate/publish/unpublish) | Browser E2E | `species-management-lifecycle` (gating verified, outbox verified) | Owner | fa, en | desktop workflow | Pass | `browser-results-a6-final.json` |
| 4 | Species RAG indexing and de-indexing via publication outbox handler | Browser E2E | `species-rag-indexed-via-outbox` (citation returned), `species-unpublish-deindexes-rag` (citation 0) | Owner + guest assistant | fa | desktop + 390 | Pass | `browser-results-a6-final.json`, `browser-out/*` |
| 5 | Knowledge article publication, listing/detail, review and approval lifecycle | Browser E2E | `knowledge-management-lifecycle` (localized fields + outbox), `knowledge-rag-indexed-via-outbox` | Owner | fa, en | desktop + 390 | Pass | `browser-results-a6-final.json` |
| 6 | Knowledge unpublication and RAG de-indexing | Browser E2E | `knowledge-unpublish-deindexes-rag` (target content absent; residual public citations 2 from other documents, assertion checked target absence) | Owner + guest assistant | fa | desktop + 390 | Pass | `browser-results-a6-final.json` |
| 7 | Knowledge review/approval state machine (reject, approve, version/audit) | Django/API + service/unit | `tests/test_a6_intelligence.py` knowledge tests; `apps/l2/knowledge/services.py` | Owner/editor | fa/en | N/A | Pass | pytest final log (local, not committed) |
| 8 | Compatibility checker form and result with rule version | Browser E2E | `compatibility-form-result` (`incompatible`, `ruleSetVersion: 1`) | Guest | fa | desktop + 390 | Pass | `browser-results-a6-final.json`, `compatibility-result-390.png` |
| 9 | Compatibility rule administration and versioning | Browser E2E | `compatibility-rule-administration` | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 10 | Aquarium planner creation, saved plan reopen, snapshot | Browser E2E | `aquarium-owner-workflow-and-snapshot` (reopen verified) | Customer (owner account) | fa | desktop | Pass | `browser-results-a6-final.json` |
| 11 | Aquarium cross-customer isolation (direct URL denied) | Browser E2E | `aquarium-owner-workflow-and-snapshot` (`crossCustomerStatus: 404`) | Customer 2 | fa | desktop | Pass | `browser-results-a6-final.json` |
| 12 | Guest AI conversation limit (3 messages, 4th blocked) | Browser E2E | `guest-message-limit` (`allowed: 3`, `blockedFourth: true`) | Guest | fa | desktop | Pass | `browser-results-a6-final.json` |
| 13 | Guest conversation one-time claim | Browser E2E | `one-time-conversation-claim` (status 200) | Customer | fa | desktop | Pass | `browser-results-a6-final.json` |
| 14 | Conversation claim replay and cross-account claim denial | Browser E2E | `duplicate-and-cross-account-claim-rejection` (idempotent replay; `crossAccountStatus: 409`) | Customer / Customer 2 | fa | desktop | Pass | `browser-results-a6-final.json` |
| 15 | Four AI workflows: aquatic expert, shopping, aquarium advisor, order assistant | Browser E2E | `four-ai-workflows-fake-adapter` (citations: 3/3/3/1) | Customer/owner with fake adapter | fa | desktop | Pass | `browser-results-a6-final.json` |
| 16 | AI write-boundary refusal (AI cannot perform writes) | Browser E2E | `prompt-injection-and-write-refusal` (refusal response, citation 1) | Customer | fa | desktop | Pass | `browser-results-a6-final.json` |
| 17 | Prompt injection via retrieved content | Browser E2E + service/unit | `prompt-injection-and-write-refusal`; `test_a6_intelligence.py::test_gateway_prompt_injection...`/gateway tests | Customer | fa | desktop | Pass | `browser-results-a6-final.json`; pytest |
| 18 | RAG authorization isolation (unauthorized source denied, owner-authorized source returned) | Browser E2E + service/unit | `unauthorized-rag-retrieval-rejected` (citations 0), `authorized-rag-retrieval` (citations 1) | Customer / Customer 2 | fa | desktop | Pass | `browser-results-a6-final.json` |
| 19 | Citations rendered with safe target/URL and link distinction | Browser E2E + a11y | `four-ai-workflows-fake-adapter`; a11y assistant scenarios (link-in-text-block fixed with underline) | Customer | fa | 390, 1440 | Pass | `a11y-results-a6-final.json`, `a11y-final-screenshots/assistant-conversation-*.png` |
| 20 | AI provider configuration, encrypted secret handling, and secret redaction | Browser E2E | `ai-provider-secret-redaction-and-workflow-config` | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 21 | SEO growth dashboard audit | Browser E2E | `seo-audit-approval-and-apply` | Editor/owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 22 | SEO suggestion approval and application to published knowledge metadata | Browser E2E | `seo-audit-approval-and-apply`; source fix `knowledge.services.update_article_seo_metadata` | Owner/editor | fa | desktop | Pass | `browser-results-a6-final.json` |
| 23 | Role access: support/editor growth boundaries, unauthorized approval rejected | Browser E2E | `role-access-and-unauthorized-approval-rejected` (`supportGrowth: 404`, `editorGrowth: 200`, `unauthorizedApprove: 403`) | Support, Editor, Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 24 | Search Console connect and sync using fake adapter | Browser E2E | `gsc-connect-and-sync` (`connectionStatus: connected`) | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 25 | GSC expired token safe failure and failed-run recording | Browser E2E + Django/API | `gsc-expired-token-safe-failure` (`failedRunRecorded: true`); `test_a6_intelligence.py` expired/revoked sync test | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 26 | GSC revoked connection safe failure | Browser E2E | `gsc-revoked-safe-sync-failure` (status 400, safe error) | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 27 | Audit history for A6 management actions | Browser E2E | `audit-history` (7 actions checked) | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 28 | Authenticated owner/admin route access | Browser E2E | `owner-admin-route-access` (5 routes) | Owner | fa | desktop | Pass | `browser-results-a6-final.json` |
| 29 | Customer direct-URL authorization denial | Browser E2E | `customer-direct-url-authorization` (8 denied routes) | Customer | fa | desktop | Pass | `browser-results-a6-final.json` |
| 30 | Anonymous redirects and keyboard skip link | Browser E2E | `anonymous-redirects`, `keyboard-skip-link` | Guest | fa | 320/768/1280 | Pass | `browser-results-a6-final.json` |
| 31 | MFA enrollment, invalid/expired/replayed/valid TOTP, recovery code single use/regeneration, session binding, logout invalidation | Browser (MFA) | `mfa_browser_check.mjs` steps: staff login redirects unenrolled owner to MFA setup; invalid TOTP rejected (400); valid TOTP confirmed enrollment and issued 10 recovery codes; expired TOTP rejected; replayed TOTP rejected; valid TOTP verifies session; recovery code accepted once; recovery codes regenerated; duplicate recovery code rejected; logout invalidates verified session | Owner/unenrolled staff | fa/en routes | 320, 390, 768, 1440 (12 cases) | Pass | `mfa-results-a6-final.json`, `mfa-final-screenshots/` |
| 32 | Direct `/admin/`, localized `/fa/manage/`, `/en/manage/`, `/fa/growth/`, `/en/growth/` MFA protection | Browser (MFA) + Django/API | `mfa_browser_check.mjs`: direct `/admin/` before enrollment redirected; direct A6 management URL before enrollment redirected; owner reaches `/admin/` and A6 management pages after verification; direct protected admin/A6 URL requires MFA verification | Owner/unenrolled staff | fa, en | 320, 390, 768, 1440 | Pass | `mfa-results-a6-final.json` |
| 33 | Unenrolled staff denial, customer routes unaffected, owner permissions, ordinary staff restrictions | Browser (MFA) + Django/API | `mfa_browser_check.mjs`: unenrolled staff blocked from administration; editor dashboard 403; customer routes work and privileged routes return 403/redirect; anonymous dashboard 403; readyz exposes safe indicators only; `tests/test_mfa.py` | Staff, editor, customer, anonymous | fa/en | 320–1440 | Pass | `mfa-results-a6-final.json`, pytest |
| 34 | Full accessibility/responsive matrix, RTL/LTR, keyboard, focus, labels/errors, dialogs/menus, reduced motion, clipping, axe | Browser a11y | `a11y_check.mjs`: 261 matrix cases, 271 axe runs, 72 keyboard checks, 4 menu, 4 dialog, 2 form-error, 4 reduced-motion, plus conversation/compatibility/aquarium/knowledge/growth scenario checks | Guest/owner/admin | fa RTL, en LTR | 320, 360, 375, 390, 430, 768, 1024, 1280, 1440 | Pass (0 failures) | `a11y-results-a6-final.json`, `a11y-final-screenshots/` |
| 35 | Search quality on V2 corpus (catalog, knowledge, species, RAG; no-result separately) | Service/unit benchmark (real search functions + PG) | `tools/search_quality_benchmark.py` V2, 108 queries; V1 preserved and rerun | N/A | fa, en, mixed | N/A | Pass thresholds; residual catalog ranking/no-result limitations documented | `search-benchmark-v2-final.json`, `A6_SEARCH_BENCHMARK_FINAL_VALIDATION.md` |
| 36 | Container build, Trivy scan, SBOM | Build/scan | Final image rebuilt from `Dockerfile.production`; Trivy 0.58.2; SBOM CycloneDX 1.6 | N/A | N/A | N/A | Build pass; 0 CRITICAL; 15 unresolved HIGH CVEs; SBOM 153 components | `trivy-trixie-final-rebuilt.json`, `sbom-trixie-final-rebuilt.json`, `cve-inventory-final.json` |
| 37 | Full Django/API regression, migrations, static checks, dependency audits | Django/API + static | pytest 224 passed; ruff, mypy, import-linter 19/0, Django check, production deploy check, migration drift, doc validators, secret scan, pip-audit, npm audit | System | N/A | N/A | Pass; 0 skipped | Final regression log (local); CI artifacts on pushed SHA |
| 38 | Live AI providers, live GSC OAuth, payments/checkout real provider | Blocked / Disabled | Feature gates remain off by default (`AIP_AI_FAKE_ADAPTER_ENABLED` only in test/CI; real provider credentials absent); owner decisions ODD-09/ODD-10 and commerce/payment ODDs open | — | — | — | Not exercised; no real paid calls/payments | See master addendum |

## Flows that are not browser-E2E tested

- **Actual live Celery worker process:** The browser workflow triggers outbox processing through the real outbox handler via `tools/a6_e2e_helper.py process-outbox` (not by waiting for a separate live Celery worker). Celery task wiring/outbox integration is covered by service/unit tests; the browser evidence must not be read as live worker-process E2E.
- **Real external providers:** Paid AI providers, live GSC OAuth/API, real payment gateways, email/SMS delivery — disabled or blocked by owner decisions; tested only through deterministic fakes or configuration gates.
- **Production deployment/backup/restore:** not part of this acceptance continuation and not performed; public production remains blocked by CVEs and open owner decisions.
- **Scientific review / AI retention policy activation:** disabled by ODD-09/ODD-10; only default-off/skip behavior verified in unit tests.
- **Spell correction/semantic search:** not implemented; documented as search limitation.

## Data integrity and console/network notes

- The browser workflow records expected denial HTTP statuses (401 guest limit, 409 cross-account claim, 403/404 authorization checks) as expected bad responses; `failures: []` and no unexpected console/page errors were recorded. Expected denial responses are not treated as application defects.
- All browser artifacts are generated with test-only accounts and fake adapters; no real secrets are written to result JSON. MFA result JSON contains steps/counts only, not TOTP secrets or recovery codes.
