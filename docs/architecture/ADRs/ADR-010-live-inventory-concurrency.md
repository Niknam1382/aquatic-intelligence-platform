# ADR-010 — Live inventory, stock states, and concurrency control

- **Status:** Proposed (revised in Mission A0.5: physical stock remains on hand through payment capture, order commitment, and packing; dispatch is the physical stock-exit event; three stored pool buckets `on_hand`, `reserved`, `committed`; unit states include committed, packed, dispatched, delivered, returned)
- **Date:** 2026-12-16
- **Verified on:** 2026-12-16 (design verification only; no database or application was run)

## Context

The store sells live animals. Some are batch stock (shrimp), some are unique individuals (betta fish). Stock must never oversell under concurrent checkout. Stock changes must be auditable. Reservations must expire and release. Paying for an animal does not remove it from the facility; it leaves at dispatch.

Mission A0.4 left these defects, which Mission A0.5 corrects:

1. The removed `sale` movement reduced `on_hand` when payment was committed, so a paid animal disappeared from physical inventory before packing and dispatch.
2. `ready_for_shipping` still used the old reserved-stock staging model and mixed physical presence with fulfilment readiness.
3. The movement table had no explicit packing, dispatch, delivery, damage, or damage-to-loss rows.
4. StockUnit had a single `sold` state instead of separate committed, packed, dispatched, delivered, and returned states.

## Decision

### 1. Inventory shape, tracking mode, and identity

Each `StockPool` is **homogeneous in one readiness class**. A physical batch with animals in different readiness classes is represented by several `StockPool` rows connected to the same product and the same opaque batch reference. Moving animals between readiness classes is a paired reclassification transfer.

- `InventoryItem` is the common parent carrying `product_id` (opaque catalog product UUID, no import of `catalog` models), immutable `tracking_mode` in `{pool, unit}`, and common attributes. `UNIQUE (product_id)` for one active item per product.
- **Tracking mode prevents double counting:** a pool-mode item has `StockPool` rows and never `StockUnit` rows; a unit-mode item has `StockUnit` rows and never `StockPool` rows. A database trigger (and application service) rejects a row that violates the mode. A unique product animal is never represented in both a pool and a unit.
- **`StockPool` (batch):** `id` bigint, `inventory_item_id`, `product_id` (UUID, opaque), `batch_ref` (opaque UUID of a breeding or livestock batch, nullable), `readiness_class` in `{in_quarantine, acclimating, temporarily_unavailable, damaged, ready_for_sale, ready_for_shipping}`, stored `on_hand`, stored `reserved`, stored `committed`, `unit_cost_rial` (nullable cost reference), `location`, `notes`.
- **`StockUnit` (individual):** `id` bigint, `inventory_item_id`, `product_id` (UUID, opaque), `animal_ref` (opaque UUID of `IndividualAnimal.public_id`, **UNIQUE** when not null; required for livestock unit-mode items), `serial_ref` (nullable, unique per item for non-animal unit items), `batch_ref` (opaque UUID, nullable), one exclusive `state` in `{quarantined, acclimating, unavailable, damaged, available, reserved, committed, packed, dispatched, delivered, lost, returned, supplier_returned}`, optional `pool_ref` for animals temporarily grouped with a batch, individual photo asset UUIDs, notes. There is no separate `public_code`: animal identity lives on `IndividualAnimal.public_id`.
- **One animal, one unit:** `livestock` owns biological identity, origin, individual photographs, health history, parentage, and passport. `inventory` owns current commercial stock state, reservations, availability, physical location, and stock movements. `livestock.services.register_animal` creates `IndividualAnimal` then calls `inventory.services.intake_unit(product_id, animal_ref, ...)` once with idempotency key on `animal_ref`. Retry returns the existing unit. `StockUnit` is the inventory representation of that animal, not a second biological identity. `livestock` reads current state through `inventory.queries.stock_unit_for_animal(animal_ref)`.
- **One breeding batch, several homogeneous pools:** `breeding.services.mark_sale_ready(batch_id, quantities_by_readiness_class)` calls `inventory.services.intake_pools(product_id, batch_ref, initial_pools, idempotency_key='breeding-intake:<batch_uuid>')`. Inventory creates one `StockPool` per readiness class with the same `batch_ref` and returns the pool ID set. Retry with the same key returns the existing pool set and never creates duplicates. Later changes use `inventory.services.reclassify`, never a second intake.
- **Identity types:** `IndividualAnimal.public_id` UUID; `StockUnit.animal_ref` UUID UNIQUE (opaque, no FK); `BreedingBatch.public_id` and `StockPool.batch_ref` UUID (opaque, no FK); `InventoryItem.id`, `StockPool.id`, and `StockUnit.id` bigint internal and never cross a module boundary; `order_ref` and `order_line_ref` UUID opaque; `StockReservationGroup.public_id` UUID; `submission_key` UUID UNIQUE.

