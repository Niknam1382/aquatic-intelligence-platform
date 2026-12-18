# Test Strategy

- **Date:** 2026-12-16
- **Status:** Proposed test architecture for implementation. **No test has been created or executed in Mission A0, A0.1, A0.2, A0.4, or A0.5.** Everything below is a required test obligation for implementation, not a test result.
- **Revision:** Mission A0.5 updates INV-02/03/11/21/23/26/27/28 for the committed bucket, dispatch-as-stock-exit model, single PaymentAttempt owner, order-paid-at-capture semantics, and adds INV-30..INV-33; no application test has been run.
- **Related:** [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md), [THREAT_MODEL.md](THREAT_MODEL.md), [TRACEABILITY_MATRIX.md](TRACEABILITY_MATRIX.md)

This document defines what must be tested, which module owns each test type, how critical invariants are enforced, and what evidence is required. No coverage percentage is guaranteed.

---

## 1. Principles

1. Every critical business invariant has at least one automated test that fails when the invariant is broken.
2. Correctness tests run against a real PostgreSQL database (same engine and constraints as production), not SQLite.
3. Concurrency and idempotency are tested with real parallel transactions, not sequential mocks.
4. Module boundaries are tested as contracts (import rules, service interfaces, ownership).
5. Security tests are negative tests: a control is proven by denying the disallowed action.
6. A test that always passes regardless of the code is a defect in the test.
7. Flaky tests block the pipeline until fixed or removed; they are never silently skipped.
8. Tests do not call real payment providers, real LLM APIs, or real email in automated runs.

---

## 2. Test categories and owning modules

