# Aquatic Intelligence Platform

> **Status: Missions A1.1, A2, A3, and A4 implemented and locally verified; awaiting independent review.** The repository contains the A1 foundation, A1.1 corrections (Redis + PostgreSQL login throttling with fail-closed behavior, real-worker outbox evidence, PostgreSQL concurrency tests, `jobs` heartbeat ownership, production MFA exposure boundary), the A2 catalog foundation (catalog domain, dynamic attributes, secure media, staff admin workflows, bilingual Persian/English storefront, search/filter/sort/pagination, SEO, and browser E2E checks), the A3 inventory foundation (pooled and individually tracked stock, readiness and quantity invariants, idempotent reservations, commit/release, dispatch physical exit, zero-delta delivery, PostgreSQL triggers and concurrency evidence, capability-checked staff admin workflows, and expiry task), and the A4 commerce foundation (customer cart, idempotent checkout orchestration, immutable order snapshots, PaymentIntent/PaymentAttempt ownership, deterministic test-only provider, callback verification trigger, verified capture separated from stock commitment, settlement facts, customer and staff commerce UX). It is **not** a production-ready application: MFA is not implemented; production checkout and payments stay disabled until ODD-02/03/04/17/26/28 and provider contracts close; pricing, inventory valuation, returned-unit presence, held-stock loss resolution, and automatic unit selection remain open; and livestock, shipping, accounting, breeding, and AI modules are not implemented. Historical A0.4/A0.5 architecture closure packages recorded the documentary verdict READY FOR INDEPENDENT APPROVAL (documentation-only; implementation existed later). See [A1.1 Report](docs/reports/MISSION_A1_1_CORRECTIONS_REPORT.md), [A2 Report](docs/reports/MISSION_A2_CATALOG_FOUNDATION_REPORT.md), [A3 Report](docs/reports/MISSION_A3_INVENTORY_FOUNDATION_REPORT.md), [A4 Report](docs/reports/MISSION_A4_COMMERCE_FOUNDATION_REPORT.md), and [Master A1–A4 Verification Report](docs/reports/MASTER_A1_A4_VERIFICATION_REPORT.md).

Aquatic Intelligence Platform is an integrated aquatic commerce and intelligence platform. It is not a conventional aquarium store. It joins three layers in one product:

| Layer | Purpose |
| --- | --- |
| **1. Aquatic Store** | Online retail of Caridina shrimp, Neocaridina shrimp, Betta fish, decorated glass aquariums, and future equipment and accessories. Supports live-animal inventory, checkout, payments, shipping restrictions, customer accounts, and professional administration. |
| **2. Aquatic Intelligence** | Species profiles, a knowledge center, a deterministic aquarium compatibility engine, an aquarium planner, a controlled aquatic AI assistant, breeding and livestock information, and customer aquarium profiles. |
| **3. Aquatic Business OS** | Inventory, breeding, orders, business accounting, business intelligence, organic growth and SEO intelligence, customer management, and operational dashboards. |

The three layers share one Django-centered modular monolith. Modules have explicit boundaries and data ownership from the first commit.

## Main goals

- Sell live aquatic animals and aquariums safely, with auditable inventory and shipping restrictions.
- Give customers trustworthy aquatic guidance. Compatibility results come from deterministic rules, not from an AI model.
- Give the owner one operational system for stock, orders, breeding, finance, and growth.
- Stay economical to host and simple to operate. Start on one server with Docker Compose. Grow later without a rewrite.
- Support Persian (RTL) and English (LTR) as first-class languages.

## Planned technology direction

