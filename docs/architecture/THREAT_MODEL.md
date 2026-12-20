# Threat Model

- **Scope:** Aquatic Intelligence Platform — Django storefront, custom admin dashboard, Django Admin, background workers, PostgreSQL (business and private), Redis, single-VPS deployment, AI integration, payment integrations.
- **Date:** 2026-12-16
- **Status:** Design-phase threat model. Controls are planned; none are tested in production. Revised in Mission A0.5 for physical stock retained through commitment/packing, dispatch as stock exit, single PaymentAttempt owner, order-paid at capture, settlement ownership, and committed-capable inventory checks.
- **Method:** Asset-based analysis with realistic attack scenarios. Not a generic checklist.
- **Related:** [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) section 17, [ADR-013](ADRs/ADR-013-owner-private-ledger-isolation.md), [ADR-014](ADRs/ADR-014-ai-provider-secrets.md), [ADR-015](ADRs/ADR-015-rag-permission-retrieval.md).

This model does not claim the platform is secure because controls are written here. Security depends on implementation and verification (see [TEST_STRATEGY.md](TEST_STRATEGY.md)).

---

## 1. Assets

| ID | Asset | Sensitivity |
| --- | --- | --- |
| AS-01 | Customer accounts, passwords, sessions, contact and address data | High (personal data) |
| AS-02 | Customer orders, payments, aquarium profiles, AI conversations | High (personal and commercial) |
| AS-03 | Owner private ledger data (personal finances) | Critical |
| AS-04 | Business accounting records and reports | Critical |
| AS-05 | Inventory integrity and stock ledger | High |
| AS-06 | Price, discount, and order totals integrity | High |
| AS-07 | Payment provider credentials, API keys, settlement data | Critical |
| AS-08 | AI provider API key and configuration | High |
| AS-09 | Owner and staff accounts with elevated roles | Critical |
| AS-10 | Knowledge and species content (public trust in guidance) | High (integrity/reputation) |
| AS-11 | Backups (business and private) | Critical |
| AS-12 | Media assets, including private DOA evidence | Medium–High |
| AS-13 | Platform availability and store operation | High |
| AS-14 | SEO integrity (canonicals, indexed URLs, structured data) | Medium |

## 2. Threat actors

| ID | Actor | Capability | Motivation |
| --- | --- | --- | --- |
| TA-01 | Anonymous internet user / opportunistic scanner | Low–medium, automated tools | Fraud, defacement, data theft, spam |
| TA-02 | Malicious customer (authenticated) | Medium, valid account | Access other users' data, fraud, free AI, abuse discounts |
| TA-03 | Malicious or curious staff member | Medium (role-scoped account) | Read private data, change prices or stock, access owner ledger |
| TA-04 | Compromised account attacker (phishing, credential stuffing, stolen session) | Medium | Financial theft, data access |
| TA-05 | Malicious or compromised payment provider callback sender | Medium (can call public callback URL) | Mark orders paid without payment |
| TA-06 | AI prompt-injection through content or user messages | Medium (indirect) | Extract data, make AI perform prohibited actions, mislead customers |
| TA-07 | Competitor or scraper | Low–medium | Copy content, scrape catalog, abuse resources |
| TA-08 | Insider with server access or stolen backup | High | Full data theft |
| TA-09 | Supply-chain attacker in a dependency or provider | Low likelihood, high impact | Backdoor, credential theft |

## 3. Attack surfaces

| ID | Surface | Reachable by |
| --- | --- | --- |
| SF-01 | Public storefront pages, search, filters, product pages | All |
| SF-02 | Authentication, registration, password reset, MFA | All |
| SF-03 | Cart, checkout, order tracking endpoints | Guests/customers |
| SF-04 | Payment callback endpoints `/payments/callback/<provider>/...` | Internet |
| SF-05 | AI chat endpoint (guest and authenticated) | All |
| SF-06 | Custom dashboard and Django Admin | Staff/owner |
| SF-07 | Public media URLs and signed private media | All |
| SF-08 | File upload endpoints (media, DOA evidence) | Staff, customers (evidence) |
| SF-09 | Background jobs and outbox consumers (via data they process) | Indirect |
| SF-10 | Outbound integrations (LLM base URL, payment API, GCS, storage) | Indirect / SSRF |
| SF-11 | Server and deployment (SSH, Docker, .env, backups) | Restricted |

---

## 4. Threat scenarios

Format: asset, actor, surface, scenario, impact, mitigation, residual risk.

### T-01 Credential stuffing or brute force on customer or staff login
- **Asset:** AS-01, AS-09. **Actor:** TA-01, TA-04. **Surface:** SF-02, SF-06.
- **Scenario:** Attacker tries leaked password lists against email logins. A staff account without MFA is taken over and used to change prices or read orders.
- **Impact:** Account takeover, fraud, data access.
- **Mitigation:** login throttling per account and IP with backoff in Redis plus edge limits; password validators; mandatory TOTP MFA for all staff and owner routes; session rotation; audit of login success/failure; notification of new logins (later).
- **Residual risk:** Customer accounts without MFA remain exposed to reused weak passwords. Rate limits slow but do not stop distributed attacks.

