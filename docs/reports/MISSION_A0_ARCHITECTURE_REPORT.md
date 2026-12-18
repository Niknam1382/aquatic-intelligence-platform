# Mission A0 — Architecture Report

- **Mission:** A0 — Establish the Architecture of Aquatic Intelligence Platform
- **Date:** 2026-12-15
- **Repository:** `aquatic-intelligence-platform`
- **Status:** Complete (documentation only); awaiting architecture review and acceptance
- **Not started:** Mission A1, application code, dependencies, infrastructure

---

## 1. Repository status and remote

- Local path: current workspace `D:\GitHub Desktop\aquatic-intelligence-platform`
- Remote `origin`: `https://github.com/Niknam1382/aquatic-intelligence-platform.git` (pre-existing, fetch and push URLs confirmed with `git remote -v`; `main` exists on the remote, matching local initial commit `9f68543`)
- Primary branch: `main`
- **GitHub integration:** `gh` CLI was not available (`command not found`), and no GitHub app integration tool is present in this environment. Repository creation or modification on GitHub was **not** performed. The remote already existed before this mission. Repository visibility ("public") could not be verified from this environment.
- Existing files preserved: `.gitattributes` was left unchanged. The placeholder `README.md` (one heading line) was replaced with the project README, as required by deliverable J.
- Prior PRD: none was present in the workspace (only a placeholder README and `.gitattributes`). `docs/product/PRODUCT_BASELINE.md` was created and is labeled a requirements baseline, not an approved PRD.

## 2. Branch and Git state

- Branch: `main`, tracking `origin/main`, 1 commit ahead of remote after staging the new files.
- Changes are **not committed and not pushed** unless the owner asks. At the time of this report, files are present in the working tree; run `git status` to see the current state.

## 3. Files created or modified

Created:

```text
.gitignore
docs/product/PRODUCT_BASELINE.md
docs/architecture/SYSTEM_ARCHITECTURE.md
docs/architecture/ADR_INDEX.md
docs/architecture/OPEN_DECISIONS.md
docs/architecture/TRACEABILITY_MATRIX.md
docs/architecture/THREAT_MODEL.md
docs/architecture/TEST_STRATEGY.md
docs/architecture/diagrams/01-system-context.mmd
docs/architecture/diagrams/02-container-runtime.mmd
docs/architecture/diagrams/03-module-architecture.mmd
docs/architecture/diagrams/04-data-relationships.mmd
docs/architecture/diagrams/05-order-payment-workflow.mmd
docs/architecture/diagrams/06-deployment-topology.mmd
docs/architecture/diagrams/07-ai-rag-flow.mmd
docs/architecture/ADRs/ADR-000-version-selection.md
docs/architecture/ADRs/ADR-001-modular-monolith.md
docs/architecture/ADRs/ADR-002-django-frontend.md
docs/architecture/ADRs/ADR-003-postgresql-data-ownership.md
docs/architecture/ADRs/ADR-004-module-communication.md
docs/architecture/ADRs/ADR-005-background-jobs.md
docs/architecture/ADRs/ADR-006-redis-cache-state.md
docs/architecture/ADRs/ADR-007-authentication-user-model.md
docs/architecture/ADRs/ADR-008-bilingual-url-content.md
docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md
docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md
docs/architecture/ADRs/ADR-011-payment-boundaries.md
docs/architecture/ADRs/ADR-012-financial-ledger.md
docs/architecture/ADRs/ADR-013-owner-private-ledger-isolation.md
docs/architecture/ADRs/ADR-014-ai-provider-secrets.md
docs/architecture/ADRs/ADR-015-rag-permission-retrieval.md
docs/architecture/ADRs/ADR-016-media-storage-abstraction.md
docs/architecture/ADRs/ADR-017-deployment-topology.md
docs/architecture/ADRs/ADR-018-observability-audit.md
docs/architecture/ADRs/ADR-019-deterministic-compatibility.md
docs/architecture/ADRs/ADR-020-content-approval-workflow.md
docs/reports/MISSION_A0_ARCHITECTURE_REPORT.md
```

Modified:

```text
README.md  (placeholder replaced with project README)
```