| Area | Direction | Status |
| --- | --- | --- |
| Language | Python 3.14.x | Implemented in A1: Python 3.14.11 (pinned in `.python-version`, `pyproject.toml`, `uv.lock`) |
| Framework | Django 6.1.x now, upgrade to Django 6.2 LTS on release | Implemented in A1: Django 6.1.4 |
| Database | PostgreSQL 18 | Implemented in A1: PostgreSQL 18.7 (Compose service `postgres`) |
| UI | Django Templates, HTMX, Alpine.js, Tailwind CSS | Implemented in A1: HTMX 2.0.11, Alpine.js CSP build 3.17.6, Tailwind CSS 4.3.5, esbuild 0.28.2 |
| Shared state | Redis for cache, rate-limit counters, and Celery broker only; sessions in PostgreSQL; no Redis distributed locks | Implemented in A1: Redis 8.2.13, redis-py 8.2.1; sessions use the PostgreSQL DB backend |
| Background jobs | Transactional outbox in PostgreSQL plus a worker and scheduler | Implemented in A1: Celery 5.7.0 worker and Beat, outbox models and commands |
| Deployment | Single VPS with Docker Compose; private ledger isolated by DB role now, separate process later | Development Compose stack implemented in A1; production deployment is not part of A1 |
| Mobile | Mobile is a first-class, purpose-designed surface (PRD-UX-04) with separate mobile/desktop budgets | Foundation shell is responsive and verified at 320/390/768/1440 CSS viewports; no dedicated mobile app |

Exact Python and npm dependency versions are pinned in `uv.lock` and `package-lock.json`. See [Developer Guide](docs/development/DEVELOPMENT.md) for setup and commands.

## Documentation