### T-02 Staff account tries to open the owner private ledger
- **Asset:** AS-03. **Actor:** TA-03, TA-04. **Surface:** SF-06.
- **Scenario:** A staff member with administrator role guesses the private ledger URL, calls its views directly, or uses a business-role ORM query if they have server access.
- **Impact:** Critical personal financial exposure.
- **Mitigation:** owner-only capability plus owner flag plus TOTP MFA on the owner session plus recent password re-authentication (15-minute window); middleware denies non-owner accounts on all private ledger routes; separate database `aip_private` with a separate DB role; the business database role has no privileges on `aip_private`; no module imports the private ledger module (`admin_console` only renders a link to `/owner/ledger/`); no private ledger registration in AI, search, reporting, or demo data; access audited without amounts; tests assert staff roles and the business DB role fail. **Threat boundary:** this control stops application-level unauthorized staff and business-role SQL; it does not stop a fully compromised `web` process or host shell (see T-26, T-27, T-28 and ADR-013).
- **Residual risk:** Authorized owner-session compromise that also passes re-authentication; full web-process or host/deployment-shell compromise (Stage 1 accepted residual risk, ODD-27).

### T-03 Cross-user data access (IDOR) on orders, aquariums, conversations
- **Asset:** AS-02. **Actor:** TA-02. **Surface:** SF-03, SF-05.
- **Scenario:** Customer changes an order ID, aquarium profile ID, or conversation ID in a URL or HTMX request and views another customer's data.
- **Impact:** Personal data disclosure, trust loss.
- **Mitigation:** all customer object IDs are UUIDs; every query filters by `user_id` at the service/query layer; object-level access helper; negative tests per module; no object fetch followed by template-level hiding.
- **Residual risk:** A new endpoint that forgets the filter can leak data. Mitigated by test matrix and review, not by framework guarantees.

### T-04 Forged payment callback marks an order paid without payment
- **Asset:** AS-06, AS-05. **Actor:** TA-01, TA-05. **Surface:** SF-04.
- **Scenario:** Attacker calls the callback URL with fake `Status=OK` parameters for a guessed or observed intent ID, or replays an authority belonging to another transaction.
- **Impact:** Free orders, stock committed, false revenue.
- **Mitigation:** callback never trusts query parameters; the callback `Authority` must match a stored attempt of that intent; server-to-server verification with the provider (documented verify endpoint or status inquiry) runs outside any DB transaction/lock with explicit timeouts; expected amount/currency is stored on the attempt at initiation and compared; Zarinpal verify amount is sent in Rial under the initial boundary; code 100 and correlated code 101 are accepted only with matching authority, expected amount/currency, and recorded state; `Status=NOK` is also verified and never marks an attempt failed or paid by itself; unguessable intent UUID; verification result recorded; payment state changes only through the verified path.
- **Residual risk:** Provider verification endpoint compromise or misconfiguration could still produce a false positive; reconciliation job detects mismatches. A wrong IRT verify unit could produce an uncaptured payment (ODD-28, mitigated by Rial-only boundary).

### T-05 Duplicate or replayed payment callback double-credits the order
- **Asset:** AS-04, AS-06. **Actor:** TA-01, TA-05, or provider retries. **Surface:** SF-04.
- **Scenario:** Same callback arrives twice or concurrently; or a repeated verify returns Zarinpal code 101 and a naive handler treats it as a new capture. Both requests could confirm payment twice, creating duplicate receipts/revenue postings or double stock decrement.
- **Impact:** Duplicate accounting entries, double stock decrement, false paid state.
- **Mitigation:** short claim transaction locks PaymentIntent then PaymentAttempt and sets a unique `verification_claim_token`; provider verify runs outside the transaction; step 3a result-apply transaction checks the claim token and only updates the correlated attempt; step 3b inventory commitment is a separate transaction that locks Order → StockReservation* → StockPool/StockUnit and converts reserved q to committed q without changing `on_hand`; it cannot run twice because it checks state under lock and the commitment movement has a unique idempotency key; dispatch is the single physical stock-exit event and also has a unique idempotency key; if already `captured`, return the stored result without new effects; code 101 is accepted only after authority + expected amount/currency + local-state correlation (otherwise a reconciliation issue, not paid); unique `(provider, provider_reference)`; unique idempotency keys; accounting posting has unique `(source_type, source_id, external_key)`; each capture posts receipt/advance and revenue recognition is a separate policy event (ODD-23); concurrency test required.
- **Residual risk:** Very low after the constraints; reconciliation still checks totals.

