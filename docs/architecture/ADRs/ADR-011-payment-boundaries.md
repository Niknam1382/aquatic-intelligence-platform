# ADR-011 — Payment integration boundaries, external calls, and idempotency

- **Status:** Proposed (revised in Mission A0.5: Checkout creates Order and PaymentIntent only; Payment Initiation owns PaymentAttempt creation; capture fact transaction marks order paid and emits `order.paid`; inventory commitment is separate and never changes financial status; settlement facts owned by `payments`)
- **Date:** 2026-12-16
- **Verified on:** 2026-12-16 (design verification only; official Zarinpal documentation checked in A0.2; no live provider call, database, or application was run)

## Context

Initial gateway candidates are Zarinpal and BalePay. Gateways must be enable/disable-able by configuration. Payment confirmation is a distinct financial event, not order creation. Duplicate callbacks must not duplicate effects. Provider capabilities must not be assumed.

Mission A0.4 left these defects, which Mission A0.5 corrects:

1. Checkout created the first `PaymentAttempt` and Payment Initiation created an attempt again. Creation now has one owner: Payment Initiation.
2. `order.paid` was written in step 3b after inventory commitment, leaving the order financially `unpaid` after a provider-confirmed capture. The capture fact transaction now updates order financial status and emits `order.paid`; inventory commitment is a separate fact and event.
3. The state tables did not separate financial, inventory, and customer-visible effects clearly. The tables below include all required columns.
4. Provider settlement facts were owned by `accounting`. `payments` now owns provider settlement records and emits `settlement.recorded`; `accounting` consumes the event and posts the ledger effect idempotently.

## Sources checked (2026-12-15)

Official Zarinpal documentation pages:

| Topic | Source URL |
| --- | --- |
| Connection guide: request fields (`merchant_id`, `amount`, optional `currency` IRR/IRT, `description`, `callback_url`, `metadata` with `mobile`, `email`, `order_id`), `authority`, redirect `StartPay`, callback `Authority`/`Status`, verify codes 100/101, note that verify returns 100 once and 101 on later calls | https://www.zarinpal.com/docs/paymentGateway/connectToGateway |
| Currency: `currency` parameter IRR (Rial) or IRT (Toman) | https://www.zarinpal.com/docs/paymentGateway/moreFeatures/currency |
| Session validation / auto-verify and `metadata.auto_verify`; bank validation timing | https://www.zarinpal.com/docs/paymentGateway/moreFeatures/session-validation |
| Error list (for example -50 amount mismatch, -51 not paid, -53 merchant mismatch, -54 invalid authority, 101 already verified) | https://www.zarinpal.com/docs/paymentGateway/errorList |
| Status inquiry (`authority` input; status `VERIFIED`, `PAID`, `IN_BANK`, `FAILED`, `REVERSED`) | https://www.zarinpal.com/docs/paymentGateway/otherMethods/Inquiry |
| Refund (`method` `PAYA` or `CARD`, refund inquiry with `refund_status` `SUCCESS`/`PENDING`/`FAILED`) | https://www.zarinpal.com/docs/apiDocs/query/refund |
| Python SDK verify page (code 100 vs 101 handling, amount from database) | https://www.zarinpal.com/docs/sdk/python/method/verify |
| Python SDK request page (amount documented in Rial, default currency IRR, minimum 10,000 Rial) | https://www.zarinpal.com/docs/sdk/python/method/request |
| Node SDK request page (currency default IRR, other IRT) | https://www.zarinpal.com/docs/sdk/nodejs/method/request |

BalePay: no official merchant API documentation was confirmed. Third-party packages describe Bale wallet invoices and test tokens. No capability is assumed (ODD-18).

Official sources leave one point ambiguous: the request API accepts an optional `currency` of `IRR` or `IRT`, while the request and verify pages document `amount` as an integer **in Rial** and the verify parameter table has no `currency` field. Therefore the adapter must not assume that a Toman request amount is passed unchanged to verify. This is recorded as ODD-28 and handled by the Rial-only initial boundary below.

## Decision

Define a provider-neutral **`payments`** module with an adapter interface:

```
PaymentGateway(Protocol):
  create_payment(intent, attempt) -> PaymentInitiation  # provider reference, redirect URL or handoff data
  verify_payment(intent, attempt, provider_ref, expected_amount, expected_currency, payload) -> VerificationResult
  query_payment(intent, attempt, provider_ref) -> VerificationResult  # status inquiry; only where documented
  refund(payment, amount, reason) -> RefundResult  # only if provider documents it
  capabilities() -> GatewayCapabilities  # feature flags per provider
```

Core entities (owned by `payments`):

- `PaymentProvider` (config row: code, display name, enabled flag, environment sandbox/live, encrypted credentials reference, priority, currency support, documented capabilities, `auto_verify_expected`). Disabling a provider only stops new initiations. Existing intents, attempts, and callbacks remain valid.
- `PaymentIntent` (UUID `public_id`, `order_ref` opaque UUID, `amount_rial` integer, `currency_code` `IRR`, status, unique `idempotency_key`, provider, expires_at, created_at, updated_at). A retry under the same intent creates a new attempt only when the retry rule below allows it; a retry never creates a new intent. Checkout creates the intent; checkout does not create an attempt.
- `PaymentAttempt` (canonical model and table name; one row per provider attempt): intent FK, `attempt_no`, provider, `idempotency_key` UNIQUE, `provider_reference` (for Zarinpal the `authority`), `provider_amount` and `provider_currency` (exact values sent), `provider_order_id` (our UUID sent in `metadata.order_id` for operator correlation), `amount_rial`, `currency_code`, `status`, `verification_claimed_at`, `verification_claim_token`, `resolved_at`, `resolution_reason`, minimal raw request/response metadata (JSON, non-commercial payload only), created_at. `UNIQUE (provider, provider_reference)` where not null; `UNIQUE (intent, attempt_no)`. **The single-owner rule is: only `payments.services.initiate` creates or claims an attempt.**
- `Refund` (attempt FK, amount_rial, reason, status, provider_reference, idempotency_key, created_by). Refunds are separate rows; the attempt's capture fact is not edited.
- `PaymentSettlement` (provider settlement fact: provider, settlement_reference UNIQUE per provider, settlement_date, gross_amount_rial, fee_amount_rial, net_amount_rial, currency_code `IRR`, status `{recorded, reconciled, disputed}`, imported_by, evidence_ref, created_at). Owned by `payments`; `payments` is the only producer of `settlement.recorded`. Provider settlement import and reconciliation belong to `payments`; the accounting posting is owned by `accounting`.
- `PaymentReconciliationIssue` (intent/attempt references, kind, priority, opened_at, resolved_at, resolution, operator).
- `ProviderCallbackLog` (minimal receipt record: provider, received_at, correlated attempt, outcome category; no card data).