### 2. Pool buckets, readiness classes, and database constraints

`StockPool` stores three buckets:

| Column | Meaning |
| --- | --- |
| `on_hand` | Physical animals present at the facility in this pool. It decreases only on physical exit: dispatch, mortality, loss, damage-to-loss, supplier return, reconciliation loss, or manual adjustment. |
| `reserved` | Present animals held by active reservations for checkout, not yet committed to an order. |
| `committed` | Present animals committed to a paid order, awaiting packing and dispatch. They remain physical stock and auditable. |
| `available` | Computed, never stored: `CASE WHEN readiness_class = 'ready_for_sale' THEN on_hand - reserved - committed ELSE 0 END`. |

**Physical stock does not decrease at payment capture or order commitment.** Reservation changes `reserved`; commitment moves `reserved` to `committed`; packing changes fulfilment state and unit state only; dispatch is the physical exit.

Constraints:

- `CHECK (on_hand >= 0)`, `CHECK (reserved >= 0)`, `CHECK (committed >= 0)`, `CHECK (reserved + committed <= on_hand)`.
- `CHECK (reserved = 0 OR readiness_class = 'ready_for_sale')` — only saleable pools hold active reservations.
- `CHECK (committed = 0 OR readiness_class IN ('ready_for_sale', 'ready_for_shipping'))` — only saleable or fulfilment-staging pools hold committed stock.
- `CHECK (readiness_class <> 'ready_for_shipping' OR (reserved = 0 AND committed = on_hand))` — a `ready_for_shipping` pool contains only committed stock being prepared for dispatch and is never cart-saleable.
- `CHECK (readiness_class IN ('ready_for_sale', 'ready_for_shipping') OR (reserved = 0 AND committed = 0))` — quarantined, acclimating, temporarily unavailable, and damaged pools hold no reservation or commitment.

| `readiness_class` | Saleable in cart? | May hold `reserved`? | May hold `committed`? | Counts as |
| --- | --- | --- | --- | --- |
| `ready_for_sale` | Yes (only class offered in cart) | Yes | Yes | Saleable if available > 0 |
| `ready_for_shipping` | **No** (fulfilment staging only; never adds saleable quantity) | No | Yes, and `committed = on_hand` | Present, committed, awaiting packing/dispatch |
| `in_quarantine` | No | No | No | Quarantined |
| `acclimating` | No | No | No | Temporarily unavailable |
| `temporarily_unavailable` | No | No | No | Temporarily unavailable |
| `damaged` | No | No | No | Damaged |

- **Mixed-batch example:** the 100-animal batch becomes four pools with the same `batch_ref`: pool A `ready_for_sale` on_hand 60, pool B `acclimating` on_hand 25, pool C `in_quarantine` on_hand 10, pool D `damaged` on_hand 5. No animal is in two classes. Quarantined, temporarily unavailable, and damaged quantities are derived sums over pools, never stored columns. An animal that becomes ready moves from pool B to pool A by a paired `reclassify` transfer (pool B −q, pool A +q; total `on_hand` for the item unchanged).

### 3. StockUnit exclusive states and transitions