| Document | Purpose |
| --- | --- |
| [Product Baseline](docs/product/PRODUCT_BASELINE.md) | Requirements baseline, confirmed requirements, assumptions, and gaps |
| [System Architecture](docs/architecture/SYSTEM_ARCHITECTURE.md) | Main architecture document: modules, data ownership, workflows, security, deployment (version 1.4) |
| [ADR Index](docs/architecture/ADR_INDEX.md) | Architecture decision records and their status |
| [Open Decisions](docs/architecture/OPEN_DECISIONS.md) | Unresolved business and technical decisions |
| [Traceability Matrix](docs/architecture/TRACEABILITY_MATRIX.md) | Requirement to module, ADR, and verification mapping |
| [Threat Model](docs/architecture/THREAT_MODEL.md) | Assets, threat actors, scenarios, mitigations, residual risk |
| [Test Strategy](docs/architecture/TEST_STRATEGY.md) | Test architecture and critical invariants (INV-01..INV-33) |
| [Mission A0.5 Final Architecture Report](docs/reports/MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md) | Final consistency closure: repository verification, changes, dependency graph, identity, stock equations, state models, recovery, finance, outbox, private ledger, mobile, validation, risks, verdict |
| [Mission A0.4 Architecture Approval Package](docs/reports/MISSION_A0_4_ARCHITECTURE_APPROVAL_PACKAGE.md) | Previous approval evidence (preserved historical record) |
| [Mission A0.2 Final Architecture Closure Report](docs/reports/MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT.md) | Previous closure report (preserved historical record) |
| [Mission A0.1 Correction Report](docs/reports/MISSION_A0_1_CORRECTION_REPORT.md) | Earlier correction report (preserved historical record) |
| [Mission A0 Report](docs/reports/MISSION_A0_ARCHITECTURE_REPORT.md) | Earlier architecture report (preserved historical record) |
| [Diagrams](docs/architecture/diagrams/) | Mermaid source files for the architecture diagrams |
| [Developer Guide](docs/development/DEVELOPMENT.md) | Prerequisites, setup, environment, migrations, Compose, tests, quality checks, owner bootstrap, troubleshooting |
| [MFA and Access Control](docs/security/MFA_AND_ACCESS_CONTROL.md) | A5 TOTP MFA, recovery, superuser break-glass policy, unknown-payment resolution |
| [Production Operations](docs/operations/PRODUCTION_OPERATIONS.md) | Gunicorn runtime, secrets, DB roles, Celery policy, observability, feature gates |
| [Backup and Restore](docs/operations/BACKUP_AND_RESTORE.md) | Encrypted PostgreSQL/media backup, checksum, disposable restore evidence, key handling |
| [Incident Response](docs/operations/INCIDENT_RESPONSE.md) | Failure and recovery runbooks for DB, Redis, worker, scheduler, payments, MFA, secrets, HTTPS |
| [Staging Runbook](docs/operations/STAGING_RUNBOOK.md) | Isolated staging bring-up, health checks, backup smoke, rollback |
| [Master A1–A5 Hardening Report](docs/reports/MASTER_A1_A5_HARDENING_REPORT.md) | Audit closure, A5 implementation, exact checks, remaining blockers |
| [Mission A5 Staging Readiness Report](docs/reports/MISSION_A5_STAGING_READINESS_REPORT.md) | Staging readiness verdict, measurements, limitations, required decisions |
| [Operations Guide](docs/operations/OPERATIONS.md) | Health/readiness endpoints, Compose services, worker/scheduler heartbeats, outbox recovery, Redis degradation |
| [Mission A1 Foundation Report](docs/reports/MISSION_A1_FOUNDATION_REPORT.md) | A1 implementation, verification evidence, limitations, and acceptance verdict (historical) |
| [Mission A1.1 Corrections Report](docs/reports/MISSION_A1_1_CORRECTIONS_REPORT.md) | Throttling fallback, real-worker outbox, concurrency evidence, heartbeat ownership, `.gitignore`, MFA boundary, regression results |
| [Mission A2 Catalog Foundation Report](docs/reports/MISSION_A2_CATALOG_FOUNDATION_REPORT.md) | Catalog domain, database invariants, media, staff workflows, storefront, SEO, browser evidence, query quality, limitations, acceptance verdict |
| [Catalog Foundation Guide](docs/catalog/CATALOG_FOUNDATION.md) | Catalog ownership, data model, staff management, translations, media, public URLs, tests, deferred integrations |
| [Inventory Foundation Guide](docs/inventory/INVENTORY_FOUNDATION.md) | A3 inventory ownership, models, readiness and quantity invariants, reservation/commit/dispatch contracts, permissions, open decisions, tests |
| [Mission A3 Inventory Foundation Report](docs/reports/MISSION_A3_INVENTORY_FOUNDATION_REPORT.md) | A3 models, database guards, concurrency, migration, browser, and regression evidence |
| [Commerce Foundation Guide](docs/commerce/COMMERCE_FOUNDATION.md) | A4 ownership, cart/checkout/order/payment model, capture and stock-commit separation, test adapter isolation, customer/staff UX, production gates |
| [Mission A4 Commerce Foundation Report](docs/reports/MISSION_A4_COMMERCE_FOUNDATION_REPORT.md) | A4 implementation, verification, browser evidence, open decisions, limitations |
| [Master A1–A4 Verification Report](docs/reports/MASTER_A1_A4_VERIFICATION_REPORT.md) | Independent regression verification of A1.1, A2, A3, and A4 with exact commands and counts |

Architecture decision records are in [docs/architecture/ADRs/](docs/architecture/ADRs/).

## Current development stage