### Amount and currency boundary

- All stored amounts are **integer Rial (IRR)** with explicit `currency_code = 'IRR'` (SYSTEM_ARCHITECTURE section 8.1). Toman (IRT) is a display/denomination view only: Toman = Rial / 10, displayed without silent rounding.
- The adapter converts to the provider's documented unit at the boundary only. Under the safe initial boundary the adapter sends `currency: "IRR"` and `amount` in Rial, and sends the same integer Rial amount to verify. It stores the exact sent values in `provider_amount`/`provider_currency` and the expected values on the attempt.
- Enabling `IRT` requests requires a passing sandbox test that proves the verify amount unit (ODD-28). Until then, the adapter rejects configuration that would send `IRT`.
- No silent multiplication or division exists anywhere in the payment path.

### Single creation point for PaymentAttempt

- **Checkout** creates the `Order` and `PaymentIntent` (`status = created`, order_ref, amount_rial, currency IRR) in its short reservation transaction. Checkout creates no `PaymentAttempt`.
- After the checkout transaction commits, checkout or the payment result flow calls `payments.services.initiate(intent_id, request_id)`. The single-owner rule is: only `payments.services.initiate` creates or claims an attempt.
- **Idempotent claim:** `initiate` locks the `PaymentIntent`; if `request_id` matches an existing attempt's `idempotency_key`, it returns that attempt. If the intent is `captured`, or any attempt of the intent is unresolved, it returns the existing state without a new attempt or provider call. Otherwise it inserts one attempt (`attempt_no = max + 1`, `idempotency_key`, `provider_order_id`, status `initiated`), sets intent `initiation_pending`, calls `inventory.services.protect_reservation(order_ref)`, emits `payment.initiated`, and commits. No duplicate attempt can be created by a retried request.
- **Provider call:** only after the initiation transaction commits, `payments` calls `create_payment(intent, attempt)` outside any database transaction or row lock. The result is stored in a second short transaction (provider accepted → `redirected` and intent `awaiting_payment`; explicit rejection → `failed`; timeout/ambiguous → `unknown`).

### Rule: external calls never run inside a lock-holding transaction

A provider HTTP call must not run inside `transaction.atomic()` and must not hold an order, inventory, intent, or attempt row lock. `payments` uses explicit connect and read timeouts per provider and no unbounded retry in the request path.

**Timeout and retry parameters (initial defaults, configurable per provider):**

| Parameter | Initial default | Rule |
| --- | --- | --- |
| Connect timeout | 3 s (range 3–5 s) | Set at implementation; bounded |
| Read timeout | 8 s (range 5–10 s) | Set at implementation; bounded |
| Total request deadline | 15 s | Hard bound for request-path provider calls |
| Request-path retry | 0 for `create_payment`; 0 for `verify_payment` | No automatic retry that could create a second session or hide an unknown outcome |
| Worker retry | Bounded | `query_payment`/`verify_payment` in reconciliation: at most 2 attempts per run with 2 s backoff; runs are scheduled, not tight loops |
| Reconciliation schedule | Every 1 minute | Picks up attempts needing inquiry/verification |
| Unknown attempt escalation | 10 minutes | Open an operator `PaymentReconciliationIssue` with high priority |
| Stuck verification claim | Claim TTL 2 minutes | Another worker may reclaim; original holder's late result becomes a no-op |
| Attempt inquiry backoff | 1 m, 5 m, 15 m, 1 h, 6 h, then every 12 h | Continues until resolved; operator involved at escalation |
| Circuit breaker | 5 consecutive provider transport failures per provider opens for 60 s, then half-open probe | While open, new initiations return a clear "payment temporarily unavailable" message and do not create sessions; existing callbacks and reconciliation continue |
| Reservation grace window | 30 minutes after reservation expiry; max hold 60 minutes from group creation | ADR-010 section 7; configurable |

### Rule: unresolved payment blocks a new attempt (safe retry)

**No new independent payment attempt is created for an intent while any earlier attempt of that intent is unresolved, unless the provider supplies a documented idempotency or authoritative inquiry mechanism that makes the retry safe.** For Zarinpal no create-payment idempotency key is documented, so the default is blocking.

