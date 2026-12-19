# A6 Final Accessibility, Responsive and MFA Verification Report

Date: 2026-12-19
Branch: `phase/a6-intelligence-2026-12-19`

## 1. Accessibility and responsive verification

### Scope and coverage

`tools/a11y_check.mjs` was expanded and run against the real Django app with seeded A6 data, isolated PostgreSQL (`aip_browser`) and Redis, and deterministic fake AI adapters. Result: **passed: true, failures: []**.

| Measure | Value |
| --- | --- |
| Browser | Microsoft Edge `159.0.4402.55` (Playwright core, pinned by project) |
| axe-core | `4.10.3` (project-pinned) |
| Required viewport widths | `320, 360, 375, 390, 430, 768, 1024, 1280, 1440` (all covered) |
| Public routes | 18 paths: `/fa/`, `/en/`, `/fa/catalog/`, `/en/catalog/`, `/fa/cart/`, `/fa/account/login/`, `/fa/species/`, `/en/species/`, `/fa/species/a6-neocaridina-fa/`, `/en/species/a6-neocaridina-en/`, `/fa/knowledge/`, `/en/knowledge/`, `/fa/knowledge/a6-water-guide/`, `/en/knowledge/a6-water-guide-en/`, `/fa/compatibility/`, `/en/compatibility/`, `/fa/assistant/`, `/en/assistant/` |
| Admin/management routes | 11 paths: `/fa/manage/species/`, `/fa/manage/species/<seed-id>/`, `/fa/manage/knowledge/`, `/fa/manage/knowledge/<seed-id>/`, `/fa/manage/compatibility/`, `/fa/manage/ai/`, `/fa/growth/`, `/fa/aquariums/`, `/fa/aquariums/new/`, `/operations/status/`, `/admin/` |
| Matrix cases | 261 (18 + 11 paths across 9 widths = 261; all HTTP 200) |
| axe runs | 271 (261 matrix + 10 scenario pages) |
| Matrix screenshots | 116 |
| Keyboard checks | 72 (8 route samples × 9 widths; distinct focus stops, skip link where present, first focus indicator visible) |
| Menu checks | 4 (mobile/desktop, fa/en: open, visible, close) |
| Dialog checks | 4 |
| Form error checks | 2 (login error alerts visible, fa/en, role=alert) |
| Reduced motion checks | 4 (`/fa/species/` and `/en/assistant/` at 390/1440; `prefers-reduced-motion` applied, max animation duration ≤ 1 ms) |
| Conversation checks | 2 (assistant conversation at 390/1440; heading count 1, no overflow, serious axe 0) |
| Compatibility result checks | 2 (390/1440) |
| Aquarium plan checks | 2 (390/1440; saved plan reopened) |
| Knowledge review checks | 2 (390/1440; review and publish forms visible) |
| SEO growth checks | 2 (390/1440; approve/apply flow and GSC forms present) |

Coverage includes species list/detail/management, knowledge list/detail/review/approval, compatibility checker/result/rule management, aquarium planner/saved plan, AI assistant/conversation/config, SEO growth dashboard/suggestion approval/application, Search Console setup/connection state, and owner/admin management routes. Persian RTL and English LTR are covered where routes exist; `/admin/` is tested at all 9 widths with RTL/LTR page language as served.

### Results

- **Matrix axe violations:** 0 (0 serious/critical; `axeViolationCount: 0` on all 261 cases).
- **Scenario serious axe violations:** 0.
- **Horizontal overflow:** 0 across all 261 matrix cases and all scenario pages.
- **Unlabeled controls:** 0; **clipped content:** 0 after the justified exclusion below.
- **Status:** all 261 matrix pages returned HTTP 200.
- **Console/network failures caused by the application:** 0 recorded in the matrix results.

### Accessibility defects found and fixed

1. **`target-size` (serious) — undersized inputs on `/fa/manage/compatibility/` and `/fa/growth/`.** Inputs without an explicit `type` attribute were 23 px tall, below the 24 px minimum target size. Fixed in `static_src/css/input.css` by extending the `min-height: 2.75rem` group to `.commerce-form input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"])`; rebuilt `static/dist/app.css` with `npm run build:css`.
2. **`link-in-text-block` (serious) — assistant citation URLs indistinguishable from surrounding text.** Citation links in `.check-list` had only a 2.75:1 color difference and no underline. Fixed by adding `.check-list a { text-decoration: underline; }` in `static_src/css/input.css` and rebuilding CSS.
3. **`listitem` (serious) — assistant chat objects rendered inside the flash-message list.** The assistant view passed chat messages under the context key `messages`, colliding with Django's `django.contrib.messages` context. This rendered `AIMessage` objects as `<li class="flash-item">` inside `<ul class="flash-list" role="status">`, which overrides the list role and also polluted chat pages with flash entries. Fixed by renaming the assistant context key to `chat_messages` in `apps/l3/assistant/views.py` and `templates/assistant/index.html`. Added regression assertion in `tests/test_a6_intelligence.py::test_assistant_views_guest_and_manage` (`chat-message` present, `flash-item` absent after posting).
4. **Test-script defect (not app):** compatibility submit locator matched multiple forms; fixed to `form:has(#compat-volume) button[type="submit"]`. A11y script speed was improved with per-context axe `addInitScript` and load-based navigation; no axe rules were disabled.