| Category | What it covers | Owning module / area | Typical tools |
| --- | --- | --- | --- |
| Unit tests | Pure functions, validators, pricing math, state machines, rule evaluation, formatters, template tags | Each module owns its own unit tests | pytest / Django test runner (tool chosen in Mission A1) |
| Domain tests | Business rules inside a module: order transitions, discount rules, shipping eligibility, compatibility rules, ledger posting balance | Owner module (`orders`, `promotions`, `shipping`, `compatibility`, `accounting`, `inventory`, `payments`, `breeding`) | pytest-django, factories |
| Integration tests | Cross-module flows through services and outbox: checkout to order, payment to order and stock, event to accounting, content publish to index | The orchestration module (`checkout`, `payments`, `assistant`) with real DB and test worker mode | pytest-django, transaction tests, outbox test runner |
| API / view tests | HTTP status, permissions, CSRF, HTMX partial responses, redirects, error states, pagination | The view-owning module (`admin_console`, storefront views, `assistant` endpoints, `payments` callbacks) | Django test client, httpx where needed |
| Browser tests | Real browser flows on **mobile and desktop viewports/device classes**: browse, filter, cart, checkout with mock gateway, login/registration, language switch, theme switch, admin login with MFA, keyboard accessibility, touch targets, no horizontal scroll; screenshots per device class | Project-level end-to-end suite | Playwright or equivalent chosen in Mission A1 |
| Mobile acceptance tests (PRD-UX-04) | Purpose-designed mobile navigation, touch interactions, galleries, sticky purchase controls, search/filters, cart/checkout on phones, RTL/LTR, themes, reduced motion, horizontal-scroll check, real-device spot checks where feasible | Frontend test suite + manual device checklist | Browser device emulation + real devices; screenshots; axe-core; Lighthouse mobile |
| Security tests | Permission matrix, IDOR, CSRF, XSS payload checks, upload validation, headers/CSP, rate limits, session handling, private DB role denial, log redaction, secret exposure | `identity` (matrix), each module (ownership), `observability` (headers/logs), `private_ledger` (isolation) | pytest, Django test client, targeted scripts |
| Accessibility tests | Automated WCAG checks on key templates, keyboard navigation, focus order, form labels, contrast in both themes, RTL and LTR | Frontend test suite owned by presentation templates with module views | axe-core in browser tests plus manual checklist per release |
| Performance tests | Page weight budgets, request count, image/font sizes, server response times, query counts, Core Web Vitals lab measurement on production-like build, **separately for mobile and desktop**, including constrained network profiles for mobile | Project-level performance suite; query-count tests inside module tests | Lighthouse/WebPageTest-style tooling, Django query assertions, network throttling |
| Concurrency tests | Parallel reservations (same submission key and different submissions), parallel callbacks, parallel coupon redemption, reservation expiry race, grace-window race between expiry job and verification, provider slow-call test proving other transactions are not blocked and no locks are held during external calls, lock-order deadlock test (two operations acquiring locks in the documented order complete without deadlock) | `inventory`, `payments`, `promotions` | Threads/processes with separate DB connections, PostgreSQL, delayed mock gateway |
| Payment callback tests | External call outside transaction/lock, connect/read timeout yields `unknown` not failed, verification claim/lease and stuck-claim recovery, amount/currency mismatch, duplicate and concurrent callback, code 100/101 correlation, code 101 with mismatched authority/amount rejected, `Status=NOK` verified via verify/inquiry (not trusted directly), late contradictory success after NOK opens issue, unresolved attempt blocks new attempt, uncertain initiation blocks retry until operator evidence, capture step 3a preserved when inventory fails in step 3b, failed attempt then retry, refund, provider disabled during flow | `payments` | Mock gateway adapter (deterministic, delayed/timeout modes); Zarinpal sandbox for staged manual checks (ODD-15, ODD-28) |
| Financial integrity tests | Double-entry balance enforced by deferred trigger, reversal creates a new linked entry and leaves the original unchanged, unbalanced/orphan entry rejected at COMMIT, direct update/delete rejected, idempotent posting, capture vs recognition separation, COGS and wastage postings (after ODD-24), reconciliation mismatch detection, report totals | `accounting`, `reporting` | pytest-django, PostgreSQL deferred constraint test, property-style checks on totals |
| AI permission tests | Retrieval scope filtering, guest limit, guest handoff, no write access, provider failure fallback, quota/rate limit, prompt-injection handling | `assistant` | Fake provider server or adapter; contract tests |
| Localization tests | `/fa` and `/en` routing, `/en` returns 404 when disabled, translations kept, slug uniqueness per language, hreflang and canonicals, RTL/LTR rendering attributes | `core` (routing), content modules (translations), `seo` (hreflang/canonical) | pytest, HTML checks |
| SEO tests | Sitemap contents, robots rules, redirect enforcement (301/410), structured data validity, noindex on staging, canonical correctness, AI suggestion never auto-applied | `seo` | pytest, JSON-LD validation |
| Migration tests | Migration forward on empty DB and from previous release, one-release rollback compatibility, private ledger migration on its alias | Project-level + each app | Django migrate tests |
| Backup restoration tests | Nightly backup job produced a valid dump; monthly restore into clean staging validated (row counts, latest order, trial balance, login) | Operations with `accounting` and `private_ledger` verification queries | Scripted runbook with recorded result |
| Outbox tests | Publish in transaction, consume, idempotent replay, retry, dead-letter after max attempts, ordering per aggregate where needed | `jobs` | pytest with test worker |

---

## 3. Critical invariants and required automated tests

Each invariant has a named test obligation. Implementation must not be considered complete unless these tests exist and pass.

