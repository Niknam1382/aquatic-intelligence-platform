# Product Baseline

- **Document type:** Requirements baseline derived from the Mission A0 brief, revised by Mission A0.1 corrections.
- **Status:** Baseline, not an approved Product Requirements Document (PRD). No earlier PRD was found in the repository. The repository contained only a placeholder `README.md` and `.gitattributes` at Mission A0 start. Mission A0.1 adds PRD-UX-04 and the correction-derived requirements PRD-INV-06, PRD-PAY-05, PRD-ACC-05, PRD-ACC-06, and PRD-PRL-03; Mission A0.4 and A0.5 clarify those requirements without adding business policy. No approved business policy was invented.
- **Date:** 2026-12-16 (revised in Mission A0.5: physical stock through commitment/packing; dispatch as stock exit; single PaymentAttempt owner; settlement ownership; no new business policy)
- **Owner:** Product owner (name not recorded)

This document converts Mission A0 requirements into stable requirement IDs. The [Traceability Matrix](../architecture/TRACEABILITY_MATRIX.md) uses these IDs.

Legend for requirement status:
- **Confirmed** — stated in the mission brief.
- **Proposed** — a technical preference in the brief that this mission evaluated (see ADRs).
- **Open** — a business or technical decision that is not made. The IDs refer to [OPEN_DECISIONS.md](../architecture/OPEN_DECISIONS.md).

---

## 1. Product identity

- **PRD-ID-01 (Confirmed):** Product working name is "Aquatic Intelligence Platform". The final brand name is not fixed. Open: ODD-16.
- **PRD-ID-02 (Confirmed):** The product has three layers: Aquatic Store, Aquatic Intelligence, Aquatic Business OS. They must share one coherent experience, not three disconnected products.
- **PRD-ID-03 (Confirmed):** Modules must be independently understandable and maintainable but are not independently deployed services at the initial stage.

## 2. Store and catalog

