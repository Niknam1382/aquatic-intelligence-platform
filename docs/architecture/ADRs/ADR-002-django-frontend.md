# ADR-002 — Django-centered frontend with HTMX and Alpine.js

- **Status:** Proposed (revised in Mission A0.1)
- **Date:** 2026-12-15

## Context

The storefront must be premium, fast, accessible, bilingual (RTL/LTR), and support dark/light mode. The mission prefers Django Templates, HTMX, Alpine.js, and Tailwind CSS. A separate frontend is allowed only with a demonstrated material advantage.

## Decision

Use **server-rendered Django Templates** with **HTMX** for partial updates and **Alpine.js** for local UI state. Use **Tailwind CSS** built with the standalone CLI, producing one small hashed stylesheet. Use Django 6.1 template partials for named fragments. Use a small set of small vanilla JS modules only where HTMX and Alpine are insufficient. No client-side router, no global store, no animation library (GSAP rejected).

**Mobile is a first-class surface (PRD-UX-04).** The mobile experience is purpose-designed, not a compressed desktop page. It has its own navigation, thumb-reachable purchase controls, touch-first galleries and filters, and phone-optimized cart and checkout. Mobile and desktop are separate acceptance targets with separate performance budgets (SYSTEM_ARCHITECTURE section 19.1 and TEST_STRATEGY mobile acceptance strategy). Premium visual quality must not be bought by degrading mobile performance.

## Alternatives considered

1. **Next.js or another SPA frontend plus Django API.** Rejected now. It adds a second deployment, a second auth/session model, API contract work, and more JavaScript. No current requirement (SEO-first content, checkout forms, admin dashboards) needs it.
2. **Django templates without HTMX.** Rejected: full page reloads for filters, cart, and admin inline actions are slower and cost more server bandwidth.
3. **Alpine-only reactive UI or a large client framework (Vue/React islands).** Rejected for the same payload and complexity reasons.

## Advantages

- One codebase, one auth and session system, one deployment.
- HTML-first pages give fast LCP and good crawlability for SEO.
- Small JavaScript payload supports the INP and JS budgets.
- HTMX partials can be reused by the admin dashboard.

## Disadvantages

- Highly interactive screens need careful partial design.
- Some UI polish (premium transitions) needs CSS discipline rather than a component library.
- HTMX and Alpine behavior needs discipline to stay accessible.

## Consequences

- UI component boundaries are defined as template partials and a small component library documented in the architecture.
- Progressive enhancement is required: core flows (browse, cart, checkout, forms) work with JavaScript disabled or failed.
- Every HTMX endpoint is a normal Django view with normal permission checks. No separate unauthenticated API.

## Security implications

- Server-side authorization stays in one place.
- Built-in CSP (Django 6.1) with nonces or hashes. No inline scripts; Alpine directives must work under CSP (CSP-compatible build documented at implementation).
- HTMX requests include CSRF tokens; CSRF protection is not disabled for them.

## Performance implications

- HTML responses are cacheable by fragment.
- JS budget is small and defined separately for mobile and desktop in the architecture. Tailwind purges unused classes.
- Mobile performance is measured on emulated and real phones under constrained network conditions, not inferred from desktop results.

## Operational implications

- No Node runtime in production. Tailwind CLI and JS bundling run at build time.

## Migration implications

- If an SPA is later needed for one screen, it can be added for that route with an API, without rewriting the storefront.

## Conditions that justify revisiting

- A measured interactive screen cannot meet INP ≤ 200 ms with HTMX and Alpine.
- A native or mobile app needs a stable JSON API (which can be added independently).