| ID | Invariant | Test obligation | Owner |
| --- | --- | --- | --- |
| INV-01 | Concurrent purchases must never oversell inventory | Launch N parallel reservation/checkout attempts for the last units; assert exactly the available quantity succeeds; assert DB constraints hold; assert movement ledger balances | `inventory` |
| INV-02 | Repeated payment callbacks must not create duplicate financial effects | Send the same verified callback twice and concurrently; assert one transaction verified, one `payment.captured`, one order `financial_status = paid` transition, one `order.paid`, one accounting posting, and one inventory commitment; repeated verify code 101 produces a no-op when already captured; assert physical `on_hand` is unchanged by capture and commitment and no dispatch movement exists yet | `payments`, `accounting`, `orders`, `inventory` |
| INV-03 | An order must not become paid merely because a payment request was initiated | Create order and initiate payment; assert order remains `financial_status = unpaid`/payment pending, no revenue posting, no `order.paid`, and no stock movement until verified capture; assert the order becomes `paid` in step 3a and `stock_status = committed` only in step 3b | `checkout`, `payments`, `orders` |
| INV-04 | AI must never modify inventory, payments, orders, or accounting | Assert the assistant module exposes no write service handle into those modules; adversarial tests attempting actions receive refusal; after test runs, verify no state change in target tables | `assistant` |
| INV-05 | One user must never access another user's private aquarium, order, or conversation data | Loop over every customer-owned endpoint with a second user; assert 404/403 and no data; test direct service calls with wrong user ID | each owned module + `admin_console` views |
| INV-06 | Staff must not gain access to the owner's personal financial ledger | Test every staff role against private ledger routes and services; assert denial; assert `/owner/ledger/` middleware denies non-owner; assert default DB connection cannot query `aip_private` tables; assert private ledger absent from AI retrieval, search index, reporting, and demo fixtures | `private_ledger`, `identity`, `admin_console` |
| INV-07 | Disabling English must not delete translations | Disable English; assert `/en/...` returns 404 and selector hidden; assert English rows still exist in DB; re-enable; assert URLs and content restored | `core`, content modules, `seo` |
| INV-08 | A failed AI provider must not interrupt ordinary store operation | Point provider to failing/timeout fake; assert chat returns fallback; assert storefront browse, cart, checkout, and order pages succeed with normal latency; assert circuit breaker opens | `assistant` |
| INV-09 | Inventory reservations must expire and release correctly | Reserve with short TTL; run expiry job after TTL; assert reservation expired, quantities released, movement ledger records expiry; assert double-run is harmless; assert checkout re-reserves correctly | `inventory` |
| INV-10 | A failed background job must not silently corrupt business state | Force handler to fail repeatedly; assert retries, dead-letter record, alert signal, no duplicate partial writes, producer transaction unaffected; assert operator retry is idempotent | `jobs` + consuming module |
| INV-11 | Stock and order state stay consistent when payment arrives after reservation expiry | Expire reservation, then deliver verified payment; assert payment/order `financial_status = paid` recorded in step 3a, commitment in step 3b records shortfall, order `stock_status = needs_stock_resolution`, no negative stock, no physical `on_hand` change, alert created | `inventory`, `checkout`, `payments`, `orders` |
| INV-12 | Money calculations are exact and currency is explicit | Line totals, discounts, shipping, tax fields, and order totals are deterministic with explicit currency; no floating point; rounding tests | `checkout`, `catalog`, `promotions`, `accounting` |
| INV-13 | Accounting journals balance, are immutable, and enforce balance, reversal, and functional currency | Assert unbalanced entry with missing/extra line fails at COMMIT (deferred constraint trigger); assert orphan entry fails; assert update/delete on posted entry/line fails by role and trigger; assert reversal creates a new linked entry with swapped debit/credit and original unchanged; assert a second reversal of the same entry fails; assert a reversal cannot be reversed and a reversal of a non-original fails; assert reversal line multisets must equal the original swapped (deferred trigger); assert foreign-currency posting is rejected by the BEFORE INSERT trigger reading `LedgerConfig` (and that changing `LedgerConfig` while entries exist is rejected); assert duplicate source key is a no-op for the idempotent handler; assert no draft row can exist in `JournalEntry` and a committed entry is always posted | `accounting` |
| INV-14 | Disabled payment provider preserves history | Disable provider; assert new intents rejected, existing intents still callback-verifiable, historical transactions readable | `payments` |
| INV-15 | AI retrieval never crosses permission scope | Seed chunks with public, other-user, own-user visibility; run retrieval as guest, user A, user B; assert only allowed chunks returned before ranking; assert accounting/private ledger never in scope | `assistant` |
| INV-16 | Guest AI limit is enforced server-side and history transfers on login | Post 4 guest messages; 4th requires auth; register/login and claim token; assert 3 messages belong to new user and guest token cannot be claimed again | `assistant` |
| INV-17 | Compatibility results are deterministic and versioned | Same input and rule set produce identical result; stored evaluation retains rule set version; missing species parameter yields `Insufficient Information`; AI cannot override verdict | `compatibility` |
| INV-18 | Only published, reviewed content is public and retrievable | Draft/in-review/unpublished article or species profile is not visible on public URLs, not in sitemaps, and not in AI index; publish event adds and unpublish removes it | `knowledge`, `species`, `seo`, `assistant` |
| INV-19 | Boolean commercial data is not hidden in JSON | Schema test asserts price, stock, SKU, status, and payment fields are first-class columns; JSON columns are allowlisted to non-commercial metadata | `catalog`, `inventory`, `payments` |
| INV-20 | Checkout requires authentication and ignores client prices | Guest submit rejected; tampered price/quantity/discount input ignored; totals recomputed server-side | `checkout` |
| INV-21 | Inventory pools are homogeneous by readiness; bucket equations, committed stock, and reservation groups are exact | Mixed batch = 4 pools (60 ready, 25 acclimating, 10 quarantined, 5 damaged) with the same `batch_ref`; assert quarantined and available are disjoint, `reserved = 0` unless `ready_for_sale`, `committed = 0` unless `ready_for_sale`/`ready_for_shipping`, `ready_for_shipping` has `reserved = 0` and `committed = on_hand`, and `available = on_hand - reserved - committed` for `ready_for_sale`; assert all CHECKs hold after intake, reserve, release, expiry, commitment, commit release, packing, dispatch, delivery, damage, damage-to-loss, mortality, loss, reclassify, reconciliation gain/loss, customer return, supplier return; assert capture/commitment/packing never reduce `on_hand`; assert dispatch reduces `on_hand` and `committed` once; assert delivery has zero bucket delta; assert returned stock re-enters once via new movement and original dispatch is unchanged; assert `lost_total = SUM(quantity)` over loss kinds and `dispatched_total = SUM(quantity)` over dispatch, never buckets; construct a line spanning two pools and two lines for the same product; assert full-cart atomicity and group-level expiry atomicity; assert `submission_key` retry returns the existing group and never re-plans; assert expired/released group is never reactivated; assert payment-unresolved expiry is deferred within grace/max hold and expires whole group after max hold with reconciliation issue; assert late verified capture yields `financial_status = paid`, `stock_status = NEEDS_STOCK_RESOLUTION`, with no negative bucket | `inventory`, `payments`, `checkout`, `shipping` |
| INV-22 | Attribute values cannot contradict their definition or product type, or misuse options or multi-choice parents | Assert `UNIQUE (id, definition_id)` exists on `ProductAttributeValue` and the composite FK `(value_id, definition_id)` is valid; attempt to insert a value whose copied `data_type` differs from the definition (composite FK fails); wrong typed column (CHECK fails); scalar columns on a `multi_choice` row (CHECK fails); option from another definition (composite FK fails); value referencing a definition of another product type or a product with another type (composite FKs fail); changing definition `data_type`/`product_type_id` or product type while values exist (RESTRICT fails); second value for same product+definition (unique fails); `ProductAttributeChoice` whose parent value is `text`/`choice` rejected by trigger on INSERT and UPDATE of `value_id`/`definition_id`; multi-choice link with mismatched `definition_id` or foreign option fails composite FK; duplicate option fails unique; trigger exists after migration and blocks direct SQL; service rejects out-of-range bounds and publish without a required attribute | `catalog` |
| INV-23 | External payment calls never hold DB transactions/locks; timeout is unknown; retry is blocked while unresolved; code 101 is correlated; `NOK` is verified; capture survives inventory failure; Attempt creation is single-owner | Mock gateway sleeps longer than timeout; assert another checkout/reservation proceeds, no row lock or open transaction exists during the provider call, attempt becomes `unknown` (not `failed`); assert `initiate` rejects a new attempt while any unresolved attempt exists and returns existing state; assert a new attempt is allowed only after terminal failed/expired with no unresolved attempt; assert `Status=NOK` triggers verify/inquiry and never sets failed/paid by itself; test concurrent callbacks claim only one verification and stale claim is reclaimable; test code 101 with matching authority/amount/state is accepted once and mismatches open a reconciliation issue; force inventory commitment failure in step 3b after verified capture and assert `payment.captured`, `order.paid`, and order `financial_status = paid` persist, order `stock_status = NEEDS_STOCK_RESOLUTION`, physical `on_hand` unchanged until dispatch; send Zarinpal request/verify in Rial only until ODD-28 is closed; assert two operations using the global lock order (through Shipment/ShipmentItem) do not deadlock | `payments`, `inventory`, `orders`, `shipping` |
| INV-24 | Private ledger isolation claims match the real boundary and least privilege | Assert the business DB role cannot read `aip_private`; assert staff roles, AI retrieval, reporting, search, exports, and fixtures contain no private data; assert owner route requires owner flag + capability + TOTP MFA + recent re-auth (15 minutes); assert worker and scheduler configuration contains no private DB credential or private connection alias; assert tests/documentation do not claim a compromised `web` process or host is isolated in Stage 1; verify ODD-27 acceptance is recorded before production private ledger | `private_ledger`, `identity`, `admin_console`, deployment config |
| INV-25 | Mobile is a first-class experience with the full PRD-UX-04 acceptance matrix and separate budgets | Run every core flow (home, category discovery, search, filtering, product gallery, product purchase, cart, auth, checkout, payment result, order tracking, AI assistant) at 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 px; assert dedicated bottom/drawer navigation, full-screen search, bottom sheets, sticky purchase controls within thumb reach and not obscuring content/keyboard/safe areas, gallery swipe plus buttons, touch targets ≥ 44×44 CSS px (or listed exception ≥ 24×24), no unintended horizontal scrolling, RTL/LTR mirroring and bidi-correct mixed content, dark/light contrast, reduced-motion behavior, and form validation/error recovery; measure mobile and desktop Core Web Vitals (LCP/INP/CLS) and all section 19.1 budget rows separately, including Slow 4G/Fast 3G and constrained CPU, gallery first-image size, third-party requests (0), TBT, API/HTMX p95; capture screenshots per viewport class for visual regression; run axe-core and keyboard checks; record the mandatory real-device pass (one iPhone and one Android phone) or explicitly record its absence | frontend suite + performance suite |
| INV-26 | One identity per animal and one stock shape per item; no double counting; dispatch is the stock exit | Create an `IndividualAnimal` and call `inventory.intake_unit` twice with the same `animal_ref`; assert one `StockUnit` and one identity. Assert a pool-mode `InventoryItem` rejects `StockUnit` rows and a unit-mode item rejects `StockPool` rows. Assert one breeding batch intake with several readiness classes creates exactly one pool per class under one idempotency key; retry returns the same pool set; later changes use `reclassify`, not a second intake. Assert a transfer pair shares one transfer UUID, sums to zero per item, and total `on_hand` is unchanged. Assert `ready_for_shipping` contributes 0 to cart availability, holds only committed stock, and cannot be reserved for a new order. Assert reserved stock cannot be reclassified. Assert dispatch requires packed stock, decreases `on_hand` and `committed` once, and emits `inventory.dispatched`; delivery does not change buckets; customer return adds a new movement and does not edit dispatch. | `inventory`, `livestock`, `breeding`, `shipping` |
| INV-27 | Captured payment cannot lose its hold, its order-paid status, or its fulfilment | Capture in step 3a sets `payment_hold_reason = captured_awaiting_commit`, `order.paid`, and `financial_status = paid`; run the expiry job and assert the group does not expire and stock is not released. Simulate a crash after 3a commit and before 3b; run `payments.fulfil_captured(order_ref)` twice and assert one commitment movement (`reserved -q`, `committed +q`, `on_hand` unchanged), one `inventory.stock_committed`, `stock_status = committed`, and no double decrement. Assert physical `on_hand` remains unchanged until dispatch. Assert inventory code has no import or query against payments. | `payments`, `inventory`, `orders` |
| INV-28 | `amount_mismatch` remains unresolved and blocks retry | Verify returns -50; assert attempt is `amount_mismatch`, intent is not `captured`, a reconciliation issue is `open`, a new attempt is rejected, and the reservation hold is kept. Resolve with evidence as `resolved_not_paid`: attempt `failed`, retry allowed. Resolve as `resolved_captured`: actual captured amount recorded, capture event and `order.paid` written once, order `financial_status = paid`, step 3b/refund next. Assert `authorized` is never stored. | `payments`, `orders` |
| INV-29 | Financial outbox deduplication survives retention and replay | Post a financial event, process it, archive/delete the outbox row, replay the same `event_id`; assert `ProcessedEvent` for financial handlers is still present after the 30-day purge task and the unique journal source key rejects a second entry. Assert a duplicate delivery after retention is a no-op. | `jobs`, `accounting`, `payments`, `inventory` |
| INV-30 | PaymentAttempt creation has one owner and checkout creates only Order and PaymentIntent | Submit checkout twice with the same submission key and call `payments.services.initiate` concurrently with different request IDs; assert checkout inserts zero `PaymentAttempt` rows, only one attempt exists, the second call returns the existing attempt/state and does not call the provider, and `UNIQUE (intent, attempt_no)` plus `PaymentAttempt.idempotency_key` hold. Assert no attempt exists while an earlier attempt is unresolved or the intent is captured. | `checkout`, `payments` |
| INV-31 | `order.paid` means financial receipt and physical stock stays present through commitment and packing | Verify capture: assert `order.paid` and `financial_status = paid` are written in step 3a before any inventory commitment; assert `inventory.stock_committed` and `stock_status = committed` are step 3b only; assert `on_hand` is unchanged after capture, commitment, and packing; assert `order.needs_stock_resolution` does not change `financial_status`; assert `on_hand` decreases only on dispatch. | `orders`, `payments`, `inventory` |
| INV-32 | Complete movement table: packing, dispatch, delivery, damage, return | For each ADR-010 section 5 kind, assert exact `on_hand_delta`, `reserved_delta`, and `committed_delta`; assert packing and delivery are zero-delta, dispatch is `on_hand -q, committed -q` only once, damage transfers net zero and does not increment `lost_total`, damage-to-loss increments `lost_total` once, customer return adds +q without editing dispatch, supplier return is not loss, and no transfer creates or destroys quantity. | `inventory`, `shipping` |
| INV-33 | Provider settlement facts and ledger postings have separate owners | Create a `PaymentSettlement` through payments; assert `payments` emits `settlement.recorded` once with `settlement.recorded:<settlement_uuid>`; assert accounting consumes it and posts one balanced journal with that source key; replay the event and assert no second posting; assert accounting never updates `PaymentSettlement` and payments never writes journal tables; assert provider settlement totals reconcile with cash/clearing postings. | `payments`, `accounting`, `jobs` |