| Current state | Trigger / service | New state | Quantity effect |
| --- | --- | --- | --- |
| (new) | `intake_unit` | `quarantined` (default), `acclimating`, `unavailable`, `damaged`, or `available` | Enter physical stock once |
| `quarantined` | `reclassify` after observation | `acclimating` or `damaged` | None |
| `acclimating` | `reclassify` when ready | `available`, `quarantined`, or `damaged` | None |
| `unavailable` | `reclassify` | `available` or `damaged` | None |
| `available` | `reserve` / `damage` | `reserved` / `damaged` | None / no quantity change |
| `reserved` | `commit_reservation` / `release_reservation` / `expire_due_reservations` | `committed` / `available` / `available` | None |
| `committed` | `pack_order_lines` / `release_commitment` | `packed` / `available` | None |
| `packed` | `dispatch_order_lines` | `dispatched` | Physical exit; `on_hand` and `committed` decrease |
| `dispatched` | `delivery_recorded` (shipping call) | `delivered` | None |
| `delivered` | `customer_return` | `returned` | Re-enters physical stock once |
| `returned` | `reclassify` after inspection | `quarantined`, `available`, or `damaged` | None |
| Any present unreserved, uncommitted state | `supplier_return` | `supplier_returned` | Physical exit, not lost |
| Any present unreserved, uncommitted state | `mortality` or `loss` | `lost` | Physical exit, `lost_total` +q |
| `damaged` | `damage_to_loss` | `lost` | Physical exit, `lost_total` +q |

- Present unit states = `{quarantined, acclimating, unavailable, damaged, available, reserved, committed, packed, returned}`. Non-present states = `{dispatched, delivered, lost, supplier_returned}`.
- A `committed`, `packed`, or `dispatched` unit cannot be damaged, lost, or supplier-returned directly. The operator must first resolve the order commitment through `inventory.services.release_commitment` (after the owning order/payment flow records a shortfall, cancellation, or refund decision). This prevents committed stock from disappearing without a customer outcome.
- `reserved` or `committed` units cannot be reclassified to a different readiness or damage class. Only `available` units and unreserved/uncommitted present units can be reclassified.
- Only `state = 'available'` units are cart-saleable. `committed`, `packed`, and `dispatched` units are never saleable.

### 4. Stock equations and historical counters

Per `StockPool`:

1. `on_hand(pool) = SUM(on_hand_delta)` over movements with `pool_id = pool.id`.
2. `reserved(pool) = SUM(reserved_delta)` over movements with `pool_id = pool.id`.
3. `committed(pool) = SUM(committed_delta)` over movements with `pool_id = pool.id`.
4. `available(pool) = CASE WHEN readiness_class = 'ready_for_sale' THEN on_hand(pool) - reserved(pool) - committed(pool) ELSE 0 END`.
5. `lost_total(item) = SUM(quantity)` over movements with `kind IN ('mortality', 'loss', 'damage_to_loss', 'reconciliation_loss')`. It is a **historical cumulative counter, not a stock bucket**, never part of `on_hand`.
6. `dispatched_total(item) = SUM(quantity)` over movements with `kind = 'dispatch'`. It is a historical counter, not a stock bucket.
7. `physical_stock(product) = SUM(on_hand over pool-mode pools) + COUNT(unit-mode units in a present state)`. Each animal or batch quantity is counted once.
8. `saleable_stock(product) = SUM(available over ready_for_sale pools) + COUNT(units with state = 'available')`. A product has one tracking mode, so it contributes through one shape only.
9. `committed_total(product) = SUM(committed over pools) + COUNT(units with state IN ('committed', 'packed'))`.
10. `reserved_total(product) = SUM(reserved over pools) + COUNT(units with state = 'reserved')`.

Database CHECKs remain the final guard on current values. Daily reconciliation recomputes equations 1–10 and opens an issue on mismatch. Loss never reduces `lost_total`; a returned animal is not counted as lost.

### 5. Movement table (exact bucket deltas)

`StockMovement` is append-only. Columns: `id`, `inventory_item_id`, `pool_id` (nullable FK `StockPool`), `unit_id` (nullable FK `StockUnit`), `kind`, `quantity` (> 0), `on_hand_delta`, `reserved_delta`, `committed_delta`, `from_pool_id`/`to_pool_id` (for paired transfers), `from_state`/`to_state` (for unit transitions), `reservation_id` (nullable FK), `order_ref` (opaque UUID), `shipment_ref` (opaque UUID), `reason`, `reference_type`, `reference_id`, `actor_id`, `idempotency_key` (UNIQUE), `unit_cost_rial`/`cost_total_rial` (nullable), `cost_source`/`supplier_ref`/`invoice_ref`, `created_at`.

Constraints: `CHECK (on_hand_delta IS NOT NULL)`, `CHECK (reserved_delta IS NOT NULL)`, `CHECK (committed_delta IS NOT NULL)`, `CHECK (quantity > 0)`, exactly one of `(pool_id, unit_id)` is not null. Every bucket or state change writes at least one movement in the same transaction; movements are never updated or deleted.