- **Done:** Mission A0 — architecture discovery, system design, and documentation baseline.
- **Done:** Mission A0.1 — consistency audit, critical risk corrections, and re-validation (documentation only).
- **Done:** Mission A0.2 — final architecture closure: critical corrections to ADR-004/009/010/011/012/013, cross-document consistency, mobile/currency/security closure, validation evidence, final report (documentation only).
- **Done:** Mission A0.4 — architecture approval package: dependency graph, inventory/livestock identity, payment/order state separation, financial trigger safety, outbox/event consistency, validation, self-critique, and readiness verdict (documentation only; no code).
- **Done:** Mission A0.5 — final architecture consistency closure: physical stock retained through capture, commitment, and packing; dispatch as the physical stock-exit event; single PaymentAttempt owner; order-paid at capture; settlement facts owned by payments; full movement table; validation, final report (documentation only; no code).
- **Done:** Mission A1 — engineering foundation: Django 6.1.4 + PostgreSQL 18.7 + Redis 8.2.13 + Celery 5.7.0, custom email-first user model, roles/capabilities, append-only audit log with PostgreSQL trigger, transactional outbox with retry/dead-letter/replay, observability health/readiness, bilingual RTL/LTR shell with CSP-safe HTMX/Alpine/Tailwind, Docker Compose development stack, Playwright browser checks, tests, CI workflow (local verification only; no commit/push).
- **Done:** Mission A1.1 — foundation corrections: PostgreSQL-backed login-throttle fallback with fail-closed behavior, real Celery-worker outbox integration evidence, PostgreSQL concurrency/stale-lease tests, `WorkerHeartbeat` moved to `jobs` with data-preserving reversible migrations, production `/admin/` MFA exposure boundary, `.gitignore` investigation, full regression.
- **Done:** Mission A2 — catalog foundation: catalog module in L2, hierarchical categories, product lifecycle and validated publication, bilingual translations, dynamic typed attributes with PostgreSQL constraints/triggers, secure local product media with public-access checks, staff admin workflows with capabilities/audit/outbox, public storefront listing/category/product/search/filter/sort/pagination/breadcrumbs/SEO in Persian RTL and English LTR, mobile-first viewport matrix checks, browser E2E workflow, tests, docs, CI updates (local verification only; no commit/push).
- **Done:** Mission A3 — inventory foundation: inventory module in L2, pooled and individually tracked stock, database-enforced readiness and bucket invariants, append-only movement ledger, atomic idempotent reservations with PostgreSQL locking, approved ADR-010 §7 reservation expiry with Beat task, commit/release/pack/dispatch/delivery semantics, staff RBAC admin workflows, real PostgreSQL migration reverse/reapply evidence, failure injection, concurrency tests, browser workflow with RTL/LTR viewport checks, docs, CI updates (local verification only; no commit/push).
- **Done:** Mission A4 — commerce foundation: customer cart (no stock reservation), idempotent checkout orchestration, immutable order snapshots and status history, PaymentIntent and single-owner PaymentAttempt via `payments.services.initiate`, deterministic test-only provider isolated from production, callback verification triggers, verified capture separated from stock commitment with `needs_stock_resolution` shortfall handling, provider settlement facts, customer order history/detail, capability-checked staff admin operations, real PostgreSQL transactional/concurrency tests, Playwright commerce E2E in Persian RTL and English LTR across 320..1440 viewports, migrations reverse/reapply evidence, docs, CI updates (local verification only; no commit/push).
- **Next:** independent architecture/engineering review of A1.1, A2, A3, and A4. Pricing, shipping, refunds/DOA, accounting, species, livestock, breeding, compatibility, and AI modules are not implemented; production checkout/payment flags remain false.

Open business decisions (shipping coverage, DOA policy, taxes, SMS provider, hosting budget, and others) are tracked in [OPEN_DECISIONS.md](docs/architecture/OPEN_DECISIONS.md). They must be resolved before the related feature slices are built.

## Project status

| Item | Status |
| --- | --- |
| Architecture documents | Updated for Mission A0.5 (SYSTEM_ARCHITECTURE version 1.4), preserved unchanged by A1 |
| Implementation readiness | A1.1 corrections, A2 catalog foundation, A3 inventory foundation, and A4 commerce foundation implemented and locally verified; awaiting independent review. See [A1.1 Report](docs/reports/MISSION_A1_1_CORRECTIONS_REPORT.md), [A2 Report](docs/reports/MISSION_A2_CATALOG_FOUNDATION_REPORT.md), [A3 Report](docs/reports/MISSION_A3_INVENTORY_FOUNDATION_REPORT.md), [A4 Report](docs/reports/MISSION_A4_COMMERCE_FOUNDATION_REPORT.md), and [Master A1–A4 Verification Report](docs/reports/MASTER_A1_A4_VERIFICATION_REPORT.md) |
| Application code | Foundation modules (`core`, `identity`, `audit`, `jobs`, `observability`), `media`, L2 `catalog`, `inventory`, `orders`, `payments`, L3 `cart`, `checkout`; excluded business modules not started |
| Deployment | Development Docker Compose stack only; no production deployment or deployment action performed |
| License | Not yet chosen (open decision ODD-13) |