- **Unresolved attempt statuses:** `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`. A `redirected` attempt may still be paid by the customer at the provider, so it also blocks. `initiated` is unresolved until the provider call result is recorded; an ambiguous initiation becomes authority-less `unknown`. `amount_mismatch` means the provider returned -50 after possibly capturing funds; it blocks retry and keeps reconciliation open until an operator resolves it with recorded provider evidence (`resolved_not_paid` → attempt `failed`, `resolved_captured` → attempt `captured` with actual captured amount recorded, or `resolved_refunded`).
- **Stored states:** attempt states are `initiated`, `redirected`, `verification_pending`, `unknown`, `captured`, `failed`, `expired`, `amount_mismatch`, `reversed`; intent states are `created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `unresolved`, `captured`, `failed`, `expired`, `cancelled`. `verified` is the verification result, not a stored state. `authorized` is not a stored state: Zarinpal verify captures funds, so a separate authorization hold does not exist.
- **New attempt allowed only when:** every earlier attempt of the intent is terminal (`failed`, `expired`, or `reversed`) with no unresolved attempt remaining AND the intent has no `captured` attempt. A `captured` attempt makes the intent `captured`; no second charge is allowed for a captured intent.
- **User-visible state:** when an attempt is unresolved, the order page shows "payment status is being confirmed", the order remains payment-pending, and the retry button is disabled. The customer may return to an existing `redirected` provider session through the stored redirect URL if the session is still valid. No new session is created.
- **Server-side restriction:** `payments.services.initiate` checks under a lock on the intent and its attempts that no unresolved attempt exists and the intent is not `captured`; otherwise it returns the existing attempt state and does not call the provider.
- **Reconciliation priority:** `unknown` attempts and attempts with a stuck `verification_pending` claim are processed by the reconciliation worker every minute; provider status inquiry (`query_payment`) is used where documented (Zarinpal `authority` inquiry returns `VERIFIED`, `PAID`, `IN_BANK`, `FAILED`, `REVERSED`).
- **Manual resolution:** an operator can resolve an attempt only with recorded evidence (provider panel transaction record or inquiry result) and a reason. The action is audited. Manual "mark failed" is allowed only when the provider evidence shows the authority is failed, invalid, or not present; it is never used to force a retry on an ambiguous attempt.
- **Maximum time before escalation:** 10 minutes for `unknown`/initiation-timeout attempts, 15 minutes for stuck `verification_pending`. The customer is never shown a false "failed" state; if the provider is unreachable beyond the reservation grace window, ADR-010 releases stock and the order awaits resolution.

### Uncertain payment initiation

The risky case is: the provider may have created a payment session, but the HTTP response timed out before the application received the authority.

1. The attempt row was committed in `initiated` state with our `provider_order_id` (UUID) before the call.
2. The call fails with timeout, connection reset, 5xx, or unreadable response: a short transaction sets status `unknown` with `provider_reference = NULL` and keeps `provider_order_id`. It is **not** `failed`.
3. Because no authority is stored, `verify` cannot be called. Reconciliation uses provider status inquiry only when an authority exists. For an authority-less `unknown`:
   - No new attempt is allowed for the intent.
   - The reconciliation worker records the attempt on the operator issue list (provider panel/merchant report check by `provider_order_id`/amount/time). If Zarinpal documents a merchant transaction list or report API usable for this correlation, the adapter may use it behind a capability flag; none is assumed now.
   - The operator checks the provider panel. If no session/charge exists, the operator resolves the attempt as `failed` with reason `provider confirmed no session` and a recorded operator identity; the intent then allows a new attempt. If a session exists and was paid, the operator can obtain the authority/ref and record it through the reconciliation path, which runs the normal verification rules before confirming.
4. The customer sees pending status; the reservation grace and max hold rules apply. The system never automatically creates a second session while the first is ambiguous.

### Callback handling, including `NOK`

Public endpoint `/payments/callback/<provider>/<intent_public_id>/`. It loads the intent by unguessable UUID; callback query parameters are untrusted input. `Status=OK` or `Status=NOK` is never treated as proof of payment success or failure.

**Callback step 1 — short claim transaction (no network):**

- Load the attempt by the stored `provider_reference` (authority) correlated with this intent. If the authority does not match any stored attempt for this intent, record a rejected `ProviderCallbackLog` and stop; do not create payment state from an unknown authority.
- Lock `PaymentIntent` then `PaymentAttempt` (global lock order).
- If the attempt is already `captured` and the intent is `captured`: return the stored result (no new effects).
- If another verification is in flight with a fresh claim (`verification_claimed_at` within 2 minutes): do not start a second verification; return "processing" and let the result page read state.
- Otherwise set status `verification_pending`, set a unique `verification_claim_token` and `verification_claimed_at`, and commit.
- A `NOK` callback uses the same correlation and claim path. It does **not** mark the attempt failed in step 1.

**Callback step 2 — server verification outside any transaction (no locks):**

- Call `verify_payment(intent, attempt, authority, expected_amount, expected_currency, payload)` with the provider's verify endpoint and explicit connect/read timeouts.
- A `NOK` callback is verified through the same verification/inquiry path: the callback is never accepted as standalone proof. For a `NOK` callback, the same verification/inquiry is used: if verify returns a documented not-paid/invalid-session result (for example -51 not paid or -54 invalid authority) or inquiry returns status `FAILED`, the attempt can become `failed` (terminal) through the normal result path. If verify/inquiry returns success (`100`/`101` or `VERIFIED`/`PAID`) despite `NOK`, the late contradictory result is treated as a verified capture **only** if authority, amount, and recorded state correlate (same rules as below); the contradiction is logged and a reconciliation issue is opened for review. If verification itself times out or is unreadable, the attempt returns to `unknown`, not `failed`.

**Callback step 3a — short transaction: record the provider-confirmed payment fact and order financial status:**

- Lock `PaymentIntent` then `PaymentAttempt`, then call `orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)` through the orders service (which locks `Order` after the attempt, matching the global order); confirm the claim token is still current.
- Physical `on_hand` stays unchanged through capture, commitment, and packing; this transaction changes no stock bucket. Apply only the mapped result for this attempt. On verified success: require authority matches the stored attempt and amount + currency match the expected values stored at initiation; store `provider_reference`, `ref_id`, fee if present; set attempt `captured` and intent `captured`; call `inventory.services.mark_captured(order_ref)` to set `payment_hold_reason = 'captured_awaiting_commit'` on the active reservation group (the call returns `missing` without error when no group exists and never touches stock quantities); write outbox `payment.captured`; call `orders.mark_paid_financial`, which sets `orders.financial_status = 'paid'` (or `partially_refunded` later) and writes outbox `order.paid` in the same transaction. **Commit.**
- This transaction records the payment fact even if inventory commitment later fails. Nothing in step 3b can roll it back. A provider capture is an external fact: if the local commit fails, reconciliation recovers it through provider inquiry/verify and the idempotent apply path; it is never erased by an inventory error.
- On explicit failure/not-paid: set attempt `failed` (terminal) with safe reason code; outbox `payment.failed`; intent becomes `failed` only when no unresolved attempt remains; release the reservation hold through inventory if no other attempt is active. Commit.
- On amount mismatch (`-50`): set attempt `amount_mismatch` (unresolved, **not terminal**), do not mark paid, keep the reservation hold, open a high-priority `PaymentReconciliationIssue` (`status = open`), outbox `payment.amount_mismatch`. Commit. Reconciliation stays open and retry remains blocked until an operator resolves it with recorded evidence: `resolved_not_paid` sets attempt `failed`; `resolved_captured` records the actual captured amount and sets attempt/intent `captured` (then step 3b fulfilment or refund decision); `resolved_refunded` records a refund and sets attempt `failed`.
- On timeout, 5xx, or unreadable: set attempt back to `unknown` (clear claim), keep the hold, queue reconciliation. Commit.
- On `101` (already verified): accept only when (a) the authority matches the stored attempt; (b) stored expected amount/currency matches the intent and the amount sent; and (c) local state is `verification_pending` for this attempt or already `captured`. If already `captured`, it is a duplicate no-op. If any correlation fails, do not mark paid; open a `PaymentReconciliationIssue`.

**Step 3b — separate short transaction: inventory commitment only (runs after 3a commit):**

- Lock `Order` then `StockReservationGroup` then `StockReservation*` (by id) then `StockPool`/`StockUnit` (by item/pool or unit id), per the global lock order.
- Call `inventory.commit_reservation(order_ref)` and `orders.mark_stock_outcome(order_ref, outcome)`; `mark_stock_outcome` changes only `stock_status` and never changes `financial_status`.
- If the reservation group is active or captured-held and stock available: `commit_reservation` converts reserved q into committed q (physical `on_hand` unchanged), emits `inventory.stock_committed`; `orders.mark_stock_outcome(order_ref, 'committed')` sets `stock_status = committed`. Commit. **No financial status change and no `order.paid` emission occurs in step 3b.**
- If the reservation is expired/released or stock is unavailable: `inventory.commit_reservation` records an `InventoryShortfall` and reconciliation issue without writing stock negative or releasing the capture; `orders.mark_stock_outcome(order_ref, 'shortfall')` sets `stock_status = needs_stock_resolution` and emits `order.needs_stock_resolution`. The order remains `financial_status = paid` because step 3a already recorded the verified payment; the payment attempt/intent remain `captured`. The owner is alerted. Refund or reallocation is an explicit operator action (ODD-03 policy for DOA/refund applies).
- If step 3b crashes or fails unexpectedly after 3a committed: the idempotent outbox handler for `payment.captured` and the every-minute `payments.fulfil_captured(order_ref)` sweep retry step 3b for any `captured` intent whose order has `stock_status` still `reserved` or in an intermediate state. The daily reconciliation reports any `captured` intent not linked to a committed/shortfall order state. Payment is never lost, stock is never double-decremented, and physical stock is not removed until dispatch; idempotency is guarded by the reservation state and unique movement key.
- Duplicate callbacks and concurrent callbacks cannot both pass the claim and row locks; unique constraints (`(provider, provider_reference)`, event idempotency keys, journal source keys) are the final guard.

**Customer-facing payment result page:** rendered by the `web` process from committed database state after the callback (or when the user returns later). A background worker never serves the page and never sends HTML. If verification timed out, the page states that the result is still being confirmed and shows the order status, not a false success or failure.

### Complete payment state machine

#### PaymentAttempt states

States: `initiated`, `redirected`, `verification_pending`, `unknown`, `captured`, `failed`, `expired`, `amount_mismatch`, `reversed`.
Terminal: `failed`, `expired`, `reversed`; `captured` may later become `reversed` by a full provider reversal (partial refunds live in `Refund` rows). **`amount_mismatch` is not terminal:** it is unresolved and stays in reconciliation until an operator resolves it with evidence.
Unresolved (block new attempts while present): `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`.

| # | Current state | Trigger | Preconditions | New state | Database effects | Outbox effects | Inventory effects | Financial effects | Customer-visible | Recovery path |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | (none) | `payments.services.initiate(intent_id, request_id)` after checkout commit | Intent `created` or retry allowed; no unresolved attempt; no captured attempt; provider enabled; order not paid; `request_id` not already claimed | `initiated` | Insert `PaymentAttempt` with `idempotency_key`, `provider_order_id`, `attempt_no`; intent `initiation_pending`; claim request_id | `payment.initiated` | `inventory.services.protect_reservation(order_ref)` sets bounded hold | None (order remains `financial_status = unpaid`) | Redirecting to payment | Provider call after commit; timeout → row 4 |
| 2 | `initiated` | Provider accepts in `create_payment` | Same call; result stored in short transaction | `redirected` | Store `provider_reference` (authority), redirect data; intent `awaiting_payment` | None (`payment.initiated` already emitted) | Bounded hold retained | None | Redirect to provider | Customer pays; callback, inquiry, or expiry |
| 3 | `initiated` | Provider explicitly rejects | Documented rejection | `failed` | Store safe error code, resolved_at; intent `failed` if no unresolved attempt | `payment.failed` | Hold cleared by release or normal expiry | None | Payment failed; retry available only after terminal | New attempt allowed |
| 4 | `initiated` | Timeout, connection loss, 5xx, unreadable, or crash before result persist | No usable provider result | `unknown` | Keep `provider_order_id`; `provider_reference` null; intent `unresolved`; reconciliation queue entry | `payment.unknown` | Bounded hold retained | None | "Payment status is being confirmed"; retry disabled | Inquiry (if authority) or operator evidence; escalation after 10 min |
| 5 | `redirected` | Callback `OK` with matching authority | Authority matches stored attempt; claim not fresh | `verification_pending` | Set claim token + timestamp; intent `verification_pending` | None | Held | None | "Confirming payment" | Verify call outside transaction |
| 6 | `redirected` | Callback `NOK` with matching authority | Authority matches | `verification_pending` | Same claim path (`NOK` is not terminal and not proof) | None | Held | None | "Confirming payment" | Verify/inquiry decides failure vs late success |
| 7 | `redirected` | Provider inquiry returns `FAILED`/not paid | Authority matches; inquiry authoritative | `failed` | resolved_at, reason code; intent `failed` if no unresolved attempt | `payment.failed` | Normal expiry/release; release is not proof of non-payment | None | Payment failed | New attempt allowed after terminal |
| 8 | `redirected` | Provider session expiry documented and inquiry confirms not paid | Authority matches | `expired` | resolved_at | `payment.expired` | Normal expiry/release | None | Payment session expired; retry available | New attempt allowed |
| 9 | `verification_pending` | Verify returns 100 (or correlated 101) | Authority, amount, currency, and local state match | `captured` (step 3a) | Store ref_id/fee; intent `captured`; call `inventory.mark_captured(order_ref)`; call `orders.mark_paid_financial(order_ref, payment_ref, captured_amount_rial)`; commit. Step 3b then commits stock or opens shortfall | `payment.captured`; `order.paid` (from orders) | Capture hold set (no stock quantity change); expiry blocked while captured-held; step 3b commits reserved→committed if stock present, else shortfall | Order `financial_status = paid`; no revenue recognition yet | Payment successful; order paid; stock commitment may still show resolution state briefly | Step 3b retry via outbox/`fulfil_captured`; no capture re-apply |
| 10 | `verification_pending` | Verify returns explicit not-paid/-51 or inquiry `FAILED` (including after NOK) | Authority/amount correlate or inquiry authoritative | `failed` | resolved_at, reason; clear claim; intent `failed` if no unresolved attempt | `payment.failed` | Normal release/expiry rules; no capture hold | None | Payment failed or cancelled | New attempt allowed if intent not `captured` and no unresolved attempt |
| 11 | `verification_pending` | Verify returns -50 amount mismatch | Authority matches | `amount_mismatch` (unresolved, not terminal) | Open `PaymentReconciliationIssue` (`open`); keep hold; clear claim; no paid state | `payment.amount_mismatch` | Hold kept; release only by operator resolution or expiry after hold | None; not marked paid | "Payment needs review" (support contact) | Operator resolves with evidence: `resolved_not_paid` → `failed`; `resolved_captured` → `captured` with actual amount (then 3a order/capture apply); `resolved_refunded` → `failed` + refund |
| 12 | `verification_pending` | Timeout/5xx/unreadable | No usable result | `unknown` | Clear claim; queue reconciliation; intent `unresolved` | `payment.unknown` | Held with grace/max hold | None | "Still confirming" | Inquiry/verify in reconciliation; escalation |
| 13 | `verification_pending` | Another callback while claim fresh | Claim not expired | stays `verification_pending` | No second claim; return processing | None | Held | None | "Confirming" | Existing verification completes |
| 14 | `verification_pending` | Claim stale (older than 2 min) and worker reclaims | Conditional update of claim token/timestamp | stays `verification_pending` | New token; old holder's late result fails token check and is discarded | None | Held | None | "Confirming" | New verify call |
| 15 | `unknown` | Recovery: inquiry returns `VERIFIED`/`PAID` or verify 100/101 | Authority exists; amount/currency correlate; intent not `captured` | `captured` (step 3a) | Same as row 9 (including `orders.mark_paid_financial` and `order.paid`) | `payment.captured`; `order.paid` | Capture hold set; step 3b commits or shortfall | Order `financial_status = paid` | Payment successful | Step 3b recovery path |
| 16 | `unknown` | Recovery: inquiry returns `FAILED` or verify -51 | Authority exists; authoritative not-paid | `failed` | resolved_at; intent `failed` if no unresolved attempt and not `captured` | `payment.failed` | Normal expiry/release | None | Payment failed | New attempt allowed |
| 17 | `unknown` (authority-less) | Operator resolves with provider evidence | Recorded evidence + actor + reason | `failed` or `captured` (if authority/ref found and verified) | Resolution fields, audit record; if captured, run step 3a effects including `orders.mark_paid_financial` | `payment.failed` or `payment.captured` + `order.paid` | Release only via operator/expiry rules, or capture hold if captured | Order paid only if captured | Resolved status | New attempt allowed only if failed and no unresolved attempt |
| 18 | `captured` | Duplicate verify returns 101 or duplicate callback | Already captured | `captured` (no-op) | Return stored result; no new effect | None | None | None | Payment successful | None |
| 19 | `captured` | Full provider reversal/refund confirmed | Refund row exists; provider confirms reversal | `reversed` | Record reversal ref/time; link Refund; audit; intent remains `captured` with refunded amount tracked on Refund | `payment.reversed`, `refund.completed` | Returned stock handled by customer-return rules, never by rewriting dispatch | Refund recorded; order refund status updated via orders service | Refund completed | None |
| 20 | `amount_mismatch` | Operator resolution with evidence | Issue status `resolved_not_paid` or `resolved_refunded` | `failed` | Resolution fields, audit record; issue closed | `payment.failed` (refund event if refunded) | Normal release/expiry | None | Resolved | New attempt allowed if no unresolved attempt |
| 21 | `amount_mismatch` | Operator resolution with provider proof of capture | Issue status `resolved_captured` | `captured` | Record actual captured amount, ref; run step 3a effects including `inventory.mark_captured` and `orders.mark_paid_financial`; outbox `payment.captured` and `order.paid`; step 3b/refund next | `payment.captured`; `order.paid` | Captured hold; fulfilment or refund | Order `financial_status = paid` | Resolved | Step 3b/refund |
| 22 | `failed`/`expired`/`reversed` | No further state change on this attempt | — | Terminal | Immutable resolution fields | — | — | — | — | A new attempt under the same intent follows row 1 when allowed |

#### PaymentIntent states

States: `created`, `initiation_pending`, `awaiting_payment`, `verification_pending`, `unresolved`, `captured`, `failed`, `expired`, `cancelled`.

| # | Current state | Trigger | Preconditions | New state | Database effects | Outbox effects | Inventory effects | Financial effects | Customer-visible | Recovery path |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | (none) | Checkout creates order and intent | Authenticated user; cart reserved; no payment attempt created | `created` | Insert `PaymentIntent` with order_ref, amount_rial, currency `IRR`, idempotency key; insert order `financial_status = unpaid`, `stock_status = reserved`; commit | `order.created` | Reservation group `active`; no capture hold | Order unpaid | Payment pending | `payments.services.initiate` creates the attempt |
| 2 | `created` | Payment initiation claims/creates attempt | No unresolved attempt; no captured attempt; provider enabled | `initiation_pending` | Insert attempt `initiated`; set hold via inventory service | `payment.initiated` | `protect_reservation(order_ref)` bounded hold | None | Redirecting | Provider result |
| 3 | `initiation_pending` | Provider accepted | Attempt stored authority | `awaiting_payment` | Attempt `redirected` | None | Held | None | Redirected to provider | Callback/inquiry/expiry |
| 4 | `initiation_pending` | Provider rejected | Attempt `failed` | `created` (retry allowed) or `failed` (no retry) | Attempt `failed` | `payment.failed` | Normal expiry/release | None | Payment failed; retry possible | New attempt via row 2 |
| 5 | `initiation_pending` | Timeout/unreadable | Attempt `unknown` | `unresolved` | Attempt `unknown`; reconciliation queue | `payment.unknown` | Held with grace/max hold | None | Confirming; retry disabled | Operator/reconciliation resolution |
| 6 | `awaiting_payment` | Callback/claim or reconciliation claim | Attempt authority valid | `verification_pending` | Attempt claim token/timestamp | None | Held | None | Confirming | Verify/apply |
| 7 | `verification_pending` | Provider-confirmed capture (100/correlated 101) | Step 3a correlation passes | `captured` | Attempt `captured`; capture hold marked; `orders.mark_paid_financial` sets order paid; outbox `payment.captured` + `order.paid` | `payment.captured`; `order.paid` | Capture hold set; step 3b commits or shortfall | Order financial_status `paid`; receipt/advance posting by accounting later | Payment successful | Step 3b fulfilment/shortfall; no second capture |
| 8 | `awaiting_payment`/`verification_pending`/`initiation_pending` | All attempts terminal `failed` | No unresolved attempts; no captured attempt | `failed` | Intent resolved_at | None (`payment.failed` already emitted) | Normal release/expiry | None | Payment failed; retry possible via new attempt | Retry creates attempt under the same intent |
| 9 | `awaiting_payment`/`initiation_pending` | All attempts terminal `expired` or TTL elapsed with no unresolved attempt | No unresolved attempts | `expired` | Intent resolved_at | `payment.expired` | Normal expiry/release | None | Session expired; retry possible while order not cancelled | New attempt under the same intent if allowed |
| 10 | Any state except `captured` | Customer/admin cancels order before payment | Order not paid | `cancelled` | Release active reservations, cancel active attempts (no provider money movement), resolved_at | None (audit record); `order.cancelled` from orders | `release_reservation(order_ref)`; no capture hold | None | Order cancelled | None |
| 11 | `captured` | Refund completes (full) | Refund row confirmed | `captured` (capture fact retained; refund state is on `Refund`) | Attempt may become `reversed`; order refunded via orders service | `refund.completed` | Returned stock only through customer-return rules | Refund posting; order financial status updated | Refund completed | None; capture fact is never deleted |
| 12 | Any unresolved attempt | Max hold/grace passes | Still unresolved | State unchanged (unresolved) | Reservation released per ADR-010; high-priority reconciliation issue opens | `inventory.reservation_expired` | `reservation_expire` whole group; captured_awaiting_commit never expires | None | Pending status; no false failure | Operator resolves; late capture leads to `financial_status = paid`, `stock_status = needs_stock_resolution` |

Notes:

- A `captured` intent is never returned to `failed` or retried. A second charge for the same order requires an explicit new payment intent created only after an operator/refund decision, and the orders module allows a new intent only when the order is not already paid for the same amount.
- `amount_mismatch` is never automatically resolved to `captured` or `failed`; an operator resolves it with recorded evidence through the reconciliation issue.
- `order.paid` has one meaning: successful financial payment receipt. It is emitted by `orders.mark_paid_financial` in step 3a, in the same transaction as the provider-confirmed capture fact. Inventory commitment has its own state (`orders.stock_status = committed`) and its own event (`inventory.stock_committed`). A shortfall emits `order.needs_stock_resolution` in step 3b without changing `financial_status = paid`.

### Lock ordering (authoritative)

All multi-row lock-acquiring operations acquire locks in this global order (ascending, skip locks not needed):

1. `PaymentIntent` (ordered by id)
2. `PaymentAttempt` (ordered by id)
3. `Order` (ordered by id)
4. `OrderLine` (ordered by id; normally immutable, locked only if needed)
5. `Coupon` (ordered by id; checkout redemption)
6. `StockReservationGroup` (ordered by id)
7. `StockReservation` (ordered by id)
8. `StockPool` / `StockUnit` (ordered by `inventory_item_id`, then pool/unit id)
9. `Shipment` (ordered by id)
10. `ShipmentItem` (ordered by id)

Accounting posting acquires no row locks on existing rows: journal tables are INSERT/SELECT only, and the unique source-key index is the concurrency guard (a conflict rolls back the duplicate posting, which is a no-op for the idempotent handler).

Operation compliance:

| Operation | Locks acquired (in order) | External call inside locks? |
| --- | --- | --- |
| Checkout submit | Coupon, StockReservationGroup (insert), StockReservation, StockPool/StockUnit; Order and PaymentIntent inserted in the same transaction (inserts acquire no conflicting locks on existing rows); no PaymentAttempt | No |
| Payment initiation step 1 | PaymentIntent, PaymentAttempt (insert or lock), StockReservationGroup (via inventory `protect_reservation` hold update); reads Order for validation | No; provider call after commit |
| Callback claim | PaymentIntent, PaymentAttempt | No |
| Callback apply (step 3a) | PaymentIntent, PaymentAttempt, Order (via `orders.mark_paid_financial`), StockReservationGroup (via `inventory.mark_captured` hold update) | No |
| Fulfilment/inventory commitment (step 3b) | Order, StockReservationGroup, StockReservation, StockPool/StockUnit | No |
| Packing | Order, StockReservationGroup, StockReservation, StockPool/StockUnit, Shipment, ShipmentItem | No |
| Dispatch | Order, StockReservationGroup, StockReservation, StockPool/StockUnit, Shipment, ShipmentItem | No |
| Delivery | Order, StockPool/StockUnit (unit state update), Shipment, ShipmentItem | No |
| Reservation expiry | StockReservationGroup, StockReservation, StockPool/StockUnit only (never payment rows; reads local hold fields only) | No |
| Cancellation/release | PaymentIntent, PaymentAttempt, Order, StockReservationGroup, StockReservation, StockPool/StockUnit | No |
| Reconciliation apply | PaymentIntent, PaymentAttempt, Order (if capture confirms), StockReservationGroup (capture hold); if capture confirms, step 3b order/stock locks in a separate transaction | No |
| Operator replay/adjustment | Single aggregate row lock | No |

External HTTP requests are always outside every lock-holding transaction: the provider call in initiation runs after step 1 commits; the verify call in callback runs between claim and apply; reconciliation calls run between its claim and apply transactions.

### Zarinpal provider contract (documented behavior, checked 2026-12-15)

| Feature | Documented behavior | Source | Verified | Implementation implication | Remaining uncertainty |
| --- | --- | --- | --- | --- | --- |
| Request endpoint and fields | `POST https://payment.zarinpal.com/pg/v4/payment/request.json`; `merchant_id`, `amount` (integer), optional `currency` (`IRR` default or `IRT`), `description`, `callback_url`, optional metadata (`mobile`, `email`, `order_id`); success returns `code: 100` and `authority`; redirect to `https://payment.zarinpal.com/pg/StartPay/{authority}` | connectToGateway; currency page; SDK request page | 2026-12-15 | Store `authority` as `provider_reference`; send our UUID in `metadata.order_id`; send `currency: "IRR"` and integer Rial | Sandbox host current endpoints (ODD-28) |
| Minimum amount | Minimum payment 10,000 Rial | SDK request page | 2026-12-15 | Validate order/payment amount against provider minimum before initiation; error shown to customer | None for IRR |
| Currency / denomination | Request accepts `currency` IRR (Rial) or IRT (Toman); SDK request page states amount is in Rial with default IRR; verify page documents `amount` required and "must match the original transaction amount", obtained from the database, with no `currency` field | currency page; SDK request/verify pages | 2026-12-15 | Rial-only initial boundary: `currency: "IRR"`, amount in Rial for request and verify; store exact `provider_amount`/`provider_currency`; enabling IRT requires sandbox proof (ODD-28) | Whether an IRT request amount is verified in Toman or in Rial (ODD-28) |
| Verify endpoint | `POST https://payment.zarinpal.com/pg/v4/payment/verify.json` with `merchant_id`, `amount`, `authority`; response includes `code`, `ref_id`, `card_pan`, `card_hash`, `fee`, `fee_type` | connectToGateway; SDK verify page | 2026-12-15 | Server-side verify with stored expected amount; correlate `ref_id`; store fee if present | Card fields are masked; store only minimal fields |
| Code 100 | Successful verification; returned once for a successful transaction | connectToGateway; SDK verify page | 2026-12-15 | Accept only with authority + amount/currency + state correlation | None |
| Code 101 | Transaction successful and already verified previously; repeated verify returns 101 | connectToGateway; SDK verify page | 2026-12-15 | Accept only when authority matches stored attempt, expected amount/currency match, and local state is `verification_pending` or already `captured`; otherwise reconciliation issue, never mark paid | None documented |
| Negative errors | -50 amount mismatch; -51 not paid/inactive session; -53 merchant mismatch; -54 invalid authority; full list in error list | errorList; connectToGateway | 2026-12-15 | Map -50 to `amount_mismatch`; -51/-54 with authoritative context to `failed`; -53 and unknown negatives to reconciliation/operator (never paid); store safe code only | Max length and safe subset of message text |
| Callback parameters | Redirect to `callback_url` with `Authority` and `Status` (`OK` or `NOK`) | connectToGateway | 2026-12-15 | Callback is a trigger only; correlate authority; `NOK` leads to verify/inquiry, never direct paid or failed state from query alone | Exact guarantees of callback authenticity (assume untrusted) |
| Auto-verify / `metadata.auto_verify` | Merchant panel can enable automatic bank validation, or require merchant verify; `metadata.auto_verify` can override per payment; without verification in time the amount may return to the payer | session-validation page | 2026-12-15 | Record panel expectation on `PaymentProvider.auto_verify_expected`; always verify (unless no authority) including after NOK; treat 101 by correlation rule; reconciliation flags mismatch with expectation | Actual panel state confirmation in sandbox (ODD-28); exact timeout before auto-reversal |
| Inquiry | `POST` with `merchant_id`, `authority`; returns status `VERIFIED`, `PAID` (paid not yet verified), `IN_BANK`, `FAILED`, `REVERSED` and code | Inquiry page | 2026-12-15 | Use in reconciliation for `unknown`/stale attempts; map `PAID` to "needs verify", `VERIFIED` to capture confirmation via correlated verify, `FAILED` to terminal failed; never assume `IN_BANK` as success | Exact endpoint URL and code meanings beyond status values |
| Refund | Refund service with method `PAYA` (normal cycle) or `CARD` (instant); refund inquiry by transaction/session id and terminal id returns `refund_status` `SUCCESS`/`PENDING`/`FAILED` | refund docs page | 2026-12-15 | Implement only behind `capabilities().supports_refund` after confirming merchant contract; refund request uses idempotency key; refund result recorded on `Refund`; no automatic refund policy invented (ODD-03/ODD-04) | Merchant account eligibility and exact API schema; settlement timing |
| Duplicate callbacks / verify | Not a documented special case; repeated verify returns 101 (docs) | connectToGateway | 2026-12-15 | Idempotent claim/apply and unique constraints; duplicate callback no-op | Provider retry timing |