| Kind | `on_hand_delta` | `reserved_delta` | `committed_delta` | Pool / unit change | Historical effect | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `intake` | +q | 0 | 0 | Adds q to a target pool class (usually `in_quarantine`) or creates a unit in a chosen state | — | Idempotent by `idempotency_key`; records cost fields when known |
| `reservation` | 0 | +q | 0 | Pool stays; unit `available -> reserved` | — | Only `ready_for_sale`; q <= available under lock |
| `reservation_release` | 0 | −q | 0 | Unit `reserved -> available` | — | Explicit cancel/failure before payment; never on expired/committed row |
| `reservation_expire` | 0 | −q | 0 | Unit `reserved -> available` | — | Expiry job; skips while local payment hold is active |
| `commitment` | 0 | −q | +q | Pool buckets change; unit `reserved -> committed` | — | Order commitment after verified payment; q <= reserved |
| `commit_release` | 0 | 0 | −q | Unit `committed -> available` for a ready_for_sale pool; staging stock must first be reclassified to `ready_for_sale` while still committed | — | Only before packing/dispatch, after a recorded order cancellation/refund/shortfall decision; never after `dispatched` |
| `packing` | 0 | 0 | 0 | Pool: records `shipment_ref`, no bucket change; unit `committed -> packed` | — | Packing changes fulfilment state, not physical quantity |
| `dispatch` | −q | 0 | −q | Pool `on_hand -= q, committed -= q`; unit `packed -> dispatched` | `dispatched_total +q` | **Physical stock exit event**; handover to carrier; requires packed unit or packed pool movement |
| `delivery` | 0 | 0 | 0 | Pool: records delivery, no bucket change; unit `dispatched -> delivered` | — | Updates shipment/order fulfilment, not inventory quantity a second time |
| `reclassify` | −q source, +q destination (net 0) | 0 | 0 for available stock; −q source, +q destination for committed staging | Source pool → target pool; unit state change among allowed present states | — | Paired rows share one transfer UUID; available stock moves between readiness classes; committed stock moves only between `ready_for_sale` and `ready_for_shipping`; reserved stock is never reclassified |
| `damage` | −q source, +q damaged destination (net 0) | 0 | 0 | Source pool → `damaged` pool; unit present -> `damaged` | — | Only available or unreserved/uncommitted stock; paired rows share a transfer UUID; does not increment `lost_total` |
| `damage_to_loss` | −q | 0 | 0 | From a `damaged` pool or unit `damaged -> lost` | `lost_total +q` | Death, destruction, or confirmed loss of damaged stock |
| `mortality` | −q | 0 | 0 | Any present unreserved/uncommitted pool or unit -> `lost` | `lost_total +q` | Release reservation or resolve commitment first; reason and actor required |
| `loss` | −q | 0 | 0 | Any present unreserved/uncommitted pool or unit -> `lost` | `lost_total +q` | Disappearance or cull; reason and actor required |
| `customer_return` | +q | 0 | 0 | Adds q to a **new** `in_quarantine` pool (or `damaged` if dead) or unit `delivered/dispatched -> returned` | — | Original dispatch/sale movement is never edited or reversed; re-enters physical stock once; later inspection uses `reclassify` |
| `supplier_return` | −q | 0 | 0 | Present unreserved/uncommitted pool or unit -> `supplier_returned` | — | Not counted as loss; separate disposition report |
| `reconciliation_gain` | +q | 0 | 0 | Into counted present pool/class or unit state | — | Physical count found more than recorded |
| `reconciliation_loss` | −q | 0 | 0 | From counted present pool/class; unit -> `lost` | `lost_total +q` | Physical count found fewer; treated as lost, not as an edit |
| `manual_adjustment` | +q or −q | 0 | 0 | Targeted present, unreserved, uncommitted pool/class or unit | — | Requires `inventory.adjust` capability, reason, actor; corrections are new movements, never edits |

Rules:

- A `reclassify` or `damage` transfer writes two rows sharing one `transfer_uuid` and a paired idempotency key; the pair sums to zero for the item, and each pool equation stays exact. No transfer creates or destroys physical stock accidentally.
- **Reserved stock is never reclassified.** Committed stock may be reclassified only between `ready_for_sale` and `ready_for_shipping` while preserving the `committed` bucket. Available stock may be reclassified between readiness classes; movement to a damaged pool uses `damage`. Dispatched, delivered, lost, and supplier-returned stock cannot be reclassified.
- Packing never changes physical quantity. Dispatch reduces `on_hand` and `committed` by q exactly once. Delivery never changes quantity. Customer return adds a new movement and never rewrites the original dispatch.
- Historical cumulative loss is never treated as a current physical stock bucket. `lost_total` and `dispatched_total` are derived counters only.

### 6. Reservations, groups, and idempotency

- **`StockReservationGroup`**: `id` bigint internal, `public_id` UUID unique, `submission_key` UUID **UNIQUE**, `order_ref` opaque order UUID (nullable until order creation in the same transaction), `status` in `{active, committed, partially_dispatched, dispatched, released, expired}`, `expires_at`, `expiry_deferred_until` nullable, `payment_hold_until` nullable, `payment_hold_reason` in `{NULL, unresolved_attempt, captured_awaiting_commit}`, `created_at`, `updated_at`. One group covers **the whole cart submission**.
- **`StockReservation`**: `id` bigint, `group_id` FK, `inventory_item_id`, `pool_id` or `unit_id` (exactly one; CHECK), `order_line_ref` opaque UUID, `quantity` (> 0 for pools; 1 for units), `committed_quantity` (0..quantity), `dispatched_quantity` (0..committed_quantity), `status` in `{active, committed, partially_dispatched, dispatched, released, expired}`, `expires_at`, `created_at`, `updated_at`.
  - `CHECK (quantity > 0)`; for a unit reservation, `quantity = 1`.
  - `CHECK (0 <= dispatched_quantity AND dispatched_quantity <= committed_quantity AND committed_quantity <= quantity)`.
  - `UNIQUE (group_id, order_line_ref, pool_id)` and `UNIQUE (group_id, order_line_ref, unit_id)` — one allocation row per line per pool/unit within a group.
  - Partial unique index: at most one active reservation row for a given `(order_line_ref, pool_id)`/`(order_line_ref, unit_id)`.
- **Relationship:** one `OrderLine` (opaque UUID) ↔ zero or more `StockReservation` rows across one group; one `StockReservation` ↔ exactly one pool or unit. A single order line can consume more than one pool: checkout splits the quantity across `ready_for_sale` pools in ascending pool ID order and creates one reservation row per slice. Multiple lines for the same product each have their own `order_line_ref`; allocation is computed for the whole cart under the same locks.
- **Full-cart atomicity:** the whole group, all reservation rows, all reservation movements, the order, the payment intent (`created`, no attempt), and the checkout session state commit in one `transaction.atomic()` block. If any line cannot be fully allocated, the transaction rolls back and no reservation survives. A pool allocation is always for the full quantity of its slice; no partial slice survives.
- **Idempotency:** the **submission key** identifies the group, not the allocation plan. `StockReservationGroup.submission_key UNIQUE` makes a repeated checkout submission return the existing group and its committed allocations, not a new plan. A retry never re-plans. If the first attempt failed before commit, no group row exists and the retry plans fresh. If the first attempt committed, the retry returns the existing group and verifies that its order_ref and line set match the submission; a mismatched retry is rejected as a conflicting submission. `CheckoutSession.idempotency_key` is the same submission key.
- **Identity and reference types:** `order_ref` and `order_line_ref` are **UUID** values (Order and OrderLine public IDs), stored as UUIDField with no foreign key and no import of `orders`. `inventory_item_id`, `pool_id`, `unit_id` are internal big integers. `submission_key` is a UUID generated by the checkout service.
- **Cross-module ownership:** `inventory` never imports `orders`, `checkout`, or `payments` and stores no foreign key to them. `orders` and `checkout` call `inventory.services` and `inventory.queries`; `shipping` calls inventory packing/dispatch/delivery services. `StockMovement.reservation_id` is a nullable FK to `StockReservation`.

### 7. Payment-hold coordination and expiry (no payments dependency)

An unknown payment may have succeeded at the provider. Release is never proof that the customer was not charged. Inventory owns the hold fields; `payments` sets and clears them through inventory services. **Inventory never imports, queries, or locks payment rows.**