Temporary, not part of the repository: `tmp/validate_a0.py` (validation script, gitignored and removed after use).

No Django project, models, migrations, endpoints, frontend components, payment code, infrastructure files, or dependency installs were created.

## 4. Architecture selected

Django-centered modular monolith:

- **Runtime:** Python 3.14.x, Django 6.1.x with a planned upgrade to Django 6.2 LTS (April 2027), PostgreSQL 18 [ADR-000]. Verified 2026-12-15 against djangoproject.com, the Django 6.0/6.1 docs, devguide.python.org, and postgresql.org.
- **Modules:** ~31 Django apps in layers L0–L5 with an ownership table and allowed-import contract checked by import-linter. Includes all mission-listed functional areas: identity, customers, catalog/product attributes, inventory, livestock, breeding, cart, checkout, orders, payments, shipping, promotions, reviews, notifications, support/DOA, cms, media, knowledge, species, compatibility, aquariums, assistant (gateway, conversations, RAG), seo, accounting, private_ledger, reporting, admin_console, audit, core, jobs, observability.
- **Frontend:** Django Templates + HTMX + Alpine.js + Tailwind CSS, server-rendered, progressive enhancement, CSP-compatible JS, dark/light themes, RTL/LTR [ADR-002].
- **Async:** transactional outbox in PostgreSQL + Celery worker and Beat with Redis broker; Redis for cache, rate-limit counters, and broker; sessions in PostgreSQL [ADR-004, 005, 006].
- **Deployment:** one VPS, Docker Compose (caddy, web, worker, scheduler, postgres, redis), with defined scaling triggers and growth steps [ADR-017].
- **Integrations:** payment adapter abstraction (Zarinpal capabilities verified from official docs; BalePay docs not confirmed and marked open), storage abstraction, OpenAI-compatible AI gateway with encrypted secrets and no write access to commerce or finance.

## 5. Major decisions and why

| Decision | Reason |
| --- | --- |
| Modular monolith | Small team, one VPS, atomic transactions across checkout; boundaries plus import checks give maintainability without distributed-system cost |
| Django 6.1 now, 6.2 LTS before launch | Built-in CSP, template partials, Tasks framework; LTS window April 2027–April 2030; Python 3.14 chosen for stable library support |
| Explicit translation tables, `/fa` `/en` prefixes | Per-language slugs, review metadata, SEO; disabling English is a routing/config gate and preserves data |
| Typed attribute tables, not JSON | Commercial fields stay columns; attributes typed, validated, filterable |
| Row-locked reservations + append-only stock ledger + constraints | Database-enforced no-oversell invariant and full audit trail |
| Outbox + idempotent consumers | Reliable async effects without a message broker; failures are visible and retried |
| Payment adapter + server verify + idempotency | Two candidate gateways, provider toggles, no trusting callbacks |
| Double-entry append-only business ledger | Deterministic finance, reversal-based corrections, idempotent posting |
| Private ledger in separate database + role | Real privilege boundary at modest cost; excluded from AI, search, reporting, demo |
| AI read-only with SQL-scoped retrieval and encrypted keys | Enforces the no-modification rule and permission-aware context |
| Deterministic compatibility engine, versioned rules | Animal welfare, traceability, AI explains but cannot decide |
| Content approval workflow | Reviewed knowledge, no silent AI content or slug changes |

## 6. Alternatives rejected

- Microservices, Kubernetes, event sourcing, CQRS — operational cost with no measured need.
- Next.js or SPA frontend — second deployment and auth model, larger JS payload, no demonstrated benefit.
- Django 5.2 LTS as primary — viable fallback, but lacks built-in CSP and template partials.
- PostgreSQL 19 — released two weeks before the check, no patch history.
- JSON-based catalog specs / all-translated-columns tables — weak constraints and slug/indexing problems.
- Redis reservations or Redis sessions — Redis is an accelerator only; state loss would corrupt stock or lock users out.
- Direct model imports or Django signals as primary cross-module mechanism — hidden coupling, unreliable delivery.
- Django Tasks framework as sole job engine — newer operational tooling than Celery; revisit later.
- Single-entry accounting or mutable financial rows — no balance guarantee, weaker audit.
- Logical-only private ledger separation — rejected for stronger DB-level isolation.
- External vector DB / external PIM / frameworks-to-be-named — cost and sync complexity; PostgreSQL suffices initially.
- GSAP and animation libraries — payload and CSP cost without proven need.