---

## 4. Test environments and data

- **Automated tests:** run in CI on every change against PostgreSQL 18 and Redis; LLM replaced by fake adapter; payment gateway replaced by deterministic mock adapter implementing the same adapter interface.
- **Staging:** production-like Compose; real Zarinpal sandbox verification when available (ODD-15); restore test target; browser and accessibility smoke tests.
- **Production:** no test data; only health checks, synthetic uptime checks, and read-only reconciliation jobs.
- **Fixtures/factories:** factories per module in a shared test utilities location; demo data generator explicitly excludes private ledger and includes only rights-cleared media. Real customer data never copied to development.
- **Time:** time-dependent jobs are tested with controllable clocks or explicit timestamps; no sleeps where a clock injection is possible.

---

## 5. CI gates (planned)

1. Lint and format check.
2. Type check where adopted.
3. Import-linter module boundary contract (layers and allowed dependencies from section 5 of the architecture).
4. Unit and domain tests.
5. Integration, view, permission, and concurrency tests.
6. Migration check (no missing migrations; forward migration on clean DB).
7. Template and static checks (no inline scripts violating CSP, broken template tags).
8. Dependency vulnerability check.
9. Secret scan.
10. Performance budget checks on key pages in a production-like build (can run nightly if too slow for every commit).

