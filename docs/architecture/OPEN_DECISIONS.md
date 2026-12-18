# Open Decisions Register

- **Date opened:** 2026-12-15
- **Last revised:** 2026-12-17 (Mission A3 — added ODD-29 outbox archive history-table retention, ODD-30 returned StockUnit physical presence, ODD-31 committed/reserved/packed livestock loss resolution, ODD-32 automatic StockUnit allocation selection; ODD-23 to ODD-32 remain open and none of them block Mission A1/A2/A3 independent work, only ODD-08 blocks A1 start)
- **Owner of resolution:** Product owner (business decisions), technical lead (technical decisions)

These decisions are unresolved. The architecture does not invent answers for them. Each entry records what is known, what is unknown, options, risks, next action, and the phase it blocks.

**Mission A1 Foundation rule:** only **ODD-08** (version acceptance) blocks Mission A1 start. **ODD-23, ODD-24, ODD-25, ODD-26, ODD-27, and ODD-28 do not block the technical Foundation mission**; they block the named business modules/features below. They remain open until the owner (and accounting reviewer where named) records a decision.

**Blocking levels:**
- **Blocks implementation start:** a mission cannot start until this is decided or accepted.
- **Blocks architecture-level module start:** a module or feature slice in Priority A/B cannot be completed without this.
- **Blocks release:** work can start with configuration placeholders, but the feature cannot go live.
- **Deferrable:** no Priority A work is blocked. Resolve before the named phase.