### Justified exception (not a suppression)

- **Clipping check excludes Django admin's `.visually-hidden thead` / screen-reader-only table headers.** Impact: visual-only clipping heuristic; these elements are intentionally hidden visually and exposed to assistive technology by Django admin's Bootstrap stylesheet. They are not visible content clipping and remain subject to axe checks. No axe rule was globally suppressed or ignored.

### Residual notes

- Django admin (`/admin/`) does not render the public skip link; keyboard focus indicators and focus order were still verified (no serious axe violations). This is a Django-admin framework limitation, not an A6 app route.
- Representative screenshots generated locally: `docs/reports/artifacts/a6-acceptance/a11y-final-screenshots/` (assistant conversation at 390/1440, compatibility result, growth dashboard, admin/compatibility 320, admin/growth 320, admin 390, assistant 390). Project `.gitignore` excludes `docs/reports/artifacts/**/*.png` (generated evidence kept out of Git); CI uploads the generated screenshots as workflow artifacts.
- Machine-readable evidence: `docs/reports/artifacts/a6-acceptance/a11y-results-a6-final.json` (includes route, language, viewport, violation count and details, overflow, unlabeled controls, clipping, keyboard checks, screenshot paths).

## 2. MFA browser workflow

Run with `tools/mfa_browser_check.mjs` against isolated PostgreSQL database `aip_mfa`, real Django runserver, `AIP_MFA_ENFORCED=true`, test-only credentials generated for this run, and test-only encryption keys. Result: **passed: true, 21 steps, 12 viewport cases, failures: []**.

| Area | Exact step(s) | Result |
| --- | --- | --- |
| Enrollment gating | `staff login redirects unenrolled owner to MFA setup`; `direct /admin/ access before enrollment is redirected`; `direct A6 management URL before enrollment is redirected` | Pass |
| Invalid/replayed/expired TOTP | `invalid TOTP code rejected (400)`; `expired TOTP code rejected`; `replayed TOTP code rejected`; `valid TOTP verifies session and lands on admin` | Pass |
| Enrollment and recovery codes | `valid TOTP confirmed enrollment and issued 10 recovery codes`; `recovery code accepted once`; `recovery codes regenerated (10 new codes; old invalidated)`; `duplicate recovery code rejected` | Pass |
| Direct URL protection | `direct protected admin URL requires MFA verification`; `direct A6 management URL requires MFA verification`; `owner reaches /admin/ after MFA verification`; `owner reaches A6 management pages after MFA verification` (3 routes) | Pass |
| Localized management paths | MFA browser directly verifies `/fa/manage/species/`, `/fa/manage/ai/`, `/fa/growth/` after verification; enforced middleware gate covers `/admin`, `/dashboard`, `/fa/manage/`, `/en/manage/`, `/fa/growth/`, `/en/growth/`, so knowledge/compatibility/SEO management routes are covered by the same prefix gate (`apps/l1/identity/middleware.py`, asserted for A6 paths in `tests/test_mfa.py`) | Pass |
| Role boundaries | `unenrolled staff blocked from administration; editor dashboard 403`; `owner reaches ...`; `support` growth access denied in browser E2E; owner-only AI config enforced | Pass |
| Customer routes and public indicators | `customer routes work and privileged routes return 403/redirect`; `anonymous dashboard 403; readyz exposes safe indicators only` (ready 200) | Pass |
| Operations/admin responsive | `authorized owner reads /operations/status/ (200) with safe indicators`; `admin and operations pages fit at 320/390/768/1440` (12 cases) | Pass |
| Logout/session invalidation | `logout invalidates verified session` | Pass |

- No TOTP secret, recovery code, or test password is written to `mfa-results-a6-final.json`, screenshots, console logs, or this report. The result JSON records step names, counts, URLs/statuses, and safe indicators only.
- Evidence: `docs/reports/artifacts/a6-acceptance/mfa-results-a6-final.json`; local generated screenshots `mfa-final-screenshots/` (`manage-ai-390.png`, `operations-status-390.png`) are excluded from Git by the project's PNG ignore rule and uploaded from CI as workflow artifacts.
- Note: `/fa/manage/ai/` is tested in the MFA workflow's responsive/admin cases and owner access; `a11y_check.mjs` additionally covers `/fa/manage/ai/` across all 9 viewports.