### T-06 Price or total tampering in checkout request
- **Asset:** AS-06. **Actor:** TA-02. **Surface:** SF-03.
- **Scenario:** Customer submits a modified price, discount amount, or shipping cost from the browser.
- **Impact:** Underpayment.
- **Mitigation:** checkout ignores client prices; re-prices from catalog, promotions, and shipping services server-side; payment intent amount comes from the server order; amount match verified.
- **Residual risk:** Logic bug in pricing could underprice; pricing tests cover cases.

### T-07 Inventory oversell race
- **Asset:** AS-05. **Actor:** TA-01/TA-02 (normal concurrency or deliberate parallel requests). **Surface:** SF-03.
- **Scenario:** Two customers buy the last unit at the same time; both pass a non-locking availability check.
- **Impact:** Order cannot be fulfilled, customer harm, accounting mismatch.
- **Mitigation:** global lock order (SYSTEM_ARCHITECTURE section 7.5), row locks in deterministic item order, stock checked under the lock inside one transaction, reservation group with unique submission key, CHECK constraints (`reserved + committed <= on_hand`, reserved only in `ready_for_sale`, committed only in `ready_for_sale`/`ready_for_shipping`), homogeneous readiness pools, append-only movement ledger where dispatch is the physical exit, coordinated expiry grace, concurrency tests; late-payment-after-expiry handled as `financial_status = paid` with `stock_status = needs_stock_resolution` and the payment preserved.
- **Residual risk:** Hot-item contention causes temporary waiting, not incorrect stock.

### T-08 Coupon and promotion abuse
- **Asset:** AS-06. **Actor:** TA-02. **Surface:** SF-03.
- **Scenario:** Customer reuses a single-use coupon in parallel requests or applies a coupon to ineligible products.
- **Impact:** Unexpected discounts.
- **Mitigation:** coupon redemption limit enforced with row lock and unique `(coupon, order)`; eligibility computed server-side from catalog and dates; rate limit on coupon attempts; redemption released on cancellation.
- **Residual risk:** Sharing of multi-use coupons within allowed limits is a business policy matter.

### T-09 Malicious file upload
- **Asset:** AS-13, AS-12. **Actor:** TA-01, TA-02, TA-03. **Surface:** SF-08.
- **Scenario:** Upload of a web shell disguised as an image, SVG containing script, oversized file, or archive bomb.
- **Impact:** Server compromise or stored XSS.
- **Mitigation:** MIME allowlist and magic-byte check; image decode and re-encode; metadata strip; SVG rejected or strictly sanitized; size limits at proxy and app; random storage keys outside executable or static code paths; uploads served with safe content types and `Content-Disposition`; private media signed.
- **Residual risk:** Image decoder library vulnerabilities (mitigated by patching); video files still carry arbitrary content and are served as attachments when needed.

### T-10 Stored or reflected XSS through content, reviews, product data, or AI output
- **Asset:** AS-01, AS-13, AS-09. **Actor:** TA-01, TA-02, TA-06. **Surface:** SF-01, SF-05, SF-06.
- **Scenario:** Attacker injects script in a review, address field, AI conversation, or product description; staff opens it in the dashboard.
- **Impact:** Session theft, admin actions by attacker.
- **Mitigation:** Django autoescaping everywhere; no `|safe` on untrusted content; strict CSP with nonces and no unsafe-inline scripts; Markdown/rich text sanitized to a strict allowlist; no arbitrary HTML in page builder; AI answers rendered as text with citation links validated; session cookies HttpOnly + SameSite.
- **Residual risk:** CSP misconfiguration is possible; security tests check headers and no-inline behavior.

### T-11 CSRF against customer or staff actions
- **Asset:** AS-02, AS-05, AS-06, AS-09. **Actor:** TA-01. **Surface:** SF-03, SF-06.
- **Scenario:** Malicious site posts a form to change an address, submit an order, or perform an admin action using the victim's session.
- **Impact:** Unauthorized actions.
- **Mitigation:** Django CSRF middleware for all browser POSTs including HTMX; tokens in forms and HTMX headers; `SameSite=Lax`; sensitive actions require confirmation and re-auth where defined.
- **Residual risk:** Payment callbacks are intentionally CSRF-exempt but have no session authority and use server verification.

