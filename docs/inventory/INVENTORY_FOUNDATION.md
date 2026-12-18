# Inventory Foundation (Mission A3)

Status: implemented and locally verified; awaiting independent review. This document describes only the implemented A3 inventory domain. It does not claim Checkout, Payments, Shipping, Livestock, Breeding, Accounting, or A4 work.

## Ownership and boundaries

- `inventory` is an L2 module at `apps/l2/inventory`.
- `catalog` owns Product definitions, attributes, translations, media, and public catalog presentation. Inventory stores only the opaque catalog `Product.public_id` UUID.
- `livestock` will own biological identity (`IndividualAnimal`), health, origin, and photos. Inventory stores an opaque `StockUnit.animal_ref` UUID with a database unique constraint.
- `breeding` will own BreedingBatch. Inventory stores optional opaque `batch_ref` UUIDs only.
- `payments` will own payment capture facts; `shipping` will own shipments and delivery facts; future order/payment/livestock orchestration service calls inventory domain services and never edits counters directly.
- Allowed imports: `core`, `audit`, `jobs`, `catalog.queries` (UUID boundary only), and `identity`. `catalog` never imports `inventory`. Import-linter enforces these contracts.

## Data model

| Model | Purpose | Key database guards |
| --- | --- | --- |
| `InventoryItem` | One immutable tracking shape (`pool` or `unit`) per catalog product | Unique product UUID; tracking-mode check; trigger makes `product_id` and `tracking_mode` immutable |
| `StockPool` | Homogeneous grouped stock in one readiness class | Readiness check; non-negative buckets; `reserved + committed <= on_hand`; `reserved` only in `ready_for_sale`; `committed` only in `ready_for_sale`/`ready_for_shipping`; `ready_for_shipping` requires `committed = on_hand` and `reserved = 0`; trigger enforces pool item mode and product ownership |
| `StockUnit` | One individually tracked animal or serial item | Unique `animal_ref`; unique `(inventory_item, serial_ref)` when serial is present; 13 exclusive states; trigger enforces unit item mode and product ownership |
| `StockReservationGroup` | One reservation request per checkout submission | Unique `submission_key` UUID; request fingerprint; status and payment-hold checks; expiry index |
| `StockReservation` | One allocation row for a line and pool or unit | Exactly one of pool/unit; positive quantity; unit quantity must be 1; unique allocation and one-active-line guards |
| `StockMovement` | Append-only stock operation evidence | PostgreSQL trigger rejects UPDATE and DELETE; trigger checks movement shape matches item/pool/unit; unique idempotency key; movement kind and quantity checks |
| `StockReconciliation` | Physical count record and correction evidence | Exactly one of pool/unit; reason and idempotency non-empty |
| `InventoryShortfall` | Shortfall evidence for future order/payment orchestration | Positive requested quantity; required reason |

## Readiness, buckets, and physical stock

Pool availability is computed, never stored as an editable counter:

`available = on_hand - reserved - committed` for `ready_for_sale` pools only.

- `ready_for_sale` is the only state eligible for new reservations.
- `ready_for_shipping` is not saleable and always has `reserved = 0` and `committed = on_hand`.
- Receipt, reservation, commitment, packing, and delivery never reduce physical `on_hand` except dispatch.
- Dispatch decreases `on_hand` and `committed` once for the dispatched quantity.
- Delivery has zero additional physical stock delta.
- A duplicate receipt, reservation submission, commit, release, pack, dispatch, or delivery is idempotent or safely rejected.
- `ready_for_shipping` staging transfers move only complete committed allocations and repoint those allocations to the staging pool. Reverse transfer is allowed only while stock is still committed.

### StockUnit states

Present definite: `quarantined`, `acclimating`, `unavailable`, `damaged`, `available`, `reserved`, `committed`, `packed`.
Absent definite: `dispatched`, `delivered`, `lost`, `supplier_returned`.
Ambiguous: `returned` — reported separately (`returned_units_pending_policy`); customer-return transition is blocked under ODD-30.

## Reservation, idempotency, and locking

`reserve_stock` uses `submission_key` as a UUID idempotency key. Identical retries return the original group. A different payload with the same key raises a conflict. A PostgreSQL transaction advisory lock serializes the same submission, and row locks use deterministic order: ascending inventory item ID, then pool/unit ID. Multi-line requests are atomic: any failed line rolls back the full group and all stock increments.

Automatic pooled allocation uses ascending pool ID (ADR-010 §6). Unit-tracked products require an explicit `unit_id`; automatic unit selection is not invented (ODD-32).

Automatic reservation expiry is explicitly approved by ADR-010 §7 and A0.5 assumption A-03, not an invented timeout. Reservation TTL/grace/maximum hold defaults are 1200 seconds TTL, 1800 seconds grace, and 3600 seconds maximum hold, configurable through environment settings. `protect_reservation` and `mark_captured` expose the payment integration contract; inventory never reads payment rows. Captured-awaiting-commit groups never expire. Celery Beat queues `inventory.tasks.expire_reservations` every `AIP_INVENTORY_EXPIRY_INTERVAL_SECONDS` (default 60 seconds); the task expires due active groups in bounded batches using skip-locked row locks, skips active local payment holds, and is atomic per group. Active reservations are not released prematurely.