- **PRD-CAT-01 (Confirmed):** Initial categories: Caridina Shrimp, Neocaridina Shrimp, Betta Fish, Aquariums, Equipment & Accessories. Categories support parent/child relationships, sorting, activation/deactivation, localized content, images, descriptions, and SEO.
- **PRD-CAT-02 (Confirmed):** Product data: name, identifier/SKU, category, description, price, sale status, multiple images, structured specifications, inventory association, reviews, related products, SEO metadata, care information, shipping restrictions.
- **PRD-CAT-03 (Confirmed):** Structured attributes by product type (revised in Mission A0.2: values are bound to the product's type by database foreign keys; multi-choice parent type is enforced by one documented trigger):
  - Caridina: grade, color, size, sex, variety.
  - Neocaridina: color, size, quality, grade.
  - Betta: tail type, color, sex, age, individual identity.
  - Aquariums: volume, dimensions, glass thickness, design type.
  - Equipment: wattage, flow rate, dimensions, compatibility.
- **PRD-CAT-04 (Confirmed):** Price, status, stock, SKU, and payment data must not exist exclusively in unrestricted JSON fields.
- **PRD-CAT-05 (Confirmed):** Guests can browse the store. Registration is mandatory before submitting an order.

## 3. Live-animal inventory

- **PRD-INV-01 (Confirmed):** Two inventory models: batch-based (groups of shrimp and similar livestock) and individually tracked (unique fish or animals with their own photos and identity).
- **PRD-INV-02 (Confirmed, clarified in Mission A0.5):** Inventory states are physical `on_hand`, `reserved`, `committed`, computed `available` (only `ready_for_sale` pools/units), quarantined, temporarily unavailable, damaged, lost, packed, dispatched, delivered, returned, and supplier-returned. `on_hand` decreases only at physical exit; dispatch is the physical stock-exit event for customer shipments; `lost_total` and `dispatched_total` are historical counters, not buckets.
- **PRD-INV-03 (Confirmed, clarified in Mission A0.5):** Readiness classes are `in_quarantine`, `acclimating`, `ready_for_sale`, `ready_for_shipping`, `temporarily_unavailable`, `damaged`. Only `ready_for_sale` stock enters a cart. `ready_for_shipping` is a fulfilment staging class holding only committed stock; it never adds saleable quantity. Unit states include committed, packed, dispatched, delivered, and returned with explicit inventory-owned transitions.
- **PRD-INV-04 (Confirmed, clarified in Mission A0.5):** An auditable inventory ledger covers stock intake, reservation, reservation expiration, stock release, order commitment, commitment release before dispatch, packing, dispatch, delivery, manual adjustment, damage, damage-to-loss, mortality, physical stock reconciliation, loss reporting, customer return, and supplier return. Packing and delivery have zero bucket deltas; dispatch decreases `on_hand` and `committed` once; customer returns create a new movement and never rewrite dispatch.
- **PRD-INV-05 (Confirmed):** Concurrent checkout must never oversell. Frontend validation is not a control.
- **PRD-INV-06 (Confirmed, Mission A0.1; clarified in A0.2 and A0.5):** Inventory pools are homogeneous by readiness/saleability class, so a mixed physical batch is several pools and an animal cannot be both quarantined and available. Each `StockPool` stores `on_hand`, `reserved`, and `committed` with CHECKs (`reserved + committed <= on_hand`; reserved only in `ready_for_sale`; committed only in `ready_for_sale`/`ready_for_shipping`; `ready_for_shipping` has `reserved = 0` and `committed = on_hand`). `available = on_hand - reserved - committed` only for `ready_for_sale`; it is 0 otherwise. Reservation reduces available (increases `reserved`). Order commitment converts `reserved` to `committed` without changing `on_hand`. Packing changes fulfilment state and unit `committed -> packed` with zero bucket deltas. Dispatch is the physical stock exit (`on_hand -q`, `committed -q`; unit `packed -> dispatched`). Delivery updates shipment/order fulfilment only (unit `dispatched -> delivered`, zero deltas; no second decrement). Customer returns create a new `customer_return` movement into a new quarantine pool / returned unit and never rewrite the original dispatch. Reserved stock is never reclassified; committed stock moves only between `ready_for_sale` and `ready_for_shipping`; dispatched/delivered/lost/supplier-returned stock is never reclassified. `lost_total` (mortality, loss, damage_to_loss, reconciliation_loss) and `dispatched_total` (dispatch) are historical counters, never buckets. Reservation groups are per submission (`submission_key` UNIQUE), allocation rows per order line per pool/unit, full-cart atomic, never re-planned, and expired/released groups never reactivate. Expiry is deferred in a bounded grace while a payment attempt is unresolved; a late verified capture yields `financial_status = paid` and `stock_status = NEEDS_STOCK_RESOLUTION` with no negative stock. `InventoryItem.tracking_mode` keeps pool and unit shapes disjoint; one `IndividualAnimal` maps to one `StockUnit` by unique `animal_ref`; one breeding batch intake creates one `StockPool` per readiness class in one idempotent call.

## 4. Breeding and traceability

- **PRD-BRE-01 (Confirmed):** Breeding management covers colonies, parent identification, breeding batches, source records, entry dates, color and grade, breeding cycles, population estimates, mortality, raising costs, water parameters, and sales readiness.
- **PRD-BRE-02 (Confirmed):** Breeding records must not create duplicate or contradictory stock records against inventory.
- **PRD-PAS-01 (Confirmed):** Product Passport contains species and variety, batch, recorded origin, real product photos, health/readiness status, holding parameters, recommended care, and traceability history.
- **PRD-PAS-02 (Confirmed):** Private supplier, breeder, or internal business data must never be shown to customers.
- **PRD-PAS-03 (Proposed):** Future QR-based access to product and batch information. Priority C.

## 5. Orders, checkout, payments

- **PRD-ORD-01 (Confirmed, clarified in Mission A0.5):** Checkout covers cart, authentication, address, shipping selection, discounts, order review, payment, payment result, order tracking, status lifecycle, cancellation, refund, packing, dispatch, delivery, and partial shipment. Order financial status, fulfilment status, and stock status are separate. `order.paid` means successful financial payment receipt and is emitted in the capture transaction (step 3a); inventory commitment has its own state and event. Physical stock remains on hand until dispatch.
- **PRD-ORD-02 (Confirmed):** Order creation is not revenue. Payment confirmation must be a distinct financial event.
- **PRD-PAY-01 (Confirmed):** Initial gateway candidates: Zarinpal and BalePay. A gateway abstraction must support enabling/disabling each provider through configuration.
- **PRD-PAY-02 (Confirmed):** Payment design must cover initiation, redirect/handoff, callback validation, amount matching, transaction identity, idempotency, duplicate callback protection, failed payment recovery, reconciliation, and refund lifecycle.
- **PRD-PAY-03 (Confirmed):** Disabling a gateway must not corrupt existing or historical payment records.
- **PRD-PAY-04 (Confirmed):** Do not assume undocumented provider capabilities.
- **PRD-PAY-05 (Confirmed, Mission A0.1; clarified in A0.2 and A0.5):** No external payment provider call may run inside a database transaction or while holding order, inventory, payment, or shipment row locks. Payment initiation, callback verification, and reconciliation use short claim/persist transactions with explicit connect/read timeouts; timeout or ambiguous response is an unknown outcome, not a failure. Checkout creates the Order and PaymentIntent only; `payments.services.initiate` is the single owner of PaymentAttempt creation and claiming. Stored states use `captured` for a provider-confirmed payment (`authorized` is not stored); unresolved attempts (`initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`) block any new independent attempt. `amount_mismatch` is unresolved until an operator resolves it with recorded evidence. A callback `Status=NOK` is verified via server verify/inquiry and never trusted from query parameters; code 101 requires authority, expected amount/currency, and local-state correlation. Step 3a records the provider-confirmed capture, sets attempt/intent `captured`, sets order `financial_status = paid` through the orders service, emits `payment.captured` and `order.paid`, sets an inventory capture hold, and commits independently of stock. Step 3b commits order allocation only (`reserved -> committed`, physical `on_hand` unchanged) or records a shortfall (financial status stays paid, `stock_status = needs_stock_resolution`); a crash between 3a and 3b is recovered by an idempotent fulfilment sweep. Physical stock exits only at dispatch. The authoritative lock order (through Shipment/ShipmentItem) and parameters are in ADR-011 and SYSTEM_ARCHITECTURE section 7.5.

## 6. Shipping

- **PRD-SHP-01 (Confirmed):** Candidate methods: Tehran courier for eligible live animals, pickup, dedicated delivery for prepared aquariums, separate methods for equipment and accessories.
- **PRD-SHP-02 (Confirmed):** Administrators configure zones, price, product/category eligibility, weight and size limits, delivery days, delivery times, seasonal restrictions, priority, free-shipping thresholds, packaging requirements.
- **PRD-SHP-03 (Confirmed):** The system needs a Shipping Compatibility Matrix. A cart with incompatible items must split into packages or shipments.
- **PRD-SHP-04 (Open):** Actual providers, coverage, seasonal policy, legal obligations. Open: ODD-02, ODD-12.

## 7. Knowledge and intelligence

- **PRD-KNW-01 (Confirmed):** Knowledge Center is separate from an ordinary blog or magazine. Domains: Betta, Caridina, Neocaridina, water parameters (GH, KH, TDS, pH, temperature), nutrition, diseases and prevention, breeding, substrates, aquatic plants, compatibility, aquarium setup, common mistakes.
- **PRD-KNW-02 (Confirmed):** Knowledge content supports sources, scientific review, human approval, draft and publication states, review dates, revisions, and language-specific content.
- **PRD-KNW-03 (Confirmed):** Unreviewed AI-generated content must never be presented as authoritative scientific guidance.
- **PRD-SPD-01 (Confirmed):** Species profiles are reusable structured data: scientific name, common names, taxonomy, temperature range, water parameters, diet, behavior, care, breeding, compatibility, warnings, references.
- **PRD-SPD-02 (Confirmed):** Biological facts must not be duplicated across unrelated modules. Catalog, knowledge, AI retrieval, planner, and compatibility reuse one source.
- **PRD-CMP-01 (Confirmed):** Compatibility engine is deterministic and rules-based. Inputs: species, volume, water parameters, behavior, predation risk, injury risk, care requirements, environmental compatibility.
- **PRD-CMP-02 (Confirmed):** Results: Compatible, Compatible with Conditions, High Risk, Incompatible, Insufficient Information.
- **PRD-CMP-03 (Confirmed):** Each result preserves the evidence and rule version used. AI may explain a result but must not calculate the authoritative result.
- **PRD-PLN-01 (Confirmed):** Aquarium planner covers dimensions and volume, substrate, plants, species, equipment, water parameters, compatibility, recommendations. Users can save multiple aquarium profiles.

## 8. Aquatic AI assistant

- **PRD-AI-01 (Confirmed):** One shared AI infrastructure serves four permission-controlled workflows: Aquatic Expert, Shopping Assistant, Aquarium Advisor, Order Assistant.
- **PRD-AI-02 (Confirmed):** Guests get at most three free messages. The limit is enforced server-side. After the limit, authentication is required. Guest history survives registration/login and becomes associated with the account. It must not rely only on browser local storage.
- **PRD-AI-03 (Confirmed):** Owner-configurable settings: enable/disable, provider, OpenAI-compatible base URL, API key, model, system prompt, temperature, max tokens, context limit, rate limit, quota, welcome message, appearance.
- **PRD-AI-04 (Confirmed):** Secrets stay server-side and encrypted.
- **PRD-AI-05 (Confirmed):** RAG retrieval sources: products, species profiles, knowledge center, public store info, the authenticated user's own orders, the authenticated user's own aquarium profiles. Must define ingestion, chunking, metadata, indexing, retrieval, citations, access filtering, refresh, and deletion. Permissions are enforced before context is sent to the model.
- **PRD-AI-06 (Confirmed):** AI cannot change prices, stock, payments, orders, business settings, accounting records; cannot read other users' data or secrets; cannot modify data at all.
- **PRD-AI-07 (Confirmed):** Controls: timeout, rate limits, quotas, logging, privacy controls, provider failure handling, prompt-injection protections, retrieval access controls, human approval for sensitive output. The store must work when the AI provider is down.
- **PRD-AI-08 (Confirmed):** Image analysis is Priority C.
- **PRD-AI-09 (Open):** Conversation retention and deletion policy. Open: ODD-10.

## 9. SEO and organic growth

- **PRD-SEO-01 (Confirmed):** SEO Core: metadata, sitemaps, robots rules, canonicals, redirects, structured data, breadcrumbs, internal links, duplicate URL detection, indexability checks, broken links, 404/410 handling, technical SEO audits.
- **PRD-SEO-02 (Confirmed):** AI SEO assistant drafts (titles, meta descriptions, slugs, image alt text, headings, internal linking, content suggestions, Persian and English). Sensitive changes require approval. AI must not silently change canonical URLs, established URLs, or published content.
- **PRD-SEO-03 (Confirmed):** Optional Google Search Console integration: clicks, impressions, CTR, average position, queries, page performance, opportunity detection, decline analysis. Credentials are not assumed to exist.
- **PRD-SEO-04 (Confirmed):** SEO learning assistant explains problem, importance, action, location, verification. Low-risk actions may later be automated under controlled rules. Sensitive changes need explicit approval. No ranking promises, no mass low-value AI content.

## 10. Finance

- **PRD-ACC-01 (Confirmed):** Business accounting covers revenue, expenses, COGS, inventory valuation, product profitability, mortality and wastage costs, breeding costs, gateway fees, settlements, AP, AR, cash flow, monthly/annual/custom reports, Excel/PDF export, batch-level profitability, capital tied up in inventory, forecasting, scenario analysis, unusual activity alerts.
- **PRD-ACC-02 (Confirmed):** Financial calculations are deterministic. AI may explain results but is not the source of financial truth.
- **PRD-ACC-03 (Confirmed):** Financial records are immutable or auditable, with traceable correction and reversal.
- **PRD-ACC-04 (Open):** Tax and regulatory rules are not invented. Open: ODD-04, ODD-11.
- **PRD-ACC-05 (Confirmed, Mission A0.1; clarified in A0.2 and A0.5):** Payment capture/receipt and revenue recognition are separate accounting events. Authorization, capture/receipt, customer advance/liability, revenue recognition, cost of goods sold, refund, gateway fee, settlement, and reversal/correction are distinct. Canonical events are `payment.captured`, `shipment.delivered`, `order.completed`, `refund.completed`, `payment.fee_recorded`, `settlement.recorded`, `inventory.mortality_recorded`, and `breeding.cost_recorded`; `order.delivered` is not canonical. `payments` owns provider `PaymentSettlement` facts, settlement import, and settlement reconciliation, and emits `settlement.recorded`; `accounting` consumes that event and owns the settlement ledger posting. The revenue recognition trigger is open in ODD-23; inventory valuation method (ODD-24) and breeding cost allocation (ODD-25) remain open, while day-one cost facts are captured without invented methods.
- **PRD-ACC-06 (Confirmed, Mission A0.1; clarified in A0.2 and A0.5):** A posted journal entry is immutable. Corrections are new, auditable, balanced journal entries; a reversal references the original entry and never rewrites it, and a reversal cannot itself be reversed. Double-entry balance is enforced by a controlled posting service with INSERT/SELECT-only runtime grants plus DEFERRABLE INITIALLY DEFERRED constraint triggers at COMMIT; reversal equality is enforced by a deferred trigger plus a partial unique index. The ledger uses one functional currency (`IRR` initially) in single-row `LedgerConfig`, immutable while entries exist, copied to every entry and line; a BEFORE INSERT trigger reads `LedgerConfig` with `FOR SHARE`, so a concurrent currency update cannot race. `payments` owns provider settlement facts and emits `settlement.recorded`; `accounting` owns settlement ledger postings and journal tables. All stored money is non-negative integer Rial with explicit `currency_code = 'IRR'`; Toman is display only via exact factor 10. Foreign-currency postings are rejected until ODD-26 defines multi-currency rules.
- **PRD-PRL-01 (Confirmed):** Owner Private Ledger is separate and highly restricted: personal investments, withdrawals, transactions, accounts, assets, liabilities, private reports. Owner-only access. Never exposed through public APIs, customer interfaces, general staff permissions, AI retrieval, public docs, or demo data.
- **PRD-PRL-02 (Confirmed):** Personal records are not combined with business accounting.
- **PRD-PRL-03 (Confirmed, Mission A0.1; clarified in Mission A0.2):** Private ledger isolation claims must match the actual threat boundary. The initial stage holds the private DB credential **only in the `web` process**; `worker` and `scheduler` have no private credential or connection alias, and backup/migration use separate credentials and keys. The owner accepts the residual risk (ODD-27) that a fully compromised `web` process or host shell can reach both credentials; a separate owner-ledger process with independent credentials is the defined stronger future stage and must not be described as already built. Owner routes require TOTP MFA and recent password re-authentication (15-minute window). No module imports `private_ledger`; its routes are mounted from its own app and `admin_console` only renders a link.

## 11. CMS, administration, media

- **PRD-ADM-01 (Confirmed):** Two admin experiences: Django Admin for system administration, a custom dashboard for business operations (products, categories, prices, inventory, orders, customers, reviews, media, pages, SEO, payments, shipping, campaigns, reports, AI config, knowledge content, accounting).
- **PRD-ADM-02 (Confirmed):** Roles: owner, administrator, inventory manager, order manager, content editor, accounting role, support role. Access is scoped per module.
- **PRD-ADM-03 (Confirmed):** Structured page builder with constrained blocks: hero, categories, featured products, new products, banners, species sections, seller introduction, reviews, knowledge articles, newsletter, contact. Reorder, hide, show, configure. No arbitrary HTML, JavaScript, or CSS execution.
- **PRD-MED-01 (Confirmed):** Media library: uploads, image variants, metadata, alt text, video support, ownership, usage references, rights and licensing info.
- **PRD-MED-02 (Open):** Storage provider and CDN. Open: ODD-06.
- **PRD-MED-03 (Confirmed):** An Enamad or verification badge may be configured by an administrator. The system must never show a fake or misleading badge.

## 12. Bilingual

- **PRD-BI-01 (Confirmed):** Persian and English are both first-class. Persian is fully RTL, English is fully LTR.
- **PRD-BI-02 (Confirmed):** Scope: routing, translation ownership, localized product, category, knowledge, static page, and metadata content, localized slugs, canonical URLs, hreflang, sitemaps, language-specific SEO.
- **PRD-BI-03 (Proposed):** URL structure `/fa/...` and `/en/...`.
- **PRD-BI-04 (Confirmed):** The administrator can enable or disable the secondary language. When disabled: the language selector disappears, English URLs are not publicly accessible, stored translations are kept, and re-enabling restores access.

## 13. Frontend and UX

- **PRD-UX-01 (Confirmed):** Visual direction is "Hybrid Cinematic + Natural" with betta fish, shrimp, plants, roots, substrate, natural environments, controlled lighting, water and depth effects. No generic template look.
- **PRD-UX-02 (Confirmed):** Support dark and light mode, mobile-first responsive layouts, desktop and tablet, Persian RTL, English LTR, accessible interactions, reduced-motion preference, fast rendering.
- **PRD-UX-03 (Confirmed):** No heavy frontend. Do not add GSAP, large animation libraries, or extensive client state without a demonstrated benefit.
- **PRD-UX-04 (Confirmed, Mission A0.1 — mandatory; detailed in Mission A0.2):** Mobile is a first-class product surface, not a smaller or simplified copy of desktop. The mobile experience must be purpose-designed and visually exceptional while retaining the full core shopping and account functionality. It covers: a purpose-designed mobile information architecture and navigation (bottom navigation, drawer, full-screen search, bottom sheets, sticky purchase controls, full-screen gallery, contextual action bars, each used where it improves use); touch-first interactions with 44×44 CSS px targets where practical and justified exceptions; high-quality product and species galleries; clear product specifications and purchase controls; smooth search and filtering; cart and checkout optimized for phones; no unintended horizontal scrolling except contained carousels; full Persian RTL and English LTR support including mixed content; dark and light themes; reduced-motion behavior; measurable visual acceptance for hero, imagery, typography, hierarchy, and consistency with Hybrid Cinematic + Natural; representative viewports of 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 CSS px; mandatory real-device checks on at least one iPhone and one Android phone before public release plus CI emulation; mobile and desktop browser tests, screenshots, accessibility checks; separate mobile and desktop Core Web Vitals targets (LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1, assessed at p75 when field data exists and by lab checks during development) and independent budgets for initial JS, CSS, images, gallery, fonts, requests, third-party resources, API/HTMX response, total blocking time, and animation cost. Premium visual quality must never be achieved by unnecessarily degrading mobile performance. Full criteria: SYSTEM_ARCHITECTURE section 16.4 and TEST_STRATEGY section 8 (MOB-01..MOB-16, INV-25).

## 14. Security, reliability, operations

- **PRD-SEC-01 (Confirmed):** Security design covers authentication, authorization, RBAC, admin MFA, session security, CSRF, XSS, SQL injection prevention, rate limiting, password policy, login abuse, secure uploads, file validation, secrets, encryption, audit logs, CSP, security headers, payment callback validation, account isolation, financial data isolation, AI retrieval access control, backup and recovery security.
- **PRD-SEC-02 (Confirmed):** Owner private ledger needs its own isolation analysis.
- **PRD-REL-01 (Confirmed):** Core Web Vitals budgets: LCP <= 2.5 s, INP <= 200 ms, CLS <= 0.1.
- **PRD-REL-02 (Confirmed):** Additional budgets for JS, CSS, image, font, requests, backend response, query count, background jobs (defined in [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md)).
- **PRD-REL-03 (Confirmed):** Performance techniques: WebP/AVIF, responsive variants, lazy loading, font optimization, efficient queries, caching, static assets, pagination, indexes, background processing, reduced layout shift.
- **PRD-REL-04 (Confirmed):** Operations: structured logs, error monitoring, health checks, readiness checks, worker monitoring, job retries, backup schedule, retention, restore testing, payment reconciliation, failure recovery. Backups are reliable only after a tested restore.
- **PRD-OPS-01 (Confirmed):** Simple initial topology: single VPS with Docker Compose. Development, staging, production environments. Configuration separation, secret injection, migrations, static files, media persistence, SSL/TLS, backup and restore, rollback, health checks, logging, database connection management.
- **PRD-OPS-02 (Confirmed):** Growth path from one VPS to multiple application instances without a rewrite. Measurable scaling triggers.
- **PRD-OPS-03 (Open):** VPS size and budget. Open: ODD-07.

## 15. Priorities

- **Priority A — Core Platform:** store and catalog, live inventory, orders and checkout, payment architecture, shipping architecture, custom administration, CMS, SEO core, bilingual architecture, security, reliability, performance.
- **Priority B — Differentiation:** aquatic AI, knowledge center, organic growth intelligence, compatibility engine, aquarium planner, product passport, breeding management, health and shipping readiness, DOA management, accounting and BI.
- **Priority C — Advanced:** image analysis, advanced breeding analytics, demand forecasting, professional breeder tools, advanced PWA capabilities.

## 16. Gaps and inconsistencies found in the brief

| ID | Topic | Detail | Handling |
| --- | --- | --- | --- |
| GAP-01 | Prior PRD | No PRD existed in the repository before Mission A0. | This baseline is created and labeled as a baseline, not an approved PRD. |
| GAP-02 | DOA policy | DOA claims are listed as a module and a Priority B item, but the actual compensation policy is not defined. | ODD-03. Implementation deferred to Priority B. |
| GAP-03 | Currency unit | Zarinpal documents support for IRR and IRT. The store's display and accounting currency is not fixed. | ODD-17. Canonical money is integer Rial with explicit `currency_code = 'IRR'`; Toman is display only via exact factor 10 (SYSTEM_ARCHITECTURE section 8.1); ODD-17 remains open for owner confirmation. |
| GAP-04 | Shipping providers | The brief names candidate methods, not providers, zones, prices, or legal rules. | ODD-02 and ODD-12. Shipping engine is configurable data. |
| GAP-05 | BalePay documentation | Official BalePay API documentation was not confirmed during Mission A0 (third-party packages exist). | ODD-18. No BalePay capability is assumed. |
| GAP-06 | Retail vs wholesale | Not stated whether wholesale pricing or B2B accounts are in scope. | ODD-01. |
| GAP-07 | Tax and invoice rules | Not stated. | ODD-04. |
| GAP-08 | Review moderation | Reviews are listed as a feature; moderation and purchase-verification rules are not stated. | Temporary assumption A-07 in SYSTEM_ARCHITECTURE, marked as open. |
| GAP-09 | Language fallback | Behavior when a translation is missing in the active language is not stated. | ODD-19. |
| GAP-10 | Search | The brief requires filtering and SEO but does not name a search engine. | Temporary assumption: PostgreSQL full-text search for initial scope. |
| GAP-11 | Email/SMS delivery | Notification channels exist; providers are not named. | ODD-05 (SMS for auth) and ODD-20 (transactional email). |
| GAP-12 | Revenue recognition trigger | Payment capture is not the same as revenue recognition; the policy point is not defined. | ODD-23. Default posting records capture as receipt/advance, not revenue. |
| GAP-13 | Inventory valuation and breeding cost allocation | FIFO/average/specific identification and breeding/mortality cost allocation are not chosen. | ODD-24 and ODD-25. Priority B valuation and profitability stay blocked until decided. |
| GAP-14 | Functional currency and multi-currency | Storage/display unit (ODD-17) does not decide whether foreign-currency transactions are needed. | ODD-26. Initial ledger accepts one functional currency only. |
| GAP-15 | Private ledger isolation stage | Initial single-process design holds both DB credentials; stronger isolation process not built. | ODD-27. Stage 1 residual risk must be accepted; Stage 2 is a separate deployment. |
| GAP-16 | Zarinpal IRT verify unit and auto-verify state | Official request docs allow IRR/IRT while verify amount is documented in Rial; merchant panel auto-verify changes the flow. | ODD-28. Adapter sends Rial only until sandbox proof. |