Browser end-to-end and accessibility suites run on a schedule and before release; critical purchase flow runs on every merge if runtime permits.

---

## 6. Coverage strategy without invented percentages

- Coverage is measured for information, not as a target number.
- Required coverage is defined by risk: every invariant in section 3, every permission boundary, every money path, every stock transition, every payment state, and every module's public service has tests.
- Pure presentation code is covered by browser and accessibility tests on key templates, not unit-mocked.
- Code review checks that new services and endpoints come with the negative tests and invariant tests they require.
- A module is considered "test-complete" for its milestone when its invariants, public services, and permission rules have tests and the CI gates pass.

---

## 7. What cannot be verified by automated tests alone

- Real payment provider behavior (needs staging/sandbox and controlled live verification per ODD-15, ODD-18, ODD-28). No live provider call was made in Mission A0 or A0.1.
- Real LLM response quality and safety (needs a manual evaluation set and owner review; automated tests verify permissions and failure handling, not answer quality).
- Usability and visual design quality (needs human review and accessibility manual audit).
- Real device behavior on specific phones/browsers beyond available emulation (needs real-device spot checks where feasible).
- Backup restoration success in a real disaster (needs scheduled restore drills with recorded results).
- Legal compliance (needs review by the owner or qualified adviser, not tests).
- Accounting policy correctness (revenue recognition, valuation, cost allocation) needs owner/accounting reviewer decisions in ODD-23/24/25/26; tests can only verify implementation of the chosen policy.