**Sandbox contract scenarios (no real credentials, no real money; not executed in this mission):**

- Automated tests use a deterministic local mock adapter implementing the same interface; they never call Zarinpal.
- Sandbox/staging manual scenarios (ODD-15) where available: (1) successful payment, verify returns 100, ref_id stored; (2) repeat verify returns 101 and produces no new effects; (3) duplicate/concurrent callback on a verified attempt is a no-op; (4) cancelled/failed payment returns NOK and verify/inquiry confirms not paid; (5) amount mismatch returns -50 and opens a reconciliation issue, order not paid; (6) invalid authority is rejected; (7) auto-verify enabled and disabled, including `metadata.auto_verify`, with 100/101 observed and recorded; (8) simulated timeout in the mock adapter yields `unknown`, then inquiry/reconciliation recovers without duplicate effects; (9) 101 with mismatched amount/authority in mock tests is rejected and flagged; (10) uncertain initiation timeout leaves attempt `unknown` and blocks a new attempt until operator resolution; (11) capture confirmed in step 3a while reservation expired leads to `financial_status = paid`, `stock_status = needs_stock_resolution`, with payment preserved; (12) inquiry status mapping for all documented values. Refund is tested only if the provider documents refund capability (capabilities flag).

### Provider enable/disable

- Admin-only, requires payment permission, and is audited.
- Disabling only stops new initiations. Existing intents, attempts, callbacks, reconciliation, and historical records remain valid (INV-14).

