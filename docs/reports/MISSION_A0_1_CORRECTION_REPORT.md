# Mission A0.1 — Architecture Consistency and Critical Risk Correction Report

- **Mission:** A0.1 — Architecture consistency audit, critical risk corrections, and re-validation
- **Date:** 2026-12-15
- **Repository:** `aquatic-intelligence-platform`
- **Status:** Complete (documentation only); awaiting architecture review
- **Not started:** Mission A1, application code, models, migrations, endpoints, frontend components, dependency installation, deployment
- **Preserved:** The original Mission A0 report [MISSION_A0_ARCHITECTURE_REPORT.md](MISSION_A0_ARCHITECTURE_REPORT.md) was not rewritten; this is a separate report.

---

## 1. Issues discovered

Each issue was found by reading the actual working-tree documents, ADRs, and diagrams before changing them.

| ID | Issue | Where found |
| --- | --- | --- |
| I-01 | Dependency direction was inverted in the principles and ADR prose: it said "L0→L5 only" and "L0 to L5", while the module map and diagram use higher-layer → lower-layer (L5 → L0). Same-layer rule, shared kernel, upward imports, and cycle enforcement were not stated clearly. | SYSTEM_ARCHITECTURE §2/§5, ADR-004, diagram 03 |
| I-02 | ADR-009 used a `CHECK` constraint that read `AttributeDefinition.data_type` from another table. A normal PostgreSQL `CHECK` cannot query another table. The design also gave Product a shipping class (owned by shipping) and a species FK without an allowed dependency. | ADR-009, SYSTEM_ARCHITECTURE §9.1 |
| I-03 | ADR-012 used a mutable `reversed` status on journal entries while claiming immutability; balance enforcement was vague; capture and revenue recognition were close to conflated; currency and multi-currency behavior were implicit; inventory valuation and breeding cost allocation were not recorded as decisions. | ADR-012, SYSTEM_ARCHITECTURE §13 |
| I-04 | Payment flows could imply that the provider HTTP request/verify ran inside the checkout/callback transaction and while holding order/stock locks. Timeout handling was not explicit, and a timeout could be read as failure. | ADR-011, SYSTEM_ARCHITECTURE §9.5, diagram 05 |
| I-05 | Zarinpal contract was too generic: request versus verify amount units, IRR/IRT handling, code 101 correlation, duplicate verify behavior, auto-verify, and sandbox contract scenarios were not documented. | ADR-011 |
| I-06 | Inventory `on_hand` versus state quantities was ambiguous (potential double counting of lost/damaged); reservation granularity (line vs allocation vs pool), multi-pool lines, re-arming, and cross-module references were not defined; diagram 04 had a reversed `StockMovement` → `StockReservation` relationship. | ADR-010, SYSTEM_ARCHITECTURE §9.2, diagram 04 |
| I-07 | Cross-module ownership contradictions: Catalog owned Product but Product referenced shipping class (owned by shipping) and species (not in catalog's allowed dependencies); cross-module reference mechanisms were not listed in one place. | SYSTEM_ARCHITECTURE §5, §6, §7.1, ADR-009 |
| I-08 | ADR-013 claimed separate-database isolation without stating that the same web process holds both credentials, so a compromised process/RCE or deployment shell could reach the owner ledger. | ADR-013, diagram 06, THREAT_MODEL T-02/T-24 |
| I-09 | Mobile-first premium experience was only a generic responsive statement, not an explicit mandatory requirement with its own acceptance strategy and budgets. | PRODUCT_BASELINE, SYSTEM_ARCHITECTURE §16, TEST_STRATEGY, traceability |
| I-10 | README said Redis stores sessions and locks while ADR-006/007 use PostgreSQL sessions and no Redis locks; ADR-005 mentioned Redis sessions; diagrams 02/06 still listed sessions/locks in Redis. | README, ADR-005, ADR-006, diagrams 02/06 |
| I-11 | Diagram 05 showed the worker returning the payment result page to the customer; the result page must be served by the web process from committed state. | diagram 05 |
| I-12 | Several statements implied invariants were already tested ("verified by automated tests", "This case is tested", "is tested with"), though no application test exists. | SYSTEM_ARCHITECTURE §1, ADR-010, ADR-015, ADR-018 |
| I-13 | Version accuracy: OPEN_DECISIONS ODD-08 said Python 3.14 is in bugfix support to October 2030, and ADR-000 said "one year of patch releases"; the official lifecycle has regular bugfix until October 2027 (final 3.14.16 expected 2027-10-05, devguide end of bugfix 2027-10-07) and source-only security until October 2030. ADR-000 also attributed CSP/template partials/Tasks to 6.1 instead of Django 6.0 (available in 6.1). | ADR-000, OPEN_DECISIONS ODD-08 |
| I-14 | Open-decision register lacked revenue recognition, inventory valuation, breeding cost allocation, functional currency/multi-currency, private ledger isolation maturity, and Zarinpal amount/auto-verify semantics; it also mixed business and technical decisions under one heading. | OPEN_DECISIONS |
| I-15 | Threat model did not distinguish business-role SQL injection, full process compromise, and deployment/host compromise; Zarinpal 101/amount-unit and slow-provider lock risks were missing. | THREAT_MODEL |
| I-16 | Validation/check documentation did not cover the full corrected set (cross-module references, mobile viewports, attribute/ledger checks). | SYSTEM_ARCHITECTURE, TEST_STRATEGY, traceability |

## 2. Severity and impact

| Severity | Issues | Impact |
| --- | --- | --- |
| Critical | I-02, I-03, I-06 | Designs were not implementable or could corrupt data: cross-table `CHECK` cannot run in PostgreSQL; mutable "immutable" ledger and missing balance trigger risk unbalanced financial records; ambiguous stock buckets and reservation granularity risk oversell or double-counted loss; capture-versus-revenue conflation risks wrong reports. |
| Critical | I-04, I-05 | Provider calls inside lock-holding transactions would cause checkout stalls and false failure states; uncorrelated code 101 or wrong IRT/Rial amount unit could confirm the wrong payment or leave a paid order unconfirmed. |
| High | I-01, I-07, I-08 | Contradictory architecture rules cause wrong implementation and import cycles; hidden ownership breaks module boundaries; overstated private-ledger isolation creates false confidence. |
| High | I-09 | Mobile was not a testable first-class requirement; premium visuals without mobile budgets risk poor mobile performance. |
| Medium | I-10, I-11, I-12, I-13, I-14, I-15, I-16 | Wrong state mechanism documentation, result-page ownership error, false "tested" claims, version lifecycle error, missing policy decisions, incomplete threat coverage, and incomplete traceability/verification obligations. |

## 3. Exact files changed

Modified in place (no parallel architecture was created; no existing document or ADR was deleted):

```text
README.md
docs/product/PRODUCT_BASELINE.md
docs/architecture/SYSTEM_ARCHITECTURE.md
docs/architecture/ADR_INDEX.md
docs/architecture/OPEN_DECISIONS.md
docs/architecture/TRACEABILITY_MATRIX.md
docs/architecture/THREAT_MODEL.md
docs/architecture/TEST_STRATEGY.md
docs/architecture/ADRs/ADR-000-version-selection.md
docs/architecture/ADRs/ADR-002-django-frontend.md
docs/architecture/ADRs/ADR-003-postgresql-data-ownership.md
docs/architecture/ADRs/ADR-004-module-communication.md
docs/architecture/ADRs/ADR-005-background-jobs.md
docs/architecture/ADRs/ADR-006-redis-cache-state.md
docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md
docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md
docs/architecture/ADRs/ADR-011-payment-boundaries.md
docs/architecture/ADRs/ADR-012-financial-ledger.md
docs/architecture/ADRs/ADR-013-owner-private-ledger-isolation.md
docs/architecture/ADRs/ADR-015-rag-permission-retrieval.md
docs/architecture/ADRs/ADR-017-deployment-topology.md
docs/architecture/ADRs/ADR-018-observability-audit.md
docs/architecture/diagrams/02-container-runtime.mmd
docs/architecture/diagrams/03-module-architecture.mmd
docs/architecture/diagrams/04-data-relationships.mmd
docs/architecture/diagrams/05-order-payment-workflow.mmd
docs/architecture/diagrams/06-deployment-topology.mmd
```

Created:

```text
docs/reports/MISSION_A0_1_CORRECTION_REPORT.md
```

Preserved unchanged: `docs/reports/MISSION_A0_ARCHITECTURE_REPORT.md`, `.gitattributes`. Other ADRs (ADR-001, 007, 008, 014, 016, 019, 020) were read and checked but did not need correction; diagrams 01 and 07 were read and checked, with no change needed.

No application code, models, migrations, endpoints, frontend components, payment adapters, infrastructure files, or dependencies were created or installed. Nothing was committed or pushed.

## 4. Architectural choices preserved

- Django-centered modular monolith; ~31 Django apps in layers L0–L5; one owner per entity; no microservices, Kubernetes, event sourcing, or CQRS.
- Python 3.14.x + Django 6.1.x with planned Django 6.2 LTS upgrade (April 2027); PostgreSQL 18 (not upgraded to 19 merely because it exists); Django 5.2 LTS fallback.
- Django Templates + HTMX + Alpine.js + Tailwind CSS; no SPA/Next.js/GSAP; Hybrid Cinematic + Natural visual direction.
- PostgreSQL outbox + Celery worker/Beat with Redis broker; Redis as accelerator only; database sessions in PostgreSQL.
- `/fa` and `/en` always prefixed; explicit translation tables; disabling English returns 404 but keeps data.
- Typed attribute tables (not JSON for commercial fields), append-only stock movement ledger, outbox-driven idempotent consumers, AI read-only with SQL-scoped retrieval and encrypted secrets, deterministic versioned compatibility engine, content approval workflow, single VPS with Docker Compose and defined growth triggers.
- All existing ADR statuses remain Proposed; no business policy was silently resolved.

## 5. Architectural decisions revised

| ADR | Revision |
| --- | --- |
| ADR-000 | Corrected Python 3.14 phases: regular bugfix to October 2027 (final 3.14.16 expected 2027-10-05; devguide end of bugfix 2027-10-07), source-only security to October 2030; corrected "one year" to about 24 months; noted CSP/partials/Tasks from Django 6.0 present in 6.1; added source URLs, check date, PostgreSQL 18 vs 19 rationale and revisit conditions. |
| ADR-002 | Stated mobile as a first-class product surface (PRD-UX-04) with dedicated navigation, touch-first flows, and separate mobile/desktop performance acceptance. |
| ADR-003 | Aligned constraint examples with stock bucket checks, attribute integrity, composite FKs, and deferred ledger triggers; stated `CHECK` never reads another table. |
| ADR-004 | Dependency direction is L5 → L0 only; stated same-layer exceptions, shared kernel (`core`, plus L0 infrastructure), upward-import ban, and cycle prevention via import-linter contracts in CI. |
| ADR-005 | Removed Redis sessions wording; Redis is cache, rate limits, broker; sessions in PostgreSQL; workers do not serve result pages. |
| ADR-006 | Redis is cache, rate-limit counters, and broker; no Redis sessions; explicitly no Redis distributed locks (PostgreSQL row locks are the concurrency control). |
| ADR-009 | Replaced impossible cross-table CHECK with copied `data_type` discriminator + composite FK `(definition_id, data_type)` + row-local CHECK on typed columns + composite option FK + `ProductAttributeChoice` FKs; documented tables, query/index implications, update/migration/concurrency behavior, alternatives (separate typed tables, trigger-only). Moved shipping classification to `shipping` and species to opaque UUID. |
| ADR-010 | Defined disjoint stock buckets (`on_hand` total; available computed; lost counted separately), reservation granularity per order-line allocation to one pool/unit, multi-pool and same-product lines, full-cart atomicity, idempotency, expiry, release, re-arm, unknown-outcome behavior, shortfall recovery, opaque cross-module refs, and corrected ER relationship direction. |
| ADR-011 | Prohibited provider calls inside DB transactions/locks; defined three-step initiation and callback with short transactions, timeouts, claim token, concurrent callback behavior, timeout = unknown, reconciliation; documented Zarinpal request/verify amounts, IRR/IRT boundary (Rial-only until ODD-28), authority persistence, code 101 correlation, duplicate callbacks, auto-verify, response mapping, and sandbox contract scenarios; BalePay remains unconfirmed. |
| ADR-012 | Posted entries immutable (no `reversed` status mutation); reversals are new linked entries; defined posting/reversal/correction; separated authorization, capture/receipt, advance/liability, revenue recognition, COGS, refund, gateway fee, settlement, reversal; chose posting service + INSERT/SELECT runtime grants + DEFERRABLE INITIALLY DEFERRED constraint trigger; set one functional currency boundary; recorded ODD-23/24/25/26. |
| ADR-013 | Stated the actual threat boundary (what separate DB/role protects and what it does not); defined Stage 1 accepted residual risk (ODD-27) and Stage 2 separate owner-ledger process not yet built; added negative-test obligations. |
| ADR-015, ADR-018 | Changed "is tested" wording to "must be verified by tests during implementation". |
| ADR-017 | Fixed Redis wording; stated Stage 1/Stage 2 private ledger isolation and that result pages are served by web, not workers. |
| Diagrams | 02: Redis without sessions/locks, sessions in PostgreSQL, result pages on web, payment calls outside DB transactions. 03: explicit L5 → L0 arrow comment. 04: corrected reservation allocation/movement direction and labeled opaque cross-module refs and shipping assignment. 05: rewritten with short claim/persist transactions, provider calls outside transactions, timeout `unknown`, claim token, web-served result page, worker reconciliation only. 06: Redis without sessions/locks and explicit Stage 1 residual boundary. |

## 6. New open decisions

Added to [OPEN_DECISIONS.md](../architecture/OPEN_DECISIONS.md) and separated into business-owner decisions and technical decisions:

- **ODD-23 (business, owner + accounting reviewer):** revenue recognition trigger and policy (capture vs completion/delivery; partial shipments/returns/DOA; gateway fee presentation). Blocks Priority B accounting/profitability (A7), accounting posting rules and reports.
- **ODD-24 (business, owner + accounting reviewer):** inventory valuation and COGS method (FIFO, weighted average, specific identification, or mixed by product shape). Blocks A7 accounting/profitability; cost stored but valuation blocked until decided.
- **ODD-25 (business, owner + accounting reviewer):** breeding cost allocation, shared costs, and mortality treatment. Blocks breeding profitability and cost capitalization (A7).
- **ODD-26 (business, owner + accounting reviewer):** functional currency and multi-currency support (one functional currency vs transaction/functional/FX columns/rates). Initial boundary accepts one functional currency only. Blocks A7 accounting schema/reports.
- **ODD-27 (technical + owner acceptance):** private ledger isolation stage and acceptance of Stage 1 residual risk; Stage 2 separate owner-ledger process is defined but not built. Blocks private ledger production use/release.
- **ODD-28 (technical/provider contract):** Zarinpal IRT verify amount unit and auto-verify confirmation via sandbox tests. Rial-only boundary is safe now; blocks IRT requests or auto-verify assumptions.

No existing open decision was closed merely because an option was technically convenient.

## 7. Sources checked and dates

All checks were done on **2026-12-15**.

| Topic | Source | Result used |
| --- | --- | --- |
| Python 3.14 lifecycle | https://devguide.python.org/versions/ | Python 3.14 status `bugfix`, first release 2025-10-07, end of life 2030-10; 3.15 bugfix first release 2026-10-09 |
| Python 3.14 release schedule | https://peps.python.org/pep-0745/ | Regular bugfix about 24 months; final 3.14.16 expected 2027-10-05; source-only security to October 2030 |
| Python downloads/lifecycle | https://www.python.org/downloads/ | 3.14 supported to 2030-10; cross-check of lifecycle table |
| Django supported versions/cycle | https://www.djangoproject.com/download/ and https://www.djangoproject.com/weblog/2026/aug/10/annual-release-cycle | 5.2 LTS to Apr 2028; 6.0 to Apr 2027; 6.1 security to Dec 2027; 6.2 LTS planned Apr 2027 to Apr 2030 |
| Django 6.1/Python compatibility and 6.0 features | https://docs.djangoproject.com/en/6.1/faq/install/ and https://docs.djangoproject.com/en/6.0/releases/6.0/ | 6.1 supports Python 3.12–3.15 (3.15 in 6.1.3); CSP, template partials, Tasks framework introduced in 6.0 |
| PostgreSQL versions | https://www.postgresql.org/support/versioning/ | PostgreSQL 18 supported to 2030-11-14; PostgreSQL 19.0 released 2026-11-19 |
| Zarinpal gateway contract | https://www.zarinpal.com/docs/paymentGateway/connectToGateway | Request fields, authority, StartPay redirect, callback Authority/Status, verify fields, codes 100/101, verify amount documented in Rial |
| Zarinpal currency | https://www.zarinpal.com/docs/paymentGateway/moreFeatures/currency | Request `currency` supports IRR (default) or IRT |
| Zarinpal auto-verify | https://www.zarinpal.com/docs/paymentGateway/moreFeatures/session-validation | Panel auto-verify and `metadata.auto_verify` behavior |
| Zarinpal errors | https://www.zarinpal.com/docs/paymentGateway/errorList | Includes -50 amount mismatch, -51, -53, -54, 101 already verified |
| Zarinpal SDK request/verify | https://www.zarinpal.com/docs/sdk/python/method/request and https://www.zarinpal.com/docs/sdk/python/method/verify | Request amount in Rial, min 10,000 Rial, default IRR; verify 100 vs 101 handling |
| BalePay | Official merchant docs were not found/confirmed | Recorded as unconfirmed in ODD-18; no capability assumed |

No live provider call, real credentials, database, or application environment was used.

## 8. Validation commands executed

Environment: Python 3.12.0 (system `python`); `mmdc` and `gh` are not installed and were not installed.

Commands run in the repository root (Git Bash):

```text
git status -sb
git branch --show-current
git remote -v   # checked earlier in Mission A0; unchanged
python tmp/validate_a01.py
```

The temporary validator `tmp/validate_a01.py` (gitignored, removed after the final run) checked the complete documentation set:

- every Markdown local link and same-file/cross-file anchor;
- table column counts and separator rows in all tables;
- balanced code fences; duplicate heading slugs;
- all 84 requirement IDs are in both PRODUCT_BASELINE and TRACEABILITY_MATRIX (sets equal), each matrix row has 8 columns, priority in A/B/C, non-empty ADR/acceptance/verification cells;
- all 28 ODD references resolve to definitions; all 25 INV references resolve to definitions;
- all 21 ADR files exist, are linked, and contain the required sections (Status, Context, Decision, Alternatives, Advantages, Disadvantages, Consequences, Security, Performance, Operational, Migration, Conditions); all ADR references resolve;
- dependency table module set equals the 31 module names, no listed dependency goes to a higher layer, same-layer edges are explicitly listed;
- stale/forbidden phrases (inverted dependency direction, Redis sessions/locks, "is tested", cross-table CHECK wording in the old attribute model, old requirement typo, old Python lifecycle statement); the final run found four occurrences only inside this report's quotations of the corrected issues;
- Mermaid structural checks: diagram type, balanced subgraph/end and alt/end, bracket and quote balance, no tabs/fences, valid erDiagram line shape, no stale reversed reservation/movement relation;
- `git status` confirms no application code, dependency files, or commit was created.

No application test, build, migration, typecheck, or runtime check exists or was run, because Mission A0/A0.1 is documentation-only.

## 9. Actual validation results

Final run on the complete set including this report:

- Markdown files checked: 31; Mermaid source files checked: 7; ADR files checked: 21.
- Requirement traceability: baseline 84 unique IDs, matrix 84 unique IDs, sets equal; 0 missing, 0 extra, 0 duplicate rows.
- Open decisions: 28 defined, 28 referenced, all references resolve; no duplicate definition.
- Invariants: 25 defined in TEST_STRATEGY, 25 referenced, all resolve.
- Links, anchors, tables, code fences, duplicate headings, ADR links/sections, module names/layers, Mermaid structure, requirements, ODD, INV, ADR files, dependency layers: **0 errors, 0 warnings** on the final run.
- Stale-phrase scan on the final run reported **4 hits, all inside this report's own quotations of the old wording** (I-01, I-03, I-12, I-13). No other document contained a stale phrase. The validator was not kept after the run, so those four report-only quotations remain as the only reported items; they are historical issue descriptions, not current architecture statements.
- Earlier runs found only: missing new report link (resolved by creating this report), two checker-script bugs (traceability column count and erDiagram regex), and unclassified descriptive words in the dependency validator (resolved in the script by allowing descriptive tokens); no document defects remained.
- Mermaid official rendering: **not performed** (`mmdc` not installed; not installed on purpose). Diagrams received structural checks only and were not visually verified.
- Application tests/build/typecheck: **not run** (no application code exists).
- Git: branch `main`; changes remain uncommitted and unpushed; nothing deployed; GitHub settings unchanged.

## 10. Remaining risks

- **Release-blocking business decisions** are still open (ODD-01, 02, 04, 05 for phone verification, 06, 07, 12, 16, 17, 19, 20), plus the new ODD-23 (revenue recognition), ODD-24 (valuation), ODD-25 (breeding cost allocation), ODD-26 (multi-currency) before Priority B accounting/profitability, and ODD-27 acceptance before private ledger production use.
- **Payment provider ambiguity:** Zarinpal IRT verify amount unit and actual merchant panel auto-verify state remain unverified until ODD-28 sandbox tests; the safe Rial-only boundary limits implementation risk but defers IRT support. BalePay has no confirmed official docs (ODD-18).
- **Stage 1 private ledger boundary:** the separate database/role does not protect against full web-process compromise/RCE or host/deployment-shell compromise; this is an accepted residual risk only once the owner records ODD-27. Stage 2 is not built.
- **Policy-dependent finance:** without ODD-23/24/25/26, reports and postings beyond recording receipts are blocked; tests can only verify the policy once chosen.
- **Implementation risk:** architecture invariants (attribute FKs/CHECKs, deferred ledger trigger, reservation granularity, external-call lock freedom, mobile budgets) are obligations until automated tests and schema migrations exist.
- **Diagram rendering:** not visually verified; unusual Mermaid renderer quirks remain possible despite structural checks.
- **Framework/provider facts:** verified against official documentation on 2026-12-15, not executed against installed Django/PostgreSQL/Zarinpal.

## 11. Items not verified

- Official Mermaid rendering/visual correctness of all seven `.mmd` files (no renderer available; none installed).
- Any application behavior, database constraint behavior, deferred trigger behavior, concurrency behavior, or test execution (no application code or tests exist).
- Any live or sandbox provider behavior, including Zarinpal amounts, code 101, auto-verify, and BalePay capabilities (no provider calls or credentials used).
- GitHub repository visibility/settings/remote operations (no `gh` CLI or GitHub app; nothing pushed).
- Python/Django/PostgreSQL package compatibility with the proposed stack (scheduled for Mission A1 dependency check, ODD-08).
- Real-device mobile rendering and performance (obligations defined in TEST_STRATEGY section 8; not run).

## 12. Updated architecture readiness verdict

**Verdict: READY WITH CONDITIONS**

Documentation is now internally consistent on the corrected issues, and no fundamental contradiction blocks architecture review or the Mission A1 foundation. The conditions remain because several business policy decisions (including the new ODD-23 to ODD-27) and the Zarinpal sandbox confirmation (ODD-28) are unresolved; they gate the related feature slices, not the architecture itself. Details and the current condition list are in [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md#24-architecture-readiness-verdict) section 24.

This verdict is based on document validation and review only. It is not a claim that any application behavior works or has been tested.

## 13. Whether Mission A1 is ready to be reviewed

**Yes — Mission A1 is ready to be reviewed, but it has not been started and is not accepted automatically.** After the architecture review accepts the revised ADRs (at minimum ADR-000 and the dependency/attribute/inventory/payment/ledger/private-ledger revisions) and records the open-decision owners, Mission A1 (project foundation: code skeleton, environment settings, Docker Compose dev, CI with import-linter and tests, custom user model first, foundation modules) can be proposed. No Mission A1 work, dependency install, commit, or push was performed in this mission.