- **Service contract:** `payments` calls `inventory.services.protect_reservation(order_ref)` when an attempt is initiated or becomes unresolved. Inventory sets `payment_hold_reason = 'unresolved_attempt'` and `payment_hold_until = min(expires_at + grace_window, created_at + max_hold)` (monotonic; never shortens a later hold). On provider-confirmed capture, step 3a calls `inventory.services.mark_captured(order_ref)`, which sets `payment_hold_reason = 'captured_awaiting_commit'` and clears the time limit; if no active group exists, it returns `missing` without error. On terminal failure/cancel before payment, `payments` or `checkout` calls `release_reservation(order_ref, reason)`.
- **Expiry rule (local only):** a group expires only when `status = active AND expires_at <= now() AND (payment_hold_reason IS NULL OR payment_hold_reason = 'unresolved_attempt') AND (payment_hold_until IS NULL OR payment_hold_until <= now())`. A group with `payment_hold_reason = 'captured_awaiting_commit'` is never expired by the job; if it stays uncommitted, reconciliation alerts and an operator resolves it.
- **Defaults:** `expires_at = created_at + TTL` (default 20 minutes), grace window 30 minutes, max hold 60 minutes from group creation, all configurable. The reservation stays `active` and stock stays blocked during the bounded grace window.
- **Expiry atomicity:** one transaction locks the group and all its active reservation rows in ID order, checks all are still `active` and due, marks all rows and group `expired`, decreases `reserved` per row, and writes one `reservation_expire` movement per row. Either the whole group expires or none does. Expiry uses `FOR UPDATE SKIP LOCKED` for due groups and never reads or locks payment rows.
- **Cases:** (1) unknown outcome within hold: reservation stays active, retry blocked, reconciliation runs; (2) callback verification pending within hold: same hold; (3) expiry passes while verification active: hold applies; (4) provider unavailable beyond hold: group expires, attempt stays `unknown`, high-priority reconciliation issue opens, customer is not told payment failed; (5) capture recorded in step 3a: no-expiry hold; step 3b commits order allocation; (6) capture confirmed after release/expiry: capture remains recorded, order financial status becomes `paid`, `stock_status = needs_stock_resolution`, alert owner; resolution is refund or reallocation after fresh availability check; (7) reallocation: `inventory.services.reserve_existing_order(order_ref)` creates a new group for the same order; (8) no indefinite blocking: hard `max_hold`, except the explicit captured hold; daily reconciliation lists overdue groups.

### 8. Commitment, fulfilment, dispatch, and shortfall

- **Order commitment (step 3b, after capture):** a short transaction locks `Order` then `StockReservationGroup` → `StockReservation` rows → `StockPool`/`StockUnit` in item order. If the group is `active` or captured-held and stock is still present, `inventory.commit_reservation(order_ref)` converts reserved q into committed q (`reserved_delta -q`, `committed_delta +q`, `on_hand` unchanged), sets reservation `committed_quantity = quantity` and status `committed`, group status `committed`, and emits `inventory.stock_committed`. If the group is expired/released or stock is unavailable, no stock goes negative: record `InventoryShortfall`, keep group state, record a reconciliation issue, and let `orders.mark_stock_outcome(order_ref, 'shortfall')` set `stock_status = needs_stock_resolution` and emit `order.needs_stock_resolution`. Payment capture is never negated.
- **Packing/staging:** committed pool stock may be moved from `ready_for_sale` to `ready_for_shipping` by a paired `reclassify` that moves `on_hand` and `committed` by q and leaves `reserved` unchanged (only committed stock may be staged). `ready_for_shipping` pools are never saleable. Packing records a `packing` movement (unit `committed -> packed`; pool records the shipment reference with zero bucket deltas) and updates shipment/order fulfilment state. Packing does not reduce `on_hand`.
- **Dispatch:** `shipping.services.dispatch_shipment(shipment_id)` calls `inventory.services.dispatch_order_lines(order_ref, lines, shipment_ref)` in the same short transaction as the shipment status change after locking in global order. Inventory requires packed units or packed pool movements, then writes a `dispatch` movement for each line: `on_hand_delta = -q`, `committed_delta = -q`, unit `packed -> dispatched`, updates reservation `dispatched_quantity` and group status, and emits `inventory.dispatched`. Dispatch is the only customer-shipment event that removes physical stock.
- **Delivery:** `shipping.services.mark_delivered(shipment_id)` updates shipment/order fulfilment and calls `inventory.services.record_delivery(order_ref, lines, shipment_ref)`, which changes unit state `dispatched -> delivered` and writes a zero-delta `delivery` movement for audit. Delivery does not change `on_hand` or `committed` again.
- **Cancellation/refund before dispatch:** record the order/payment decision, then `inventory.services.release_commitment(order_ref, reason)` writes `commit_release` (`committed -= q`, `on_hand` unchanged) and returns stock to available (first reclassify staged committed stock to `ready_for_sale`). After dispatch, stock is never returned by cancellation; a customer return is a new `customer_return` movement into a new quarantine pool / returned unit.
- **Shortfall recovery:** if payment arrives after the group expired/released and stock is unavailable, payment remains recorded, order becomes `financial_status = paid` and `stock_status = needs_stock_resolution`, owner is alerted, and resolution is refund through payments or reallocation after a fresh availability check.
- **Re-arming:** a released or expired reservation is never changed back to `active`. A retry creates a new group with a new submission key after re-checking availability. An active unexpired group for the same order (payment retry) is reused, not duplicated.