## 7. Module boundaries and data ownership highlights

- One owner and one writer per entity group (ownership table in SYSTEM_ARCHITECTURE section 7.1).
- `checkout` orchestrates downward; `orders`, `payments`, `inventory`, `shipping` never import `checkout` or each other's write paths.
- `inventory` is the single source of sellability; `breeding` creates stock only through inventory intake.
- `species` is the single source of biological facts; catalog, knowledge, compatibility, planner, assistant, and passport read by reference.
- `seo` owns metadata and redirects; content modules own their slugs and content; AI SEO suggestions never write published content.
- `assistant` has no write service handles into commerce, finance, or settings.
- No circular dependencies; `aquariums` calls `compatibility` with plain values and `compatibility` imports only `core` and `species`.

## 8. Critical transaction and security decisions

- Checkout: one transaction for re-price, reserve (row locks, sorted IDs), promotion lock, order creation, payment intent, outbox rows.
- Payment verification: server-to-server verify, amount/currency match, intent row lock, duplicate callback no-op, unique provider reference, one transaction for payment + order paid + stock sale commit.
- Late payment after reservation expiry: order `needs_stock_resolution`, never negative stock, owner alert.
- Reservation expiry job (default TTL 20 min, assumption A-03), idempotent, plus cart-level expiry check.
- Accounting posting via idempotent outbox handler with unique source key, daily reconciliation check.
- Private ledger: separate DB `aip_private`, separate role, separate module, owner capability, recent password re-authentication, audit without amounts, separate backup key.
- Controls documented for auth MFA, CSRF, CSP, XSS, uploads, secrets encryption, rate limiting, payment callbacks, account isolation, AI retrieval, backups, restore testing. Threat model has 25 concrete scenarios with residual risk.

## 9. Open business and technical decisions

22 decisions are recorded in [OPEN_DECISIONS.md](../architecture/OPEN_DECISIONS.md): the 15 from the mission brief (ODD-01 to ODD-15 with mapping) plus 7 discovered: brand name/domain (ODD-16), currency unit IRR/IRT (ODD-17), BalePay official capabilities (ODD-18), missing-translation fallback (ODD-19), transactional email provider (ODD-20), search implementation (ODD-21), audit retention/access (ODD-22).

Blocking classification:
- Accept ADR-000 to start Mission A1.
- Release-blocking: ODD-01, ODD-02, ODD-04, ODD-05 (for phone verification), ODD-06, ODD-07, ODD-12, ODD-16, ODD-17, ODD-19, ODD-20.
- Priority B gates: ODD-03, ODD-09, ODD-10, ODD-11, ODD-14.
- Deferrable: ODD-13, ODD-15, ODD-18 (BalePay adapter only), ODD-21, ODD-22.

## 10. Validation checks executed (actual results)

Environment: Python 3.12.0 and Node v24.21.0 present; `mmdc` (Mermaid CLI) and `gh` not installed. No dependency was installed for validation.

| Check | Executed | Result |
| --- | --- | --- |
| Git status, remotes, branch, log | Yes | `main` tracks `origin/main`, remote confirmed, clean baseline before changes |
| Workspace inventory (files present, prior PRD) | Yes | Only placeholder README and `.gitattributes`; no PRD |
| Authoritative version research (Django, Python, PostgreSQL) | Yes, 2026-12-15 | Sources and dates recorded in ADR-000 and ADR-011 |
| Zarinpal documented capabilities | Yes, 2026-12-15 | Request/verify/callback/sandbox/refund docs found; recorded in ADR-011 |
| BalePay official documentation | Attempted | Official merchant docs not confirmed; recorded as open ODD-18 |
| Automated documentation checks (Python script): local links, anchors, code fences, table pipe consistency, leftover markers | Yes | First run: 4 errors (2 real document issues, 2 checker bugs). After corrections, second run: 1 remaining report from the same checker false positive on crow's-foot braces. A corrected erDiagram check then confirmed 0 document errors. Details in section 11. |
| Requirement traceability coverage | Yes | 78 requirement IDs in baseline, 78 rows in matrix, sets equal |
| Open decision references | Yes | 22 defined, none referenced but undefined |
| ADR link and section completeness | Yes | 21 ADR files, all references resolve, all required ADR sections present in each file |
| Module term coverage check (mission module names) | Yes | No warnings on final run |
| Mermaid diagrams installed-syntax validation (`mmdc`) | No | Tool not installed; not installed on purpose. Only structural checks executed: diagram type line, arrow operators, balanced brackets/quotes, subgraph/end balance, no tabs/fences. |
| Git remote push | No | Not requested and not performed |