## 8. Mobile acceptance strategy (PRD-UX-04)

Mobile is a first-class surface. Mobile acceptance is a separate gate from desktop, not a resized screenshot check. None of the checks below have been run yet.

### 8.1 Representative viewports and device classes

| Class | Example viewport (CSS px) | Purpose |
| --- | --- | --- |
| Small phone | 320×568 to 360×640 | Minimum supported width; no horizontal scroll; readable Persian/English; touch targets fit |
| Standard phone | 360×800 to 390×844 | Primary mobile target for store, product, cart, checkout |
| Large phone | 390×844 to 430×932 | Modern large phones; safe areas/notches; sticky controls |
| Tablet | 768×1024 to 1024×1366 | Intermediate layout; touch targets; two-column where useful |
| Desktop | 1280×720 to 1440×900 | Full desktop experience; dense navigation and filters |
| Large desktop | 1536×864 and above | Wide layout limits; imagery quality; no stretched content |

- Explicit widths tested in CI: **320, 360, 375, 390, 430, 768, 1024, 1280, 1440 CSS px**. Reference devices: 360×640 and 390×844. No horizontal scroll at any width except inside contained carousels/gallery.
- Device classes include at least iOS Safari (WebKit), Android Chrome (Chromium), and desktop Chrome/Firefox; the exact supported browser list is confirmed in Mission A1.
- **Real-device checks are mandatory before a public release:** perform a documented manual pass on at least one representative iPhone (iOS Safari) and one Android phone (Android Chrome) for each release candidate (touch feel, sticky bar, gallery swipe, Persian typography, checkout redirect/return, payment result page, theme switch). If a real device is not available, the release record states that and relies on emulation plus screenshots; it must not claim real-device verification.