### 9. Lock order and concurrency

- Reservation runs inside `transaction.atomic()` in `inventory`. Lock involved `StockPool`/`StockUnit` rows with `SELECT ... FOR UPDATE` in ascending `inventory_item_id`, then pool/unit id order. Recompute available under lock; if the total across `ready_for_sale` pools is less than the line quantity, raise a domain error and roll back the whole cart transaction.
- Insert the `StockReservationGroup`, all `StockReservation` rows, and their `reservation` movements (increase `reserved`; `on_hand` unchanged). Commit. CHECK constraints are the final safety net.
- Global lock order across modules is defined in SYSTEM_ARCHITECTURE section 7.5 and ADR-011: `PaymentIntent` → `PaymentAttempt` → `Order` → `OrderLine` → `Coupon` → `StockReservationGroup` → `StockReservation` (by id) → `StockPool`/`StockUnit` (by `inventory_item_id`, then pool/unit id) → `Shipment` → `ShipmentItem`. Packing and dispatch acquire `Order` first, then stock locks, then shipment locks in that order. No external provider call runs under any lock.

### 10. Ledger operations, reconciliation, and diagram correction

- Kinds: `intake`, `reservation`, `reservation_release`, `reservation_expire`, `commitment`, `commit_release`, `packing`, `dispatch`, `delivery`, `reclassify`, `damage`, `damage_to_loss`, `mortality`, `loss`, `customer_return`, `supplier_return`, `reconciliation_gain`, `reconciliation_loss`, `manual_adjustment`. Every change to a bucket or unit state writes a movement in the same transaction. Corrections are new movements, never edits.
- **Reconciliation:** a physical count creates a `StockReconciliation` record; differences become `reconciliation_gain` or `reconciliation_loss` movements with reason and actor. A daily job checks the equations in section 4 and opens an issue on mismatch. It also checks that no group is held at `captured_awaiting_commit` past the fulfilment target, no committed quantity remains without an order, and no `on_hand` differs from the sum of movements.
- **Diagram correction:** in the ER diagram (`04-data-relationships.mmd`), one `StockReservationGroup` belongs to one order submission and contains one or more `StockReservation` rows; one `StockReservation` allocates one `InventoryItem` (pool or unit) and produces zero or more `StockMovement` rows (reservation, release, expiry, commitment, packing, dispatch, delivery); one `InventoryItem` has zero or more `StockPool`/`StockUnit` children; `OrderLine` is referenced logically by zero or more reservations through an opaque UUID; `Order` has a logical reference to `Shipment`; `StockPool` stores on_hand, reserved, committed.

## Alternatives considered