## Alternatives considered

1. **Direct gateway code inside the order view, including the provider call inside the checkout transaction.** Rejected: a slow provider holds stock/order locks, causes checkout timeouts and lock queues, and makes a provider outage look like a payment failure.
2. **Checkout creates the first attempt.** Rejected in A0.5: two creators risk duplicate attempts. Checkout creates Order and PaymentIntent; `payments.services.initiate` is the only attempt creator.
3. **Allow a new attempt after any timeout.** Rejected: a timeout is not proof of failure and the provider may have created a payable session; a second session can be paid too (double charge). Unresolved attempts now block retries.
4. **Trust `Status=NOK` as failure without verification.** Rejected: query parameters are untrusted and a late contradictory success is possible; `NOK` now triggers verify/inquiry.
5. **One transaction for capture and inventory commitment.** Rejected: a stock problem would roll back the record of a real payment. Capture and order financial status are recorded in step 3a; inventory commitment is separate in step 3b and may end in `needs_stock_resolution`.
6. **Keep order `unpaid` until inventory is committed.** Rejected in A0.5: a verified provider capture is a financial fact. `order.paid` now means payment receipt and is emitted in step 3a; stock commitment has its own status/event.
7. **Accounting owns provider settlement records.** Rejected in A0.5: provider settlement facts belong to `payments`; `accounting` owns ledger postings. `payments` emits `settlement.recorded`; `accounting` consumes it idempotently.
8. **Accepting code 101 blindly as success.** Rejected: 101 must be correlated with the stored authority, expected amount/currency, and local state.
9. **Storing gateway credentials in `.env` only.** Rejected for owner-configurable providers; see ADR-014 for encrypted secret storage.