### 8.1a Named mobile acceptance criteria (PRD-UX-04)

Each criterion is testable and owned by the frontend suite with module view tests where noted:

| ID | Criterion | Pass condition |
| --- | --- | --- |
| MOB-01 Navigation | Bottom navigation reaches Home, Categories, Search, Cart, Account in one tap; drawer reaches secondary links; language/theme controls available; no tiny targets | All destinations reachable on every viewport class; target size check passes |
| MOB-02 Category discovery | Initial five categories reachable in at most two taps from home; parent/child tree usable with touch | Walk-through passes at 320/390/768; screenshots recorded |
| MOB-03 Search | Full-screen search opens from header; query returns results; back returns to previous context; works without JavaScript as form submit | Functional test + no-JS fallback test |
| MOB-04 Filtering | Filter bottom sheet has apply/reset, active chips, result count; no hover dependency; HTMX failure falls back to form post | Browser test + no-JS fallback test |
| MOB-05 Product gallery | Swipe and prev/next buttons work; keyboard arrows work; first image within mobile budget; explicit dimensions prevent CLS | Interaction test + performance budget check |
| MOB-06 Product purchase | Price/availability/specs readable; quantity stepper and add-to-cart reachable; sticky bar does not cover content or keyboard; cart count updates | Browser test at all mobile widths |
| MOB-07 Cart | Line update/remove works with undo; totals correct; checkout action thumb-reachable; duplicate taps guarded | Browser + domain total tests |
| MOB-08 Authentication | Login/registration single-column; correct input types/autocomplete; inline validation and error summary; MFA path for staff/owner | Browser + accessibility tests |
| MOB-09 Checkout | Single-column steps; address/shipping/review/payment work; validation errors recoverable without losing input; payment redirect/return handled | End-to-end with mock gateway |
| MOB-10 Payment result | Distinct success/confirming/failed/needs-review states; no false success/failure while confirming; order reference shown | Payment state tests + browser check |
| MOB-11 Order tracking | Timeline readable; shipment cards; tracking copy; status history accurate | View test + browser check |
| MOB-12 AI assistant | Full-screen conversation; composer above safe area/keyboard; citations visible; guest limit prompt with login action; fallback on provider failure | Assistant view + failure tests |
| MOB-13 RTL/LTR | Entire mobile experience in Persian RTL and English LTR: navigation, alignment, forms, numbers/currency, gallery, directional icons, buttons, swipe direction, breadcrumbs, sticky controls, mixed content | Visual + DOM `dir`/logical-property checks in both languages |
| MOB-14 Accessibility | WCAG 2.2 AA practices: contrast in both themes, focus visible, labels, error summary, keyboard-operable sheets/dialogs, alt text, screen-reader announcements for cart updates | axe-core + manual keyboard/reader checklist |
| MOB-15 Performance | LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 and all section 19.1 budgets measured separately for mobile and desktop, including Slow 4G/Fast 3G, gallery, TBT, API/HTMX p95 | Performance suite per device class and profile |
| MOB-16 Visual regression | Screenshots per viewport class against the Hybrid Cinematic + Natural direction; readability over hero images; no stretched imagery; consistent component styling | Human design review + screenshot comparison |