1. **Keep reducing `on_hand` at order commitment (A0.4 model).** Rejected: a paid animal that is still at the facility disappears from physical inventory, packing cannot count it, and dispatch has no quantity to remove.
2. **Use a single `status` on StockPool instead of separate buckets.** Rejected: a pool can contain physical stock that is simultaneously partially reserved and partially committed; separate constrained buckets avoid overlap and allow exact deltas.
3. **Store `available` as a column.** Rejected: it can drift. It is computed from `on_hand - reserved - committed` only for `ready_for_sale`.
4. **Reclassify reserved or committed stock freely.** Rejected: it can bypass reservation or commitment constraints and make committed stock disappear or enter the cart. Reserved stock cannot be reclassified; committed stock moves only between `ready_for_sale` and `ready_for_shipping`.
5. **Count delivery as a second stock decrement.** Rejected: dispatch is the physical exit; delivery is a fulfilment fact only.
6. **Use Redis locks or reservation keys.** Rejected: PostgreSQL row locks and unique constraints are the safety mechanism; Redis is not a safety control.
7. **Idempotency key per allocation.** Rejected: a retry with a changed plan could create a second hold. The key identifies the whole submission.

## Advantages

- Database-enforced no-oversell invariant and no negative stock.
- Physical stock stays visible and auditable from intake through payment, commitment, packing, and dispatch.
- Dispatch is the single physical stock-exit event for customer shipments; delivery cannot double count.
- Mixed physical batches and individual animals are represented correctly; an animal cannot be both quarantined and available.
- `lost_total` and `dispatched_total` are historical counters, never buckets.
- Retries are safe even after partial process failure because the group key is the submission key.

## Disadvantages

- Hot products can cause lock contention. Acceptable at this scale; watch with load tests.
- More moving parts than a single `stock` column and more stages than the A0.4 model.
- Multi-pool allocation and partial dispatch need deterministic ordering and more movement rows.
- Reclassification and packing add operational steps.

## Consequences

- Frontend validation is user experience only and never trusted.
- `inventory` owns `InventoryItem`, `StockPool`, `StockUnit`, `StockMovement`, `StockReservationGroup`, `StockReservation`, `StockReconciliation`, `InventoryShortfall`. `catalog` reads availability via `inventory.queries.availability(product_ids)`; cart, checkout, shipping, and support use inventory queries/services only.
- `payments` calls inventory hold/commit/release services; `shipping` calls inventory packing/dispatch/delivery services. Inventory never imports payments, orders, shipping, livestock, or breeding.
- The late-payment-after-expiry, grace-window, mixed-batch reclassification, dispatch, delivery, and customer-return cases must be verified by automated tests during implementation; they have not been tested yet.

## Security implications

- Manual adjustments, damage, mortality, and loss require inventory permission and write an audit record with actor and reason.
- Mortality, damage, and loss are distinct from dispatch so accounting can separate COGS from wastage (ADR-012).
- Every reservation carries an opaque owner reference, so one customer's reservation cannot be committed by another order's flow.
- Committed or dispatched stock cannot be written off without an order/payment decision, preventing silent loss of paid inventory.

## Performance implications

- Deterministic lock order avoids deadlocks. Indexes on `(status, expires_at)` for expiry scans, `(order_ref)` for order queries, `(readiness_class)` for availability queries, and `(shipment_ref)` for dispatch/delivery.
- `SELECT ... FOR UPDATE SKIP LOCKED` makes expiry and reconciliation jobs parallel-safe without Redis locks.

## Operational implications

- Expired reservation job, commitment recovery sweep, and reconciliation checks run on schedule. Alerts on reservation/payment mismatch cases, groups past `expiry_deferred_until`, captured-held groups past fulfilment target, committed stock not dispatched, and `needs_stock_resolution` orders.
- Inventory never reads payment state. `payments` sets `payment_hold_reason`/`payment_hold_until` through `inventory.services.protect_reservation(order_ref)` while an attempt is unresolved and `inventory.services.mark_captured(order_ref)` when captured; the expiry job reads only these local group fields. A missing row is never treated as proof of non-payment.

## Migration implications

- Ledger, pools, units, constraints, reservation groups, and unique keys are created together in the first inventory migration; no retrofit allowed.
- Movement cost columns (`unit_cost_rial`, `cost_total_rial`, `cost_source`, `supplier_ref`, `invoice_ref`) are part of the initial schema so ODD-24 valuation never needs a destructive redesign (ADR-012).

## Conditions that justify revisiting

- Measured contention on very hot products requires batched or partitioned pools.
- Weighted-average or FIFO stock valuation (ODD-24) requires cost layers per pool; add them without changing bucket semantics.
- Marketplace multi-seller stock requires separate ownership scopes.