## Advantages

- Slow provider responses never hold database locks or block other checkouts.
- Duplicate callbacks and retries are harmless.
- A timeout cannot cause a second charge; the user is guided to resolution.
- A confirmed payment is never lost because stock expired or a transaction failed.
- Order financial status and payment capture agree after step 3a; inventory commitment is a separate auditable fact.
- Provider settlement facts and accounting postings have one owner each.
- Provider-specific quirks live in adapters with documented sources and contract tests.

## Disadvantages

- Three short transactions plus claim tokens and a fulfilment retry path add code.
- Blocking retries during resolution can slow a customer's recovery; this is the safe trade-off.
- Reconciliation depends on provider APIs; where absent, manual review is required.
- The `IRT` request/verify unit needs sandbox confirmation (ODD-28).

## Consequences

- `order.paid` is emitted in step 3a by `orders.mark_paid_financial` when the provider-confirmed capture fact commits. Step 3b commits order stock allocation or records `needs_stock_resolution`, and emits `inventory.stock_committed` or `order.needs_stock_resolution`; it never sets `financial_status`.
- Accounting and revenue recognition react to events after capture; revenue recognition itself is a separate policy decision (ADR-012, ODD-23). `payments` emits `settlement.recorded`; `accounting` consumes it and posts the financial effect.
- The customer result page is always served by the web process from committed state.
- Worker/scheduler do not need private ledger credentials (ADR-013); they do need business DB credentials and may call payment provider inquiry/verify endpoints.