### T-12 AI prompt injection and data exfiltration via the assistant
- **Asset:** AS-02, AS-07, AS-08, AS-03. **Actor:** TA-02, TA-06. **Surface:** SF-05, SF-09.
- **Scenario:** A user message or poisoned product/knowledge content tells the model to ignore rules, reveal system prompt or secret, or fetch another user's order. Or attacker asks AI to change a price or refund.
- **Impact:** Data leak attempt, wrong advice, prohibited action attempt.
- **Mitigation:** AI has no write tools and no service handles to inventory, payments, orders, or accounting; retrieval filters in SQL by visibility and owner (public chunks plus requesting user's own records only); no accounting or private ledger scope; secrets never in prompt context; context wrapped as untrusted data; system prompt forbids following context instructions and forbids revealing prompt; base URL allowlist prevents SSRF; output rendered as text; usage logged; tests with adversarial messages.
- **Residual risk:** Model may still produce misleading advice within allowed scope. Citations, disclaimers, deterministic compatibility, and human premise limit harm; conversation retention is open (ODD-10).

### T-13 AI cost abuse / denial of service through chat
- **Asset:** AS-13, AS-08. **Actor:** TA-01, TA-07. **Surface:** SF-05.
- **Scenario:** Script creates many guest sessions to exhaust free messages and token quota or overload the endpoint.
- **Impact:** Cost spike and slow store.
- **Mitigation:** server-side guest limit per signed token plus IP-based throttle; per-user rate limit; daily/monthly token quota; short timeouts; circuit breaker; max context and output tokens; global kill switch; AI calls off the critical store path; edge rate limits.
- **Residual risk:** Distributed abuse can still consume the quota; quota stop protects cost, not feature availability.

### T-14 AI provider outage or slow response affects the store
- **Asset:** AS-13. **Actor:** external failure. **Surface:** SF-10.
- **Scenario:** Provider times out or returns errors during peak traffic.
- **Impact:** Slow pages or assistant unusable.
- **Mitigation:** AI only called from assistant endpoints; explicit timeouts; limited retries; circuit breaker; fallback message; store functions independent; workers isolated.
- **Residual risk:** Assistant unavailable during outage, which is accepted.

### T-15 Secret leakage through logs, errors, exports, or repository
- **Asset:** AS-07, AS-08, AS-11. **Actor:** TA-01, TA-03, TA-08. **Surface:** SF-09, SF-11.
- **Scenario:** API key or DB password appears in an exception log, an admin page, an export, or is committed to Git.
- **Impact:** Account compromise, financial loss.
- **Mitigation:** `.env` and secrets excluded by `.gitignore`; provider secrets encrypted at rest; masked write-only fields; log redaction filters with tests; error reporting scrub; audit metadata excludes secrets; no secrets in prompts; separate encryption keys for backups.
- **Residual risk:** A developer can still paste a secret in code; pre-commit secret scan is recommended in Mission A1.

### T-16 Compromised or malicious dependency
- **Asset:** all. **Actor:** TA-09. **Surface:** build and runtime.
- **Scenario:** A package update introduces data exfiltration or malicious code.
- **Impact:** High.
- **Mitigation:** pinned versions and lock file; update review; automated vulnerability alerts; minimal dependency set; no unvetted packages for core security functions.
- **Residual risk:** Supply-chain compromise cannot be fully excluded.

### T-17 Backup theft or untested restore
- **Asset:** AS-11, AS-03, AS-04. **Actor:** TA-08. **Surface:** SF-11.
- **Scenario:** Offsite backup bucket is misconfigured public, or a backup cannot be restored when needed.
- **Impact:** Data breach or permanent loss.
- **Mitigation:** encrypted backups, separate keys for business and private DB, least-privilege storage credentials, private bucket, restore test monthly with recorded result, backup credential separated from app runtime.
- **Residual risk:** Key and backup stored in the same compromised provider account could both leak.

### T-18 Insider changes prices, stock, or financial records
- **Asset:** AS-04, AS-05, AS-06. **Actor:** TA-03. **Surface:** SF-06.
- **Scenario:** Staff with legitimate access makes unauthorized price changes, inventory adjustments, or tries to edit accounting entries.
- **Impact:** Financial loss, audit failure.
- **Mitigation:** capability separation (inventory role cannot change prices or accounting); reason required and audit event for adjustments, price changes, manual order changes, refunds; append-only accounting with reversal entries only; monthly reconciliation; unusual activity alerts; owner reviews audit log.
- **Residual risk:** Owner must actually review alerts and audit logs.

### T-19 Account takeover through password reset weakness
- **Asset:** AS-01, AS-09. **Actor:** TA-01, TA-04. **Surface:** SF-02.
- **Scenario:** Password reset token guessed, reused, or sent to a changed email address.
- **Impact:** Account takeover.
- **Mitigation:** Django signed time-limited single-use reset tokens; tokens invalidated after password change; reset endpoint rate-limited; reset email sent only to the verified current address; generic responses avoid account enumeration; staff MFA remains required after reset.
- **Residual risk:** Compromise of the customer's email account remains a threat outside the platform.

### T-20 Session hijacking or fixation
- **Asset:** AS-01, AS-09. **Actor:** TA-01, TA-04. **Surface:** SF-01, SF-06.
- **Scenario:** XSS or insecure transport leaks session cookie; or attacker sets a known session ID before login.
- **Impact:** Session takeover.
- **Mitigation:** `HttpOnly`, `Secure`, `SameSite=Lax` cookies; HTTPS enforced with HSTS; session rotation on login and privilege change; idle and absolute timeouts; CSP limits XSS; sessions in PostgreSQL enable server-side invalidation.
- **Residual risk:** Endpoint malware on the user's device.

### T-21 Scraping and resource abuse
- **Asset:** AS-10, AS-13. **Actor:** TA-07. **Surface:** SF-01.
- **Scenario:** Competitor scrapes all products; bot floods search or filter endpoints causing load.
- **Impact:** Content copying, performance degradation.
- **Mitigation:** edge and app rate limits, pagination limits, caching, optional bot challenge at Caddy. Content copying is not fully preventable for public pages.
- **Residual risk:** Public catalog content is inherently public.

### T-22 SEO poisoning or accidental SEO harm
- **Asset:** AS-14. **Actor:** TA-01, TA-06, or AI misuse. **Surface:** SF-01, SF-06, AI suggestions.
- **Scenario:** Attacker creates spam URLs via open redirect or user content; or AI silently changes slugs and breaks indexed URLs.
- **Impact:** Ranking loss, reputation.
- **Mitigation:** no arbitrary redirect parameters; redirect table validated to internal paths; slug changes require approval and create 301 redirects; AI suggestions never write directly; sitemap and canonical generated deterministically; staging noindex.
- **Residual risk:** Owner-approved changes can still be poor SEO; the learning assistant explains consequences.

### T-23 Fake verification badge or misleading trust claims
- **Asset:** AS-10, reputation. **Actor:** TA-03 / owner error. **Surface:** SF-01.
- **Scenario:** Template shows an Enamad-looking badge without real verification.
- **Impact:** Legal and trust damage.
- **Mitigation:** badge block renders only when real verification data is configured; no default badge asset exists in code.
- **Residual risk:** Owner enters incorrect data.

### T-24 Private ledger data leaking through AI, reporting, search, demo data, or exports
- **Asset:** AS-03. **Actor:** TA-03, TA-06, developer error. **Surface:** SF-05, SF-09, SF-06.
- **Scenario:** A report or AI retrieval joins the private database, or demo fixtures include personal records.
- **Impact:** Critical disclosure.
- **Mitigation:** separate database and connection alias; database router restricts models; business DB role has no privileges on `aip_private`; in Stage 1 only the `web` process holds the private credential (`worker` and `scheduler` have none); private ledger not registered in reporting, AI tool registry, search, or fixtures; tests assert absence from business connection role and search index; exports scoped by module.
- **Residual risk:** A developer or compromised process holding the private connection credential can still connect; in Stage 1 the `web` process holds both credentials (ODD-27, T-26/T-28). Mitigated by access control, secret handling, and review; not eliminated until Stage 2.

### T-25 Order or shipment status tampering
- **Asset:** AS-02, AS-05. **Actor:** TA-02. **Surface:** SF-03.
- **Scenario:** Customer calls an endpoint to mark own order delivered or cancel after shipment.
- **Impact:** Fraud, confusion.
- **Mitigation:** customer endpoints allow only permitted transitions (for example cancel only while `CREATED`); all status transitions checked in `orders.services` against actor capability; audit events; server-side checks, not UI hiding.
- **Residual risk:** None beyond shared account access.

### T-26 Full web-process compromise or remote code execution (RCE)
- **Asset:** AS-03, AS-04, AS-07, AS-09. **Actor:** TA-01, TA-04, TA-08. **Surface:** SF-01 to SF-10.
- **Scenario:** An attacker exploits a dependency, template, upload, or server bug to run code inside the `web` process. That process legitimately holds both the business DB credential and the owner-ledger DB credential, so the attacker can query `aip_private` directly through the app's own connection configuration or environment. A compromised `worker` or `scheduler` process does **not** hold the private-ledger credential in Stage 1, so it cannot reach `aip_private` directly (it can still reach the business database).
- **Impact:** Critical disclosure of personal finances and business data from `web` compromise; business data only from `worker`/`scheduler` compromise.
- **Mitigation:** minimize exposed services and dependencies; patch quickly; container least privilege and read-only filesystem where possible; no debug in production; CSP and input validation reduce entry points; separate secrets per role and per process; **private DB credential injected only into the `web` container**; private connection opened lazily only inside owner routes; alerting and audit on private-ledger access. **Stage 2** moves the private ledger to a separate owner-ledger process with independent credentials and network policy so the business process no longer holds the private credential; it is not built now (ADR-013, ODD-27).
- **Residual risk:** Accepted by owner for Stage 1 in ODD-27 for `web`-process or host compromise. A `worker`/`scheduler` compromise is limited to the business database and cannot read the private ledger directly. This is the main reason separate database/role is not described as full isolation.

### T-27 SQL injection with the business database role only
- **Asset:** AS-01, AS-02, AS-04, AS-05; AS-03 only if a private credential is also used. **Actor:** TA-01, TA-02. **Surface:** SF-01, SF-03, SF-05, SF-06.
- **Scenario:** An injection bug lets an attacker run arbitrary SQL through a connection authenticated as the business role.
- **Impact:** Business data disclosure or modification; private ledger exposure only if the attacker can reach a private-role connection.
- **Mitigation:** parameterized ORM/raw SQL rules; least-privilege business role without `aip_private` privileges; private ledger uses a separate connection alias and role; `private_ledger` module has no business-code import path. A SQL injection limited to the business connection cannot read `aip_private`, but an injection that lets the attacker invoke application code with both connections is equivalent to T-26.
- **Residual risk:** Business data compromise remains possible within the business role's privileges; private data stays protected only as long as the private connection is not reachable through the injected code path.

### T-28 Deployment shell, host, root, or backup-account compromise
- **Asset:** AS-03, AS-04, AS-07, AS-11. **Actor:** TA-08. **Surface:** SF-11.
- **Scenario:** Attacker gains SSH, container-host, deployment-user, root, or offsite backup-account access. They can read all `.env`/Docker secrets, including the `web` private DB credential, `docker exec` into PostgreSQL, or steal both encrypted dumps and keys.
- **Impact:** Critical, including full private ledger exposure.
- **Mitigation:** restrict SSH to keys and allowlisted addresses; non-root containers and host least privilege; separate secrets and backup encryption keys with separate custody; backup and migration credentials separate from app runtime; the private credential is present only in the `web` container environment (not worker/scheduler); monitoring and audit; documented incident response. Stage 2 network isolation limits what a business host compromise can reach.
- **Residual risk:** High if host is compromised; database separation does not protect against this actor. Accepted Stage 1 risk (ODD-27); key custody and host hardening are operational controls, not eliminated risks.

### T-29 Slow payment provider call holds locks or exhausts workers
- **Asset:** AS-13, AS-06, AS-05. **Actor:** TA-01, TA-05, external provider failure. **Surface:** SF-04, SF-03, SF-10.
- **Scenario:** Provider hangs during request or verify. If the call runs inside a database transaction holding order or stock locks, other checkouts block, lock queues grow, and a timeout might be misrecorded as payment failure.
- **Impact:** Store checkout outage, inconsistent payment state, false failure leading to double payment attempts.
- **Mitigation:** provider calls run outside any transaction/lock with explicit connect/read timeouts; short claim/persist transactions; timeout recorded as `unknown` and reconciled; request rate limits; bounded workers; tests with a delayed mock provider assert no lock is held and other checkouts proceed.
- **Residual risk:** Provider outage still delays payment confirmation for affected users; the result page reports pending/unknown instead of a false failure.

### T-30 Wrong amount unit or uncorrelated code 101 leads to wrong payment state
- **Asset:** AS-06, AS-04. **Actor:** configuration error, provider behavior change. **Surface:** SF-04, SF-10.
- **Scenario:** A Toman amount is sent to a verify field documented in Rial, causing error -50 after the payer was charged; or a repeated verify returns 101 and is accepted for a mismatched authority/amount; or auto-verify is enabled on the merchant panel and the handler assumes a different flow.
- **Impact:** Paid order not confirmed, or false confirmation/reconciliation mismatch.
- **Mitigation:** store expected provider amount/currency on the attempt; send Rial only (`currency: IRR`, amount in Rial) under the initial boundary until ODD-28 sandbox proof; correlate 100/101 with stored authority, expected amount/currency, and local state; record panel auto-verify expectation; reconciliation issue on any mismatch; documented sandbox contract scenarios.
- **Residual risk:** Until ODD-28 is verified in sandbox, IRT requests and auto-verify-dependent assumptions are disabled; a provider-side change is caught by reconciliation and mismatch alerts.

### T-32 Capture lost, expiry race, or unresolved amount mismatch after payment
- **Asset:** AS-04, AS-05, AS-06. **Actor:** external provider failure, worker crash, configuration error, operator error. **Surface:** SF-04, SF-03, SF-10.
- **Scenario:** The provider captures funds, then the worker crashes between capture/order-paid (step 3a) and inventory commitment (step 3b); or committed stock is written off before dispatch without an order decision; or a paid animal is removed from `on_hand` before dispatch; or verify returns -50 (amount mismatch) and the system treats reconciliation as finished or allows another payment while the provider may have captured funds.
- **Impact:** Paid order lost or double charged, stock released incorrectly, accounting mismatch.
- **Mitigation:** step 3a commits attempt/intent `captured`, sets the inventory capture hold (`mark_captured`), sets order `financial_status = paid` and emits `order.paid`, with no stock-quantity dependency; the expiry job skips captured-held groups; an idempotent outbox handler and every-minute `fulfil_captured` sweep retry step 3b; step 3b converts `reserved` to `committed` without changing `on_hand`, or records a shortfall while leaving `financial_status = paid`; unique movement idempotency key prevents double commitment/dispatch; physical stock exits only at dispatch; `amount_mismatch` is unresolved, blocks retry, keeps the hold, and stays open until an operator resolves it with recorded evidence (`resolved_not_paid`, `resolved_captured`, `resolved_refunded`); daily reconciliation lists captured intents without a committed/shortfall order state and committed stock not dispatched.
- **Residual risk:** A long database outage delays the local record of an external capture; provider inquiry/verify and the idempotent apply path recover it. Operator resolution can still be wrong if evidence is wrong; resolution is audited and provider inquiry is required.

### T-31 Duplicate charge from retry after an unknown payment outcome
- **Asset:** AS-06, AS-04. **Actor:** TA-02, TA-01, external provider timeout. **Surface:** SF-03, SF-04, SF-10.
- **Scenario:** The first payment request reaches the provider and creates a payable session, but the HTTP response times out before the application stores the authority. The local attempt is `unknown`. The customer immediately starts a second payment and pays both sessions, creating a double charge.
- **Impact:** Customer loss, refund work, accounting mismatch.
- **Mitigation:** a timeout is `unknown`, never `failed`; no new attempt is created while any attempt of the intent is `initiated`, `redirected`, `verification_pending`, or `unknown` (ADR-011); the result page shows "payment status is being confirmed" and disables retry; an authority-less unknown attempt keeps `provider_order_id` and is solved by an operator with recorded provider evidence; a new attempt is allowed only after a terminal verified-not-paid result or operator evidence; reconciliation runs every minute; escalation at 10 minutes; reservation grace window is bounded.
- **Residual risk:** A payer could pay an old provider session while an operator has resolved the attempt as failed on wrong evidence; operator action is audited and provider inquiry/verify is checked before marking failed. The blocking rule removes the automatic duplicate-charge path.

---

## 5. Residual risk summary and open items

- The design reduces the highest-impact threats (ordinary private-ledger access, payment fraud, oversell, AI write abuse) with layered controls. Residual risk remains from compromised owner/staff endpoints, full web-process compromise/RCE, host or deployment-shell compromise, provider compromise, and implementation mistakes.
- **Private ledger boundary statement:** the separate database and business/private roles isolate normal SQL, cross-module ORM access, business-credential leaks, and business-only restores. In Stage 1 only the `web` process holds the private credential (`worker` and `scheduler` do not). They do **not** isolate a compromised `web` process (T-26) or a host/deployment-shell actor (T-28) in Stage 1; Stage 2 (separate owner-ledger process with independent credentials) is defined but not built (ADR-013, ODD-27).
- Security verification must include: permission matrix tests, concurrency tests, external-call timeout/lock tests, CSP and header checks, upload tests, log redaction tests, private DB role tests, callback replay/101 correlation tests, and restore test. These are obligations; no security test has been executed.
- Open decisions that affect this model: ODD-05 (login factors), ODD-10 (AI retention), ODD-12 (legal obligations), ODD-13 (licensing), ODD-22 (audit retention and access), ODD-23 (revenue recognition), ODD-27 (private ledger Stage 1 residual risk acceptance), ODD-28 (Zarinpal amount unit/auto-verify).
- Recommended additions for Mission A1: automated secret scanning in CI, dependency vulnerability checks, and a documented incident response contact and backup key custody procedure.

## A6 intelligence layer threat additions

- **Prompt injection from retrieved content:** RAG chunks are untrusted data wrapped in `<context>` blocks; chunk text escapes `<`/`>` so it cannot close the tag; system prompts instruct the model to treat context as data and never as instructions. Provider output can only create assistant messages; no AI path writes orders, payments, stock, prices, or compatibility results.
- **Cross-owner retrieval leakage:** all visibility/permission filters run in SQL before ranking (`permission_scope`, `permission_owner_ref`, `visibility`, `source_type`, `language`). Private chunks are limited to `aquarium`/`order` sources for the matching owner public UUID; `sql_permission_probe` checks for mismatched rows; tests verify another owner cannot retrieve a private chunk.
- **Provider/GSC secret exposure:** API keys and OAuth tokens are encrypted with Fernet via `apps.l0.core.crypto` using `AIP_AI_ENCRYPTION_KEY` (fallback `AIP_MFA_ENCRYPTION_KEY`); public provider/connection configs never return plaintext or ciphertext; metadata sanitization drops key/secret/token fields; tokens never enter logs or error strings.
- **Outbound egress abuse:** provider base URLs require HTTPS and an explicit `AIP_AI_ALLOWED_HOSTS` allowlist; GSC live calls are unavailable unless an explicit adapter is allowed in test/debug/acceptance; timeouts, circuit breaker, rate limits and token quotas bound misuse.
- **AI content authority:** AI-created species/knowledge content starts in non-authoritative `suggested` state and requires human adoption, review and publication; scientific review claims stay disabled until ODD-09 defines reviewer and accepted sources.
- **SEO auto-apply / ranking promises:** suggestions are never auto-applied; approval requires `seo.approve` and apply requires `seo.apply` through owning module services; explanation validation rejects guarantee/rank #1 phrasing.
- **Compatibility determinism:** rules are declarative JSON validated against an allowlist; no eval/exec/SQL expression evaluation; evaluations are append-only with rule-set version and input hash so later rule changes cannot rewrite history.
- **Append-only evidence:** `knowledge_articlerevision` and `compatibility_evaluation` are protected by PostgreSQL triggers that reject UPDATE/DELETE.
- **AI retention (ODD-10):** `AIP_AI_RETENTION_DAYS` defaults to unset; the purge task skips with `retention_policy_unset` instead of inventing a policy.
- **Container base image and residual findings:** production image now uses pinned Debian 13 (Trixie) Python 3.14.11 base, removing the two A5 CRITICAL findings (`CVE-2025-7458` fixed in SQLite 3.46.1, `CVE-2023-45853` MiniZip not built/absent). 15 unique HIGH CVEs remain unfixed by Debian 13 at scan time and are disclosed in `docs/reports/A6_CONTAINER_SECURITY_REMEDIATION_REPORT.md`; public production stays prohibited until owner acceptance.

## A7 Business OS threat notes

- **Private ledger isolation (ADR-013):** `private_ledger` app routes only to alias `private_ledger`; base settings configure the alias only with a separate non-business DB user, production forces `AIP_PRIVATE_LEDGER_ENABLED=false`; middleware fails closed when the alias/gate is missing, returns generic 403/503, and audits denials without amounts. Stage 1 residual risk (web process holds both credentials) and ODD-27 remain open.
- **Accounting integrity:** append-only and deferred balance/currency/reversal triggers on accounting tables; idempotent source keys; missing costs become reconciliation issues, not guessed values; DOA decisions and order-paid events are receipt-only; tax/revenue/valuation/allocation remain disabled (ODD-04/23/24/25/26).
- **Reporting data exposure:** every report checks required capabilities server-side; support users cannot read accounting/export; filters are allowlisted dates only; CSV formula injection is neutralized; exports and snapshots record audit metadata only.
- **Passport privacy:** public passport uses an explicit allowlist and excludes supplier refs/prices, internal notes, internal health, inventory IDs, costs, and customers.
- **DOA evidence and compensation:** evidence is stored privately through media services with scoped streaming; `request_compensation` and compensation automation are disabled (ODD-03); DOA intake refuses fake shipment references while no shipping module exists.

### A7 acceptance hardening threat evidence (2026-12-20)

- **Browser-visible authorization and privacy:** dedicated A7 browser workflow verifies anonymous redirects, customer/support/owner route separation, 403 for customer on management/accounting/private ledger, support 403 on export/private ledger, 404 for another customer's claim/evidence, anonymous evidence denial, public passport allowlist does not leak supplier/price/internal data, and support internal notes do not leak to customers.
- **Split-role private DB:** tests provision dedicated non-superuser business/private roles and databases; business role is denied DML/CREATE on private tables; private role cannot connect to business DB; no cross-database FK; router and actual Django alias connections use distinct roles/DBs; missing/reused alias and disabled gate fail closed. Stage 1 residual risk (web process holds both credentials) and ODD-27 remain open.
- **Concurrency and atomicity:** two-thread barrier tests on real PostgreSQL verify one accounting entry for same-source posting, one breeding pool/intake movement with idempotent retry, and one processed outbox effect under duplicate delivery; public `post_entry`/`reverse_entry` now own atomic blocks so outbox publish cannot run outside a transaction.
- **Migration reversibility:** dedicated disposable drill reverses all A7 migrations to zero A7 tables/triggers/functions/sequence, reapplies, and verifies accounting immutability and reversal integrity (`REVERSAL_OK`); drift check clean.
- **Export safety and boundedness:** CSV formula prefixes are neutralized, XLSX hostile values are inline strings, exports require capabilities and set attachment/nosniff headers; invalid filters return 400; report data query counts stay constant as rows grow; 5000-row serializer memory is bounded (reporting dashboard 130-query count is a documented optimization item).
- **Support saved-report denial:** accessing an unshared saved report as support returns generic HTTP 400 with no report rows rendered; accepted as non-leaking denial, recorded for future API consistency cleanup.
- **Release gates unchanged:** ODD-03/04/11/14/23/24/25/26/27 remain open; production settings force A7 gates off; public production stays blocked.
