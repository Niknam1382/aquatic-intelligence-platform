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