## 11. Documentation or diagram errors found and corrected

1. **Correction during authors: dependency table typo** in SYSTEM_ARCHITECTURE (a malformed payments row plus a correction paragraph). Replaced with the correct `payments` row and removed the paragraph.
2. **Inconsistent SEO ownership** between ADR-000/ADR-009 wording and the module catalogue (catalog vs seo storing SEO fields). Corrected ADR-009 to match the architecture: content modules own slugs/content; `seo` owns `SeoMetadata`.
3. **Cycle risk `aquariums` ↔ `compatibility`**: tightened the dependency table so `compatibility` depends only on `core` and `species`.
4. **Markdown table break**: `` `|safe` `` inside a table cell created an extra column in SYSTEM_ARCHITECTURE section 17. Replaced with `safe filter` wording.
5. **Validation script bugs (not document bugs):** same-file anchor lookup used an unresolved path; erDiagram brace check counted crow's-foot `}o--` tokens. Fixed in the validation script and re-run.
6. **README anchor** updated from `#21-...` to `#24-architecture-readiness-verdict` after final section numbering.
7. **Broken README link** to the mission report was flagged on the first validation run; resolved by creating this report, then re-validated.

Final validation state: all 30 markdown files checked with 0 link, anchor, fence, table, or marker errors and 0 warnings (after the report was added); 78/78 requirements traced; 22/22 open decisions defined; 21 ADR files validated for links and required sections. The only remaining checker message was the erDiagram crow's-foot brace false positive; a corrected check of `04-data-relationships.mmd` found all 36 relationship lines in valid crow's-foot form and no stray braces. The temporary validation script was removed after the run.

## 12. What could not be validated

- Mermaid diagram rendering/syntax with an official parser: `mmdc` is not installed and no package was installed. Only structural checks were done. The owner should render the `.mmd` files in a Mermaid-capable viewer before implementation.
- GitHub repository visibility and settings: no GitHub integration or `gh` CLI available. Remote existence and URL verified only by local Git.
- Framework/provider behavior claims: only verified against documentation on 2026-12-15; nothing was executed against Django, PostgreSQL, Zarinpal, BalePay, or any LLM provider.
- Markdown rendering in a specific renderer (GitHub) was not checked by rendering; only link/anchor/table/fence checks were executed.

## 13. Remaining assumptions

Assumptions A-01 to A-15 in SYSTEM_ARCHITECTURE section 18: Persian default language; missing-translation 404; 20-minute reservation TTL; guest AI limit with IP throttle; private DB on same server; PostgreSQL FTS initially; reviews moderated and one per customer per product; email/password launch login; integer minor-unit money with configured currency; single owner account; public-by-default media; at-least-once outbox; unpublished content removed from AI index; operational timing defaults; no Node runtime in production.

## 14. Architecture readiness verdict

**READY WITH CONDITIONS.** Architecture documents are complete and consistent. Implementation can start on foundation work after review accepts the ADRs (especially ADR-000), while the listed business decisions must be resolved before their feature slices go to production. Details and conditions are in SYSTEM_ARCHITECTURE section 24.

## 15. Recommended next mission

**Architecture review** (owner and technical lead): accept or revise ADR-000 to ADR-020, confirm assumptions A-01 to A-15, and assign owners and target dates to ODD-01 to ODD-22, starting with the release-blocking ones.

Then **Mission A1 — Foundation**: repository code skeleton, environment settings, Docker Compose development, CI with import-linter and tests, custom user model first, and foundation modules (core, audit, jobs, observability, media base). No Mission A1 work has been started.