## Commit, release, dispatch, delivery

- `commit_reservation`: active -> committed; `reserved` decreases and `committed` increases; `on_hand` is unchanged. Duplicate commit is safe. Released/expired groups cannot commit.
- `release_reservation`: only active -> released, decrements `reserved`, restores unit state to `available`.
- `release_commitment`: committed before packing -> released, decrements `committed`. Packed or dispatched stock cannot use this path.
- `pack_order_lines`: requires committed pool stock staged to `ready_for_shipping` or committed units; zero bucket deltas; units become `packed`.
- `dispatch_order_lines`: requires packed pool/unit allocation; decreases physical `on_hand` and `committed` exactly once; duplicates return the original result without a second decrement.
- `record_delivery`: requires prior dispatch; marks units `delivered` or writes delivery movement with zero stock delta; duplicates return the original result.

Loss of reserved, committed, or packed stock is rejected with a domain conflict. `record_loss` permits only unreserved/uncommitted free stock and records `mortality`, `loss`, or `damage_to_loss`; `record_shortfall` records evidence for future orchestration under ODD-31.

## Audit, Outbox, and events

Every material operation writes an audit event with actor, reason, metadata, and movement IDs inside the same transaction. Approved inventory event families are published to the existing transactional outbox inside the same transaction, including `inventory.movement_posted`, `inventory.reservation_group_created`, `inventory.reservation_expired`, `inventory.stock_committed`, `inventory.dispatched`, and `inventory.mortality_recorded`/loss events as implemented. No production consumer handlers are registered for inventory events because no downstream module exists yet.

## Staff permissions and admin

Capabilities: `inventory.view`, `inventory.receive`, `inventory.adjust`, `inventory.reserve`, `inventory.commit`, `inventory.dispatch`, and `inventory.policy.manage`.

| Role | Inventory permissions |
| --- | --- |
| Owner | All inventory capabilities including policy management |
| Administrator | All inventory capabilities including policy management |
| Inventory Manager | View, receive, adjust, reserve, commit, dispatch; no policy management |
| Content Editor | None |
| Customer / anonymous | None; admin requires staff session |

Django Admin tables are read-only. Mutations occur only through capability-checked custom admin POST views and domain services, including the staff "Record reservation" view (`/admin/inventory/stockreservationgroup/reserve/`) which calls `reserve_stock` with an explicit UUID submission key. Raw counter edits, bulk changes, dead buttons, public stock quantities, and fake cart/checkout/payment controls are not present. `LocaleMiddleware` enables the standard `django_language` cookie so the admin shell works in English LTR and Persian RTL. `static/admin_inventory.css` prevents wide inventory tables from causing horizontal page overflow on narrow viewports. Reservation action forms are rendered outside the read-only admin form to avoid nested-form submission, and the templates contain no inline styles (CSP-safe).

## Public catalog behavior

Catalog publication is independent of inventory. A published product can exist with no inventory item and no stock. Public catalog pages do not expose inventory quantities or availability. `queries.availability` is an internal cart/checkout contract, not a public storefront display.

## Open decisions affecting inventory

- ODD-24: inventory valuation/COGS method — not implemented; optional historical cost evidence fields are stored without valuation policy.
- ODD-25: breeding/mortality cost allocation — not implemented.
- ODD-12: live-species rules — no species-specific quarantine, health, or shipping rules invented.
- ODD-29: outbox archive history-table retention — resolved separately from ODD-11 (accounting retention). Archive rows stay durable until decided.
- ODD-30: `returned` unit physical presence — blocked; reported separately.
- ODD-31: loss of reserved/committed/packed livestock — blocked pending future orchestrator.
- ODD-32: automatic unit allocation strategy — explicit unit selection only.

## Tests and verification

- `tests/test_inventory_domain.py`: grouped and unit workflows, idempotency, conflicts, release/expiry/payment hold, loss boundaries, DB constraints/triggers, rollback/failure injection, reconciliation, shortfall.
- `tests/test_inventory_concurrency.py`: PostgreSQL independent-connection concurrency for oversell prevention, same-unit contention, duplicate submission, duplicate commit, duplicate dispatch.
- `tests/test_inventory_admin.py`: role matrix, forged POST denial, admin workflows, audit actor evidence, RTL page and security headers.
- `tests/test_inventory_queries.py`: bounded query counts, expiry task Beat registration, catalog/inventory independence.
- `tests/test_inventory_failure_injection.py`: controlled failure injection across receipt, adjustment, reservation allocation insert, commit, release, packing, dispatch, reconciliation, shortfall, audit, and outbox paths; duplicate operations after success are safe.
- `tests/test_retention.py`: archive rollback/failure injection and concurrent archive workers.
- `tools/inventory_migration_check.sh` + `tools/inventory_migration_seed.py`: real PostgreSQL forward/reverse/reapply migration evidence and direct database guard checks on a disposable database.
- `tools/inventory_browser_check.mjs` + `tools/seed_inventory_e2e.py`: Playwright staff workflow for grouped and individual stock, authorization denials, and Persian RTL/English LTR viewport coverage (results and screenshots in `docs/reports/artifacts/a3-browser/`).