Cross-reference: requirement IDs come from [PRODUCT_BASELINE.md](../product/PRODUCT_BASELINE.md). Temporary technical assumptions are marked `A-nn` in [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md#18-assumptions).

---

## A. Business-owner decisions

### ODD-01 — Retail-only versus wholesale
- **Status:** Open
- **Known:** Store sells live animals and aquariums to retail customers. Accounts are required for purchase.
- **Unknown:** Whether B2B/wholesale pricing, minimum order quantities, or business accounts are in scope.
- **Options:** (a) Retail only; (b) retail plus wholesale price lists and account tiers; (c) retail now with a price-list concept reserved.
- **Risks:** Adding wholesale later touches pricing, promotions, tax, and checkout. Not adding it early is cheap to model because pricing is already a service.
- **Next action:** Owner decides. If (b), add a pricing-tier decision before the catalog pricing slice.
- **Blocks:** Catalog pricing slice design detail (blocks release). Does not block architecture.

### ODD-02 — Shipping methods, providers, and geographical coverage
- **Status:** Open
- **Known:** Candidate methods: Tehran courier for eligible live animals, pickup, dedicated aquarium delivery, separate equipment/accessories methods. Zones, prices, limits, days, seasonal rules are admin-configurable.
- **Unknown:** Providers, covered cities, price model, weight and size rules, delivery time windows, seasonal restrictions.
- **Options:** Configurable Shipping Engine with admin data only (no external provider API at first); later add provider integrations.
- **Risks:** Shipping rules built on invented data are wrong. No live-animal shipping can go live until this is decided.
- **Next action:** Owner provides the method list, zones, prices, and eligibility rules as a data table. Architecture supports this without code changes.
- **Blocks:** Shipping engine live configuration, checkout release (blocks release). Does not block shipping engine core design.

### ODD-03 — DOA (dead-on-arrival) and compensation policy
- **Status:** Open
- **Known:** DOA claims module is required (Priority B). A claim can reference a shipment item, photos, and inventory loss.
- **Unknown:** Claim window, evidence required, refund/replacement policy, who approves.
- **Options:** (a) Replacement only; (b) refund to store credit; (c) money refund; (d) per-item policy.
- **Risks:** Policy drives refund flow, accounting reversal, and customer messaging. Accounting impact differs per option.
- **Next action:** Owner writes the policy. Until then, build the claim intake and evidence storage only.
- **Blocks:** DOA compensation automation, refund-to-claim linkage (deferrable until Priority B).

### ODD-04 — Pricing, taxes, and applicable charges
- **Status:** Open
- **Known:** Prices are shown and charged in the store. Zarinpal documents `amount` in IRR or IRT. Tax rules are not stated.
- **Unknown:** Whether VAT or other charges apply, how they are displayed, invoice requirements, rounding rules.
- **Options:** (a) Tax-inclusive prices with a single configured rate; (b) tax-exclusive with a separate line; (c) no tax line initially.
- **Risks:** Tax logic invented in code can cause legal and accounting errors. Money calculations must record tax explicitly per line.
- **Next action:** Owner or accountant provides tax treatment and invoice fields. Store tax fields on order lines even if zero.
- **Blocks:** Checkout totals, invoice design, and accounting tax postings (blocks release). Financial ledger reserves a tax account but does not define rates.

### ODD-05 — Authentication and SMS verification provider
- **Status:** Open
- **Known:** Registration is required for purchase. Iranian market. SMS provider is not named.
- **Unknown:** Whether phone number is required, whether SMS OTP is used for registration/login, which provider (cost, delivery rate).
- **Options:** (a) Email + password, optional phone; (b) phone + OTP primary; (c) both, configurable.
- **Risks:** Provider selection changes the identity module flows. SMS cost and failure behavior affect login availability.
- **Next action:** Owner decides login method and chooses a provider after checking current pricing and API docs.
- **Blocks:** Identity module login flows beyond email/password (blocks release of phone verification). Architecture is neutral: provider is behind a `NotificationChannel` interface.

### ODD-06 — Media storage and CDN provider
- **Status:** Open
- **Known:** Media library requires variants, metadata, usage, and rights. Storage provider and CDN are open.
- **Unknown:** Local disk versus S3-compatible object storage, CDN provider availability inside Iran, cost, upload limits.
- **Options:** (a) S3-compatible object storage with CDN; (b) VPS disk with a local image optimizer; (c) provider-native image service.
- **Risks:** Local disk ties media to one server and complicates backup. Choosing a provider with poor reachability inside Iran hurts page speed, especially on mobile networks.
- **Next action:** Owner tests candidate providers from Iran and confirms budget.
- **Blocks:** Production media configuration and performance budget sign-off (blocks release). The media module uses a storage abstraction (ADR-016), so development is not blocked.

### ODD-07 — VPS budget and specifications
- **Status:** Open
- **Known:** The target is a single VPS with Docker Compose. No size or budget is fixed.
- **Unknown:** vCPU, RAM, disk, bandwidth, provider location, budget per month.
- **Options:** Any Docker-capable Linux VPS with at least the capacity to run PostgreSQL, Redis, web, worker, scheduler, and reverse proxy.
- **Risks:** Undersized RAM causes database and worker contention. Over-sized hosting wastes money.
- **Next action:** Owner sets a monthly budget. Technical lead sizes after staging load test.
- **Blocks:** Production provisioning (blocks release). Development and staging can run on a smaller host.

### ODD-09 — Scientific sources and review process
- **Status:** Open
- **Known:** Knowledge content and species profiles need sources, scientific review, human approval, and review dates.
- **Unknown:** Who is the reviewer, which sources are accepted, review frequency, citation format, disclaimer text.
- **Options:** (a) Owner as reviewer with a named source list; (b) external aquatics expert reviewer; (c) two-tier: owner approves, expert spot-checks.
- **Risks:** Without defined review, the platform cannot claim reviewed guidance and could publish harmful advice.
- **Next action:** Owner defines reviewer role and an initial accepted-source list.
- **Blocks:** Publishing any knowledge article or species profile as reviewed (blocks Priority B release). Content models are not blocked.

### ODD-10 — AI conversation retention and deletion
- **Status:** Open
- **Known:** Guest and user conversations are stored server-side. Privacy controls are required.
- **Unknown:** Retention period, deletion on request, whether guest conversations expire, data sent to external LLM providers and its storage policy.
- **Options:** (a) Keep 90 days then purge; (b) keep until user deletes; (c) detailed retention per actor type; (d) default purge with owner exception.
- **Risks:** Storing personal data in prompts or conversations longer than needed creates privacy exposure.
- **Next action:** Owner decides with legal input if required. Implement a configurable retention job from the start; set default to shortest reasonable option only after decision.
- **Blocks:** AI conversation production release (blocks release of AI). AI gateway design is not blocked.

### ODD-11 — Accounting record retention
- **Status:** Open
- **Known:** Financial records are immutable/auditable.
- **Unknown:** Legal retention period, required invoice fields, archival format.
- **Options:** Keep indefinitely; keep N years online and archive rest.
- **Risks:** Deleting records too early can violate obligations; keeping too much increases storage and privacy risk.
- **Next action:** Owner or accountant sets the period. The ledger is append-only, so retention only affects archival and purge tooling.
- **Blocks:** Accounting archival tooling (deferrable to Priority B).

### ODD-12 — Legal requirements for selling and shipping live species
- **Status:** Open
- **Known:** Live shrimp and fish are sold in Iran. Legal rules are not stated.
- **Unknown:** Permits, age limits, shipping restrictions, animal welfare claims, consumer return rights, distance-selling rules, Enamad requirements.
- **Options:** Owner obtains local legal advice and records the rules as admin configuration (shipping restrictions, disclaimers).
- **Risks:** Unchecked legal requirements can block operations or create liability.
- **Next action:** Owner confirms requirements before enabling live-animal sales. System supports configurable restrictions and disclaimers; it does not invent legal text.
- **Blocks:** Live-animal public release (blocks release). Not blocking architecture.

### ODD-13 — Open-source license and media licensing model
- **Status:** Open
- **Known:** Repository is public. Media library stores rights and licensing info.
- **Unknown:** Code license, rules for contributed photos, whether product photos may be reused.
- **Options:** Proprietary with public documentation; standard open-source license (e.g., MIT/Apache-2.0); source-available license.
- **Risks:** Public repository without a license is legally ambiguous for contributors.
- **Next action:** Owner adds a LICENSE file and a media rights policy. README states license is not chosen.
- **Blocks:** Accepting external contributions (deferrable). Not blocking implementation.

### ODD-14 — Owner private ledger reporting requirements
- **Status:** Open
- **Known:** Private ledger holds personal investments, withdrawals, transactions, accounts, assets, liabilities, and private reports. Owner-only.
- **Unknown:** Exact reports, account types, currencies, whether multi-currency is needed, asset valuation method.
- **Options:** Minimal manual ledger first; full portfolio reporting later.
- **Risks:** Over-building before needs are known. The isolation design is fixed in ADR-013 (Stage 1 residual risk in ODD-27).
- **Next action:** Owner lists required reports and account types before Priority B private ledger implementation.
- **Blocks:** Private ledger implementation (deferrable; Priority B). Isolation architecture is complete.

### ODD-16 — Final brand name and domain
- **Status:** Open
- **Known:** Working name "Aquatic Intelligence Platform". Primary brand language is Persian and English.
- **Unknown:** Final name, domain, logo, brand voice.
- **Options:** Keep working name until launch; choose brand before public launch.
- **Risks:** Name changes touch templates, SEO metadata, email templates, and canonical URLs. Keep brand strings configurable in the CMS/platform config.
- **Next action:** Owner chooses before public launch.
- **Blocks:** Final public launch (blocks release); not blocking architecture.

### ODD-17 — Store currency unit and display
- **Status:** Open
- **Known:** Zarinpal documents IRR and IRT. Iranian retail commonly displays Toman.
- **Unknown:** Currency code for storage, display currency, rounding rule.
- **Options:** Store amounts in a base unit (IRR) with an explicit currency field; display in Toman or Rial by config.
- **Known architecture boundary (Mission A0.2):** canonical money is non-negative integer **Rial** with `currency_code = 'IRR'` on every amount; Toman is a display denomination only (1 Toman = 10 Rial) applied by one shared formatter; prices must be whole Toman (multiple of 10 Rial); no module converts silently. **ODD-17 remains open** for the owner to confirm storage/display preference; the canonical boundary is the only enabled configuration until confirmed. ODD-17 and ODD-26 share this representation and do not conflict (SYSTEM_ARCHITECTURE section 8.1).
- **Risks:** Mixing IRR and IRT silently causes 10x price errors. Every stored money value must carry an explicit unit.
- **Next action:** Owner confirms display preference (Rial or Toman) and accepts the canonical integer-Rial storage. Architecture requires explicit currency code regardless.
- **Blocks:** Catalog pricing and payment amount formatter (blocks release). Money type design is defined and safe to implement under the canonical boundary.

### ODD-19 — Missing-translation fallback behavior
- **Status:** Open
- **Known:** Persian and English are first-class. English can be disabled without deleting translations.
- **Unknown:** When English is enabled but an English translation is missing, should the page show Persian content, hide the item, or show an "untranslated" state.
- **Options:** (a) Hide item in missing language; (b) show fallback language with notice and canonical to fallback; (c) require translation before publish.
- **Risks:** Wrong fallback creates duplicate content for SEO. Hiding reduces catalog size in English.
- **Next action:** Owner and SEO technical lead decide. Temporary assumption A-02 applies until then.
- **Blocks:** English catalog publication (blocks release). Data model is not blocked.

### ODD-20 — Transactional email and notification provider
- **Status:** Open
- **Known:** Notifications module exists. Order and payment messages need email and possibly SMS.
- **Unknown:** SMTP provider, sender domain, deliverability setup (SPF/DKIM/DMARC), template languages.
- **Options:** Transactional email provider with API, or VPS SMTP relay, plus SMS provider from ODD-05.
- **Risks:** Poor deliverability causes missed order updates. Sending domain setup must happen before launch.
- **Next action:** Owner picks a provider after checking delivery to Iranian mailboxes and budget.
- **Blocks:** Transactional email go-live (blocks release). Notification interface is provider-neutral.

### ODD-23 — Revenue recognition trigger and accounting policy
- **Status:** Open (business-owner and accounting reviewer decision; **not** resolved by architecture)
- **Known:** Payment capture is a verified receipt of money. It is not automatically revenue. Physical dispatch is a separate inventory fact and delivery is a separate fulfilment fact; no revenue policy is inferred from dispatch, commitment, or delivery. The ledger design separates authorization, capture/receipt, customer advance/liability, revenue recognition, COGS, refund, gateway fee, settlement, and reversal (ADR-012). Canonical delivery facts are `shipment.delivered` (per partial shipment with delivered line quantities) and `order.completed` (all lines delivered); `order.delivered` is not a canonical event. The posting handler selects the event according to the chosen ODD-23 policy.
- **Unknown:** The point at which revenue and cost of goods sold are recognized (for example at verified capture, order completion, shipment/delivery, or another policy point); treatment of partial shipments, cancellations/returns, and DOA; whether the business needs a formal accrual policy or cash-basis reporting; whether the owner wants gross or net presentation of gateway fees.
- **Options:** (a) Recognize revenue and COGS at delivery (default accounting-sound option pending advice); (b) recognize at order completion; (c) recognize at verified capture if the owner and accountant confirm that fits the business; (d) another documented policy. The chosen rule must be written down and reviewed by the owner/accountant.
- **Risks:** Recognizing revenue at capture could misstate liabilities before delivery; delaying recognition without a policy could make reports misleading. The default before the decision records capture as clearing vs customer advance/liability and does not recognize revenue.
- **Next action:** Owner confirms the policy with an accounting reviewer and records the rule (including partial shipment/refund handling). Implementation maps the rule to posting handlers; no rate or policy is invented in code.
- **Impacts / blocks:** `payments` emits `payment.captured`; **blocked implementation modules:** `accounting` (revenue/COGS posting rules, advance accounts, P&L), `reporting` (revenue/profitability), breeding profitability; phase A7. Not blocked: checkout, payment capture (Priority A), Mission A1. Tax treatment remains ODD-04.

### ODD-24 — Inventory valuation and COGS cost method
- **Status:** Open (business-owner and accounting reviewer decision)
- **Known:** Inventory has unit cost references from intake and movements for sale, mortality, and loss. Priority B reports need inventory value, COGS, batch profitability, and capital tied up in inventory.
- **Unknown:** Valuation method for stock pools and individual animals: FIFO, weighted average, or specific identification (possibly different per product class, for example individual bettas vs batch shrimp). Treatment of freight/raising costs in unit cost and of write-downs.
- **Options:** (a) FIFO per item/batch; (b) weighted average per product/batch; (c) specific identification for individually tracked animals and a batch method for pools; (d) mixed by product type with a documented rule.
- **Risks:** Choosing a method after implementation can invalidate historical COGS and margin reports. Mixed methods need explicit rules and consistency.
- **Day-one data capture (A0.2):** intake unit cost and `cost_source`, movement `unit_cost_rial`/`cost_total_rial`, batch reference, mortality quantity and cost evidence, and cost provenance are captured from day one (ADR-012). No FIFO/weighted-average/specific-identification calculation is implemented before this decision.
- **Next action:** Owner and accounting reviewer select a method per inventory shape before accounting postings and profitability reports are built.
- **Impacts / blocks:** **blocked implementation modules:** `inventory` cost-layer calculation, `accounting` COGS and inventory valuation postings, `reporting` stock value and margin; phase A7. Not blocked: intake/movement cost capture, Mission A1. Until decided, cost is stored on intake/movements but valuation reports remain blocked/flagged.

### ODD-25 — Breeding cost allocation and mortality allocation
- **Status:** Open (business-owner and accounting reviewer decision)
- **Known:** Breeding records raising costs, water parameters, population estimates, and mortality per cycle/batch. Saleable batches enter inventory through intake.
- **Unknown:** How shared breeding costs (food, water, electricity, equipment, labor, quarantine) are allocated to batches; how mortality is treated in cost per surviving animal (absorbed by survivors, expensed as wastage, or split by policy); how colonies with multiple batches and culls are handled.
- **Options:** (a) Direct batch costing plus an explicit allocation basis for shared costs (for example population or tank-days); (b) standard cost per batch with variance; (c) expense breeding costs as incurred and use a simple average for inventory intake; (d) another documented method. Mortality treatment must be stated separately.
- **Risks:** An invented allocation can distort batch profitability and inventory cost. Mortality double counting (cost and lost units) is possible without a rule.
- **Day-one data capture (A0.2):** `BreedingCost` records date, category, amount in integer Rial, direct/shared flag, allocation-basis placeholder (nullable, not applied), batch/cycle association, evidence attachment, and actor; population estimates are kept for future allocation bases. No allocation is computed before the decision (ADR-012).
- **Next action:** Owner defines a defensible allocation method with the accounting reviewer and records it before breeding profitability or inventory cost capitalization is built.
- **Impacts / blocks:** **blocked implementation modules:** `breeding` profitability costing, `inventory` intake cost capitalization, `accounting` breeding cost/mortality postings, `reporting` breeding and batch profitability; phase A7. Not blocked: breeding cost facts from day one, Mission A1.

### ODD-26 — Functional currency and multi-currency support
- **Status:** Open (business-owner and accounting reviewer decision; distinct from ODD-17 storage/display unit)
- **Known:** The ledger design has one functional currency. ODD-17 decides the store currency unit and display (IRR/IRT). Payment providers may charge in IRR/IRT. The business may buy equipment or supplies in another currency.
- **Unknown:** Whether the accounting ledger must support foreign-currency transactions (for example purchases in USD/EUR or assets valued in another currency) in addition to one functional currency, or only one functional currency for the initial years.
- **Options:** (a) One functional currency only; all transactions are recorded in it and foreign-currency purchases are converted by an explicit manual rate before entry; (b) multiple transaction currencies with one functional currency: store transaction amount, functional amount, exchange rate, rate date, and a gain/loss account, with balancing rules; (c) full multi-currency reporting and remeasurement (out of initial scope).
- **Risks:** Leaving this implicit causes wrong conversions or a schema retrofit. Multi-currency needs rate sources and date rules that are not defined.
- **Next action:** Owner and accounting reviewer select (a) or (b) before accounting implementation. **Initial safe boundary:** only functional-currency (`IRR`) postings are accepted; `currency_code` is copied to every entry/line from `LedgerConfig` and enforced by a BEFORE INSERT trigger; any non-functional currency is rejected until this decision is recorded.
- **Integration with ODD-17:** ODD-17 decides store display/storage confirmation; the canonical stored money is already integer Rial (IRR) with explicit currency code (SYSTEM_ARCHITECTURE section 8.1). ODD-26 decides whether foreign-currency ledger postings are ever needed.
- **Impacts / blocks:** **blocked implementation modules:** `accounting` multi-currency schema and posting rules, `reporting` multi-currency reports, payment/currency conversion boundaries; phase A7. Not blocked: single-`IRR` ledger boundary and Mission A1.

---

## B. Technical decisions

### ODD-08 — Final Django, Python, and dependency versions
- **Status:** Open (technical recommendation exists)
- **Known:** Verified 2026-12-15: Django 6.1 is current stable (security to Dec 2027); Django 6.2 LTS is planned for April 2027 (extended support to April 2030); Django 5.2 LTS is supported to April 2028. Python 3.14 is in **bugfix** status: regular bugfix releases run about 24 months, final regular bugfix 3.14.16 expected 2027-10-05, then source-only security releases to **October 2030** (PEP 745 and devguide). Python 3.15 was released 2026-10-09 (bugfix to 2028, end of life 2031-10). PostgreSQL 18 is supported to 2030-11-14; PostgreSQL 19.0 was released 2026-11-19 with no patch history.
- **Unknown:** Acceptance of the recommendation (Python 3.14.x + Django 6.1.x, upgrade to 6.2 LTS) and pinning of third-party packages at implementation time.
- **Options:** See revised ADR-000.
- **Risks:** Choosing a non-LTS release without a planned LTS upgrade path loses security support. Misreading the Python lifecycle table's end-of-life (2030) as the end of bugfix support would hide the October 2027 phase change.
- **Next action:** Approve revised ADR-000 in architecture review; pin exact patch versions in Mission A1.
- **Blocks:** Implementation start (Mission A1). Recommendation is usable now.

### ODD-15 — Payment integrations in demo mode: mocks or staging providers
- **Status:** Open
- **Known:** Zarinpal documents a sandbox host (`sandbox.zarinpal.com`). BalePay web wallet test tokens are mentioned by third-party packages, not confirmed by official docs.
- **Unknown:** Whether staging uses Zarinpal sandbox, a local mock gateway, or both.
- **Options:** (a) Deterministic local mock gateway for automated tests plus Zarinpal sandbox for manual staging; (b) sandbox only; (c) live credentials in staging.
- **Risks:** Live credentials in staging can move real money. Mocks do not prove provider protocol compatibility.
- **Next action:** Approve option (a): mock for automated tests, sandbox for staging verification where available.
- **Blocks:** Payment test strategy details; not blocking architecture.

### ODD-18 — BalePay official capabilities
- **Status:** Open
- **Known:** BalePay is a candidate gateway. Mission A0/A0.1 did not find official BalePay merchant API documentation. Third-party packages describe Bale wallet invoice and test-wallet flows.
- **Unknown:** Official API endpoints, signature/webhook verification, refund support, settlement reporting, sandbox availability, amount units.
- **Options:** (a) Integrate Zarinpal first; (b) confirm BalePay commercial terms and official docs, then add adapter.
- **Risks:** Building against reverse-engineered behavior is unsafe. No BalePay capability is assumed in this architecture.
- **Next action:** Owner obtains official documentation from BalePay before any adapter work.
- **Blocks:** BalePay adapter (not blocking Zarinpal). Payment abstraction is not blocked.

### ODD-21 — Search implementation
- **Status:** Open (temporary technical assumption A-06)
- **Known:** Catalog filtering, knowledge search, and AI retrieval need search.
- **Unknown:** Whether PostgreSQL full-text search is sufficient for Persian and English at launch, or an external search engine is needed later.
- **Options:** (a) PostgreSQL full-text search with language configuration and trigram support; (b) external search engine added later if volume requires.
- **Risks:** Persian full-text quality in PostgreSQL needs testing. Adding external search later increases operations.
- **Next action:** Technical lead runs a Persian search quality spike in Mission A1/A2 before committing.
- **Blocks:** Search quality acceptance (not blocking architecture).

### ODD-22 — Audit log retention and access policy
- **Status:** Open
- **Known:** Audit logging covers security and business-sensitive actions.
- **Unknown:** Retention period, whether audit logs are visible to administrators or only the owner, whether exports are allowed.
- **Options:** Owner-and-administrator read, owner-only read, retention from 1 year to indefinite.
- **Risks:** Audit logs contain personal data and security details. Over-broad access weakens the control.
- **Next action:** Owner decides in review.
- **Blocks:** Audit log export/UI policy (deferrable). Audit writing starts with implementation.

### ODD-27 — Owner private ledger isolation stage and residual risk acceptance
- **Status:** Open (technical design fixed in ADR-013; owner decision required on residual risk/stage)
- **Known:** Stage 1 uses a separate database `aip_private` and separate DB role. **Only the `web` process holds the private DB credential** (it serves `/owner/ledger/`); `worker` and `scheduler` have no private credential and no private connection alias; backup and migration steps use separate credentials/keys. That protects against business-role SQL, cross-module ORM queries, ordinary business-credential leaks, business-only dump restores, and direct private access from a compromised worker/scheduler. It does **not** protect against full `web`-process compromise/RCE or deployment shell/host compromise. Stage 2 is a separate owner-ledger process/service with independent credentials and a restrictive network boundary; it is not built now.
- **Unknown:** Whether the owner accepts the Stage 1 residual risk for launch, or requires Stage 2 before the private ledger goes live; who has host/deployment access and how secrets are held.
- **Options:** (a) Accept Stage 1 residual risk with documented mitigations (owner-only route, re-auth, MFA, least-privilege containers, restricted SSH, separate backup keys, monitoring) and keep Stage 2 as a planned upgrade; (b) build Stage 2 before private ledger production use; (c) do not launch the private ledger until Stage 2 exists.
- **Risks:** Treating Stage 1 as full isolation creates false confidence. Stage 2 adds deployment cost and operations for a single user.
- **Next action:** Owner reviews ADR-013 and THREAT_MODEL T-02/T-24/T-26/T-27/T-28 and records the chosen option and acceptance in the architecture review.
- **Impacts / blocks:** **blocked implementation modules:** `private_ledger` production implementation/release (Priority B) and production acceptance for that module. Not blocked: Stage 1 credential matrix, Mission A1. Stage 1 remains the documented current design; it is not presented as complete process isolation.

### ODD-29 — Outbox archive history-table retention
- **Status:** Open (existing ADR-004 approves 30-day archival of processed outbox rows into `jobs_outbox_archive`; deletion/retention of archive history rows is not decided)
- **Known:** Processed outbox rows older than the default 30-day window are copied to `jobs_outbox_archive` and deleted from the live outbox in one transaction. `ProcessedEvent` deduplication markers are never deleted. The live-row retention window is approved in ADR-004.
- **Unknown:** Retention duration and deletion/anonymization procedure for durable `jobs_outbox_archive` rows, and who may approve deletion. ODD-11 is accounting record retention (A7) and is not this decision.
- **Options:** (a) Keep archive rows indefinitely (current safe default); (b) define a longer fixed archival retention with a bounded, audited deletion job; (c) export to cold storage before bounded deletion.
- **Risks:** Silent deletion can destroy replay/audit evidence. Retaining indefinitely grows storage.
- **Next action:** Owner and technical lead decide archive-history duration and deletion authority, then implement a bounded audited task. Do not invent a duration.
- **Impacts / blocks:** Archive-history auto-deletion only. Archival of processed live rows and deduplication safety are not blocked.

### ODD-30 — Physical presence of `returned` StockUnit
- **Status:** Open (returned-unit physical presence semantics unresolved)
- **Known:** StockUnit states `quarantined`, `acclimating`, `unavailable`, `damaged`, `available`, `reserved`, `committed`, and `packed` are treated as physically present. States `dispatched`, `delivered`, `lost`, and `supplier_returned` are physically absent. A3 does not decide `returned`.
- **Unknown:** Whether a customer `returned` unit is physically present, who owns its custody, whether it may be sold again, and whether return transitions require intake/quarantine.
- **Options:** (a) `returned` is physically present and blocked from sale until explicit safe reclassification; (b) `returned` is physically absent pending inspection; (c) split into returned-in-custody/returned-absent states.
- **Risks:** Including or excluding `returned` from `on_hand` without a decision corrupts physical stock balance and saleability.
- **Next action:** Owner and operations record the physical-presence and custody semantics in an ADR amendment. A3 blocks customer-return transitions (`reclassify_unit` to `returned` raises a domain conflict) and reports `returned` units separately in queries/admin.
- **Impacts / blocks:** Customer-return workflow and final physical-balance inclusion of `returned` units. Other stock operations are not blocked.

### ODD-31 — Loss of reserved, committed, or packed livestock
- **Status:** Open (cross-domain orchestration not implemented in A3)
- **Known:** Mortality/loss of unreserved, uncommitted stock is recorded in inventory with audit and movement evidence. Loss or death of reserved, committed, or packed livestock requires coordinated inventory reservation/commitment handling, order-line shortfall, payment/refund resolution, and customer communication.
- **Unknown:** Priority and policy for releasing reservation vs holding payment, refund/DOA rules (ODD-03), customer notification, and which module orchestrates the resolution.
- **Options:** (a) future order/payment/livestock loss orchestrator calls inventory release/commitment-release/shortfall services after recording biological evidence; (b) a dedicated workflow with manual approval; (c) different refund policies per readiness state.
- **Risks:** Directly removing reserved or committed stock would silently break order/payment invariants and create unaccounted refunds.
- **Next action:** Specify the future orchestrator contract and policy before implementing loss resolution. A3 rejects loss for reserved/committed/packed/dispatched/delivered/returned units and for pool stock above unreserved/uncommitted free quantity, with a domain conflict; `InventoryShortfall` and `record_shortfall` preserve evidence for the future workflow.
- **Impacts / blocks:** Loss resolution for held stock only. Unreserved loss recording and all A3 core flows are not blocked.

### ODD-32 — Automatic StockUnit allocation selection policy
- **Status:** Open (ADR-010 §6 approves ascending pool ID for automatic pooled allocation; automatic individual-unit selection order is not approved)
- **Known:** For pool-tracked products, explicit `pool_id` is supported and automatic allocation uses ascending pool ID (ADR-010 §6). For unit-tracked products, a reservation request must select an explicit `unit_id`.
- **Unknown:** Whether a future cart/checkout should auto-select individual units (for example shortest time in stock or manual staff choice), and any preference rule beyond explicit selection.
- **Options:** (a) keep explicit unit selection at checkout (current safe boundary); (b) define an approved deterministic order (for example oldest intake first); (c) staff-assisted selection.
- **Risks:** Inventing a unit preference order could conflict with customer choice, biological constraints, or shipping rules.
- **Next action:** Owner/product and technical lead decide whether automatic unit selection is needed and its deterministic rule. A3 requires explicit `unit_id` and rejects automatic unit-only reservation without a selected unit.
- **Impacts / blocks:** Automatic unit selection only. Explicit unit reservations and pooled reservations are not blocked.

### ODD-28 — Zarinpal IRT verify amount unit and auto-verify confirmation
- **Status:** Open (technical/provider contract verification)
- **Known:** Official Zarinpal request docs accept optional `currency` IRR (default) or IRT; the SDK request page states amount is in Rial; the verify docs describe `amount` as **in Rial** and list no `currency` field. Official docs also state that if the wallet transaction is successful, verify returns code 100 once and code 101 on repeated verify, and that the merchant panel auto-verify setting (or request `metadata.auto_verify`) can change who performs bank validation. Official docs also document status inquiry (`VERIFIED`, `PAID`, `IN_BANK`, `FAILED`, `REVERSED`) and refund (`PAYA`/`CARD`, refund status inquiry `SUCCESS`/`PENDING`/`FAILED`). Sources and check date (2026-12-15) are in ADR-011.
- **Unknown:** Whether a request sent with `currency: "IRT"` and a Toman amount must be verified with the same Toman amount or with the 10× Rial amount; how the merchant's actual panel auto-verify setting behaves with the verify endpoint and 101; exact sandbox host current endpoints.
- **Options:** (a) Keep the safe initial boundary: send `currency: "IRR"` and amounts in Rial for both request and verify; (b) after sandbox proof, allow IRT requests with the verified verify rule. Either way, the adapter stores expected provider amount/currency on the attempt and correlates before accepting 100/101.
- **Risks:** Sending a Toman value to a Rial verify field can produce error -50 after the payer was charged and leave an uncaptured payment; assuming auto-verify behavior can mis-handle 101. Not inventing an answer avoids these errors.
- **Next action:** Run the sandbox contract scenarios listed in ADR-011 (with test credentials, not live payments), record observed request/verify amounts and 100/101 behavior for IRR and IRT and for auto-verify on/off, then close this decision. No live provider call was made in Mission A0.1.
- **Impacts / blocks:** **blocked implementation modules:** `payments` Zarinpal IRT configuration and auto-verify assumptions, and the live payment release gate for those features (Priority A release gate). Not blocked: `payments` adapter work under the Rial-only boundary, mock tests, Mission A1.

---

## Summary: blocking classification

| ID | Topic | Type | Blocking level |
| --- | --- | --- | --- |
| ODD-08 | Django/Python versions (recommendation exists) | Technical | Must be accepted to start Mission A1 |
| ODD-01 | Retail vs wholesale | Business | Blocks release of pricing slice |
| ODD-02 | Shipping methods and coverage | Business | Blocks release of checkout/shipping |
| ODD-03 | DOA policy | Business | Deferrable (Priority B) |
| ODD-04 | Tax and charges | Business | Blocks release of checkout/accounting |
| ODD-05 | Auth and SMS provider | Business | Blocks phone verification release |
| ODD-06 | Media storage and CDN | Business | Blocks release (media config) |
| ODD-07 | VPS budget and size | Business | Blocks production provisioning |
| ODD-09 | Scientific review process | Business | Blocks Priority B reviewed content |
| ODD-10 | AI retention and deletion | Business | Blocks AI release |
| ODD-11 | Accounting retention | Business | Deferrable (Priority B) |
| ODD-12 | Live-species legal rules | Business | Blocks live-animal release |
| ODD-13 | License and media rights | Business | Deferrable |
| ODD-14 | Private ledger reporting | Business | Deferrable (Priority B) |
| ODD-15 | Demo/staging payment mode | Technical | Not blocking |
| ODD-16 | Brand name and domain | Business | Blocks public launch |
| ODD-17 | Currency unit | Business | Blocks checkout release |
| ODD-18 | BalePay capabilities | Technical | Not blocking Zarinpal; blocks BalePay adapter |
| ODD-19 | Translation fallback | Business | Blocks English catalog release |
| ODD-20 | Email provider | Business | Blocks email go-live |
| ODD-21 | Search implementation | Technical | Not blocking architecture |
| ODD-22 | Audit retention and access | Technical | Deferrable |
| ODD-23 | Revenue recognition trigger | Business (owner + accounting reviewer) | Blocks Priority B accounting/profitability (A7); capture can proceed without recognition |
| ODD-24 | Inventory valuation/COGS method | Business (owner + accounting reviewer) | Blocks Priority B accounting/profitability (A7) |
| ODD-25 | Breeding cost and mortality allocation | Business (owner + accounting reviewer) | Blocks Priority B breeding profitability/costing (A7) |
| ODD-26 | Functional currency / multi-currency | Business (owner + accounting reviewer) | Blocks foreign-currency postings and A7 accounting design; single-currency boundary safe now |
| ODD-27 | Private ledger isolation stage / residual risk | Technical + owner acceptance | Blocks private ledger production use/release (Priority B) |
| ODD-28 | Zarinpal IRT verify unit and auto-verify | Technical / provider contract | Blocks IRT requests and any auto-verify assumption; Rial-only boundary safe now |
| ODD-29 | Outbox archive history-table retention | Technical + owner | Deferrable; archive rows kept indefinitely until decided |
| ODD-30 | `returned` StockUnit physical presence | Business + operations | Blocks customer-return transitions and returned-unit physical count |
| ODD-31 | Loss of reserved/committed/packed livestock resolution | Business + technical | Blocks held-stock loss workflow; unreserved loss recording safe now |
| ODD-32 | Automatic StockUnit allocation selection | Business + technical | Blocks automatic individual-unit selection; explicit unit selection safe now |