All criteria must pass before the mobile surface is considered complete; a responsive layout alone does not satisfy PRD-UX-04.

### 8.2 Browser tests, screenshots, and accessibility

- Automated browser runs execute core flows (home, category/search/filter, product gallery and specifications, add to cart, cart, checkout with mock gateway, payment result page, login/registration, order tracking, language switch, theme switch, aquarium/AI entry where enabled) at each viewport class.
- Screenshots are captured per milestone and per device class for visual review against the Hybrid Cinematic + Natural direction; screenshot review is a human step, not proof of performance.
- Accessibility checks: axe-core plus keyboard checks; focus order; touch target size (>= 44×44 CSS px with spacing; justified exceptions >= 24×24 CSS px listed in the frontend checklist); labels; error summaries; visible focus; contrast in dark and light themes; RTL/LTR mirroring and bidi handling of mixed content; reduced-motion behavior; no unintended horizontal scrolling.
- Mobile navigation, touch-first gallery controls, filter sheets, sticky purchase controls, and cart/checkout primary actions are reviewed for thumb reach and for not obscuring content or the virtual keyboard.

### 8.3 Separate mobile and desktop performance evaluation

- Core Web Vitals and engineering budgets in SYSTEM_ARCHITECTURE section 19.1 are measured **separately** for mobile and desktop; mobile results are never inferred from desktop runs.
- Mobile runs use constrained profiles (for example Slow 4G and Fast 3G emulation, with constrained CPU) in addition to unthrottled lab runs.
- Image transfer: verify the smallest suitable AVIF/WebP variant is selected on phones, first hero image respects the mobile budget, lazy loading and explicit dimensions prevent CLS, and no oversized desktop image is downloaded to a phone.
- JavaScript cost: verify the mobile JS budget and route budget, no heavy library, HTMX/Alpine payload within budget, and INP <= 200 ms on interactions (filters, gallery, quantity stepper, theme toggle, sticky bar).
- Font loading: subset Persian/Latin fonts, `font-display: swap`, preload only the above-the-fold font, total font transfer within budget, no layout shift when fonts load.
- Interaction latency and layout stability: sticky purchase bars, filter sheets, and HTMX swaps reserve space (CLS <= 0.1) and respond within the INP target.
- Results are recorded per device class and network profile; failed budgets block release until fixed or explicitly re-approved with a recorded trade-off.