## A5 production hardening note

A5 adds TOTP MFA, a Gunicorn non-root production image, isolated staging Compose/settings, encrypted PostgreSQL + media backup/restore verification, least-privilege PostgreSQL roles, Celery task limits/retries, safe operator observability, security/load procedures, and operational runbooks. Staging readiness is **not** public production approval: ODD-02, ODD-03, ODD-04, ODD-17, ODD-18, ODD-26 and ODD-28 still block real commerce/payment providers.


## Final staging acceptance (2026-12-18)

See `docs/reports/FINAL_STAGING_ACCEPTANCE_REPORT.md` and `docs/reports/MASTER_A1_A5_FINAL_VERIFICATION_REPORT.md`. Summary: full browser regression (shell/English-disabled, catalog, inventory, commerce, MFA) passed on A5 code; isolated staging Compose stack ran with non-root Gunicorn, internal PostgreSQL/Redis, migrations via least-privilege role, healthy Worker/Beat, Redis and worker degradation/recovery; independent backup key file and restore plus negative checks passed; real SQL role tests passed. Remote GitHub Actions was not executed and no commit/push/deploy occurred. Public production remains not approved.

## A6 intelligence layer note

A6 adds species profiles, Knowledge Center with review workflow and append-only revisions, the deterministic ADR-019 compatibility engine, owner-scoped aquarium profiles and planner, a central AI gateway with four read-only workflows, permission-filtered RAG with citations and prompt-injection controls, guest conversation handoff, SEO growth intelligence with human-approved suggestions, deterministic GSC test adapter, and the SEO learning assistant. Scientific review, live AI/GSC providers, and AI retention stay disabled by default (ODD-09/ODD-10). Reports: `docs/reports/MISSION_A6_INTELLIGENCE_IMPLEMENTATION_REPORT.md`, `A6_SECURITY_AND_RAG_AUDIT_REPORT.md`, `A6_BROWSER_AND_E2E_REPORT.md`, `MASTER_A5_A6_FINAL_VERIFICATION_REPORT.md`, `AIP_DISK_CLEANUP_REPORT.md`.

## A7 Business OS note

A7 adds the livestock passport, breeding management, DOA/support intake and review, a double-entry accounting ledger with reconciliation, deterministic reporting/BI with CSV/XLSX/PDF exports, and the owner private ledger isolation foundation (ADR-013). All policy-dependent behaviour stays gated: ODD-03 (DOA compensation), ODD-04 (tax), ODD-11 (retention), ODD-14 (private ledger domain), ODD-23 (revenue recognition), ODD-24 (valuation), ODD-25 (cost allocation), ODD-26 (multi-currency), ODD-27 (private ledger isolation stage). No private ledger domain models or demo data exist. Reports and verification evidence: `docs/reports/A7_*.md`, `docs/reports/MASTER_A7_FINAL_VERIFICATION_REPORT.md`, and acceptance closure evidence in `docs/reports/MASTER_A7_ACCEPTANCE_CLOSURE_REPORT.md`.

## A7 acceptance closure (2026-12-20)

A7 acceptance hardening adds a dedicated Playwright workflow (`tools/a7_browser_check.mjs`: 9 steps, 40 RTL/LTR viewport cases, 8 axe runs), true PostgreSQL two-thread concurrency tests, split-role private database isolation tests, a migration reverse/reapply drill, and query/export performance measurements. The closure verdict is **A7 IMPLEMENTED WITH EXPLICIT OWNER/RELEASE GATES**: technical acceptance passed, while ODD-03/04/11/14/23/24/25/26/27 and residual A6 container CVEs/production release approval remain explicit open gates. Remote CI run `50639020327` on commit `41491e1` completed with all four jobs successful (quality, catalog browser, MFA browser, container security). See `docs/reports/MASTER_A7_ACCEPTANCE_CLOSURE_REPORT.md` and the six detailed A7 acceptance reports. Public production remains not approved.