## Security implications

- Callbacks are only triggers; verification is server-to-server.
- Callback endpoint is rate-limited and does not leak order details to unauthenticated callers.
- Never log full provider payloads containing card or personal data beyond required fields; store only necessary fields (masked PAN is already masked by the provider).
- Secrets and provider error bodies are redacted.
- Callback endpoint is CSRF-exempt but has no session authority and only writes payment state through services for the referenced intent.

## Performance implications

- Explicit connect/read timeouts and total deadline bound web request duration; provider calls do not hold database transactions or row locks. Next-page latency is independent of provider latency.
- Timeouts, retry limits, and circuit-breaker thresholds are configured per provider.

## Operational implications

- Pending/unknown payment reconciliation job every minute; alerts for mismatch, stuck verification claims, attempts unknown over 10 minutes, old unresolved intents, and provider circuit open.
- Provider disable is a one-minute admin action and a documented incident step.
- Worker tasks never serve HTML result pages; they send notifications, call inquiry/verify, reconcile, and retry captured-but-uncommitted inventory fulfilment through `fulfil_captured`.

## Migration implications

- Adding BalePay after ODD-18 confirmation is a new adapter plus capability config, no schema change.
- Storing `provider_amount`/`provider_currency`, `provider_order_id`, verification claim columns, `PaymentSettlement`, `PaymentReconciliationIssue`, and outbox idempotency keys is part of the initial payments migration.

## Conditions that justify revisiting

- A provider adds or removes documented capabilities.
- A provider offers a documented idempotent create-payment key; the retry-block rule may then allow safe automatic retry.
- Multiple currencies or installments become in scope (ODD-17, ODD-26, ODD-01).
- ODD-28 sandbox verification produces a documented IRT verify rule; the adapter may then allow IRT requests.
