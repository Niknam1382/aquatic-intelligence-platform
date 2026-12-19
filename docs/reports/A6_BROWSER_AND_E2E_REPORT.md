# A6 Browser and E2E Report

**Date:** 2026-12-19
**Branch / commit:** `phase/a6-intelligence-2026-12-19` @ `d076e6eca5bb97062fa3f9e19cd980e76fa6394`
**Remote CI run:** `50490174269` — all jobs success
**CI browser:** pinned Playwright Chromium (CI log reports `browserVersion: "160.0.8195.19"` for the accessibility step)

## 1. A6 browser workflow (new)

- Seed: `tools/seed_a6_e2e.py` creates owner account, two published species (fa/en, disjoint temperature ranges 18–26 °C and 28–34 °C), a published knowledge article (fa/en) with source, a published compatibility rule set v1 (temperature overlap → `incompatible`), and indexes species/article chunks into the RAG table.
- Workflow script: `tools/a6_browser_check.mjs` run in CI catalog-browser job against real Django development settings + PostgreSQL 18.7 + Redis 8.
- Result in CI run `50490174269`: **passed: true**, **6 workflow steps**, **36 viewport cases**, failures `[]`, consoleErrors `[]`, pageErrors `[]`, failedRequests `[]`, badResponses `[]`.

Covered checks:
1. Public pages rendered for `fa` (RTL) and `en` (LTR): species list/detail, knowledge list/detail, compatibility checker, assistant home — each at widths 320, 768, 1280 px (6 pages × 2 languages × 3 widths = 36 cases); checks HTTP 200, `html lang`, `dir`, no horizontal overflow, heading present.
2. Compatibility form with two species selected, 60 L and 22 °C posted; deterministic result badge `data-result="incompatible"`.
3. Guest assistant: start conversation, send a question, receive an assistant message with citations.
4. Anonymous redirect to login for `/fa/aquariums/`, `/fa/growth/`, `/fa/manage/ai/`.
5. Keyboard: first Tab focuses the skip link on `/fa/species/`.
6. Workflow steps summary (6): public pages rendered ×2 languages, compatibility form result, assistant guest message, anonymous redirects, keyboard skip link.

## 2. Accessibility checks

- CI axe-core step (`tools/a11y_check.mjs`) ran on 10 paths including A6 pages: `/fa/`, `/en/`, `/fa/catalog/`, `/fa/cart/`, `/fa/account/login/`, `/fa/species/`, `/en/species/`, `/fa/knowledge/`, `/fa/compatibility/`, `/fa/assistant/`.
- CI log: `"passed": true`, `"failures": []`, `"browserVersion": "160.0.8195.19"`.

## 3. Existing regression workflows on the A6 commit

Run `50490174269` catalog-browser job also re-ran the existing workflows on the A6 source:
- A2 catalog: `"passed": true`.
- A3 inventory: passed, 24 workflow steps, 52 viewport cases, failures `[]`.
- A4 commerce: passed, 34 workflow steps, 90 viewport cases, failures `[]`.
- MFA and operations browser workflow job: **success** (18 steps / 8 viewport cases per A5 evidence; job passed).

## 4. Local browser verification

Local browser execution of the new A6 script could not run because the host Docker engine is unreachable, so the local PostgreSQL/Redis containers and staging stack are inaccessible. Browser evidence for A6 is the remote CI pinned-Chromium run above. Local static template validation passed: 61 templates (including the four new management templates) and CSS/JS bundles validated, no inline style violations.

## 5. Notes and limitations

- Viewport checks simulate widths; they are not physical-device testing.
- Browser evidence artifacts are uploaded by CI as `browser-results` (includes `docs/reports/artifacts/a6-browser-ci/results-a6.json` and screenshots). Downloaded artifacts are not committed because the CI artifact requires authenticated download and screenshots are gitignored (`docs/reports/artifacts/**/*.png`).
- Two A6 browser checks failed in the earlier run `50488875945` (seed ranges overlapped so result was `compatible`; fake AI adapter disabled and chunks not indexed). Fixed in `d076e6e` (disjoint seed ranges, direct RAG indexing in seed, `AIP_AI_FAKE_ADAPTER_ENABLED=true` only for the CI browser job) and passed in run `50490174269`.

## 6. Final acceptance continuation (2026-12-19)

- Expanded `tools/a6_browser_check.mjs` from 6 to **12 workflow steps** while keeping 36 viewport cases (6 public pages × 2 languages × 3 widths). Added authenticated owner flows:
  1. Real owner login through `/fa/account/login/`.
  2. Species management lifecycle (`/fa/manage/species/`): create draft, save fa/en translations, water range, reference, submit for review, approve review, publish; open public detail and verify Persian search finds it.
  3. Knowledge management lifecycle (`/fa/manage/knowledge/`): create draft, add source, submit, approve review, publish; open public detail and verify Persian search finds it.
  4. Aquarium owner workflow (`/fa/aquariums/new/`): create profile, add seeded species, add equipment, add water parameter log, save plan snapshot, verify latest saved plan, delete profile.
  5. Growth dashboard (`/fa/growth/`): run deterministic audit, approve a suggestion when present (verify Apply action appears), open learning assistant topic and verify five explanation parts.
  6. AI configuration (`/fa/manage/ai/`): verify write-only key field stays empty and save `aquatic_expert` workflow configuration.
- Local acceptance run on final search/container code: Windows Edge `159.0.4402.55` via `playwright-core`, real Django development settings + disposable PostgreSQL and Redis containers on `127.0.0.1:8016`. Result: **passed: true**, 12 workflow steps, 36 viewport cases, failures `[]`, consoleErrors `[]`, pageErrors `[]`, failedRequests `[]`, badResponses `[]`. Result artifact: `docs/reports/artifacts/a6-acceptance/browser-results-a6.json`.
- Real defect found and fixed by this browser run: `templates/aquariums/detail.html` crashed with HTTP 500 because a recommendation (`measure_parameter`) has `text_fa`/`text_en` but no `common_name`/`name`; chained `default` filter arguments raised `VariableDoesNotExist`. Template now branches on the actual keys, and the aquarium workflow passes.
- Local accessibility check on final code: `tools/a11y_check.mjs`, 10 paths × 2 widths = 20 cases, axe-core `4.10.3`, Windows Edge `159.0.4402.55`, **passed: true**, failures `[]`. Artifact: `docs/reports/artifacts/a6-acceptance/a11y-results.json`.
- Remote CI run `50504031445` on continuation commit `d42527d`: **all 4 jobs success** (Foundation quality checks; Container build/vulnerability scan/SBOM; Catalog browser workflow; MFA and operations browser workflow). See `AUTONOMOUS_PROGRESS.md`.
