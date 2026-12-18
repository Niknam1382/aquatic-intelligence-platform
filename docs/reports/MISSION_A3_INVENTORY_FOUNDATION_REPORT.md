# Mission A3 Inventory Foundation Report

- **Date:** 2026-12-17
- **Branch:** `main`
- **HEAD:** `9f685435b9915d6788eb852b43fe45023f438ab1`
- **Worktree:** preserved, uncommitted/untracked; no commit, push, deploy, reset, clean, or branch switch was performed.
- **Verdict:** A3 inventory foundation is implemented and locally verified. **Ready for independent review** with the known limitations and open decisions listed in section 16. A4 was not started.

## 1. Scope and architecture traceability

The approved architecture (ADR-010 as revised in A0.5, SYSTEM_ARCHITECTURE v1.4, ADR-004, ADR-018, ADR-020, A0.5 assumption A-03) is authoritative. A3 adds only `apps/l2/inventory` and its wiring, tests, tools, docs, and CI steps. Catalog owns Product definitions and public catalog presentation; inventory stores only opaque UUIDs (`product_id`, `batch_ref`, `animal_ref`, `order_ref`, `order_line_ref`, `shipment_ref`). Inventory has no model imports from orders, payments, shipping, livestock, breeding, or checkout. No Checkout, Cart, Payments, Shipping, Livestock, Breeding, Accounting, or AI module was created.

Traceability maps existing requirement groups PRD-INV-01..06 and ADR-010. The detailed mapping is in `docs/architecture/TRACEABILITY_MATRIX.md` section "A3 inventory implementation traceability".

## 2. Files changed for A3

New inventory module:

- `apps/l2/inventory/__init__.py`
- `apps/l2/inventory/apps.py`
- `apps/l2/inventory/models.py`
- `apps/l2/inventory/services.py`
- `apps/l2/inventory/queries.py`
- `apps/l2/inventory/tasks.py`
- `apps/l2/inventory/admin.py`
- `apps/l2/inventory/admin_forms.py`
- `apps/l2/inventory/migrations/__init__.py`
- `apps/l2/inventory/migrations/0001_initial.py`

Admin templates and static CSS:

- `templates/admin/inventory/receive_pool.html`
- `templates/admin/inventory/receive_unit.html`
- `templates/admin/inventory/adjust_pool.html`
- `templates/admin/inventory/reclassify_pool.html`
- `templates/admin/inventory/reclassify_unit.html`
- `templates/admin/inventory/reserve_stock.html`
- `templates/admin/inventory/inventoryitem/change_list.html`
- `templates/admin/inventory/stockpool/change_list.html`
- `templates/admin/inventory/stockunit/change_list.html`
- `templates/admin/inventory/stockreservationgroup/change_list.html`
- `templates/admin/inventory/stockreservationgroup/change_form.html`
- `static/admin_inventory.css`

Wiring and configuration:

- `config/settings/base.py` (inventory app, Beat `expire-reservations`, TTL/grace/max-hold/batch settings, `LocaleMiddleware` for admin language cookie)
- `config/celery.py` (inventory task autodiscovery)
- `apps/l1/identity/capabilities.py` and `roles.py` (`inventory.view`, `receive`, `adjust`, `reserve`, `commit`, `dispatch`, `policy.manage`; Inventory Manager role)
- `apps/l2/catalog/queries.py` (catalog product existence and label helpers for the UUID boundary)
- `pyproject.toml` (import-linter contract: inventory may import core, audit, jobs, catalog UUID boundary, identity; catalog never imports inventory)
- `.env.example` and `compose.yaml` (inventory settings defaults)
- `.github/workflows/ci.yml` (docs validation step, inventory reverse/reapply migration step, ruff coverage for new tools, inventory browser job steps)

Tests:

- `tests/test_inventory_domain.py`
- `tests/test_inventory_concurrency.py`
- `tests/test_inventory_failure_injection.py`
- `tests/test_inventory_admin.py`
- `tests/test_inventory_queries.py`
- `tests/test_retention.py` (outbox archive regression tests added before A3; preserved)

Tools:

- `tools/inventory_migration_check.sh`
- `tools/inventory_migration_seed.py`
- `tools/seed_inventory_e2e.py`
- `tools/inventory_browser_check.mjs`

Documentation:

- `docs/inventory/INVENTORY_FOUNDATION.md`
- `docs/architecture/OPEN_DECISIONS.md` (ODD-29..32)
- `docs/architecture/TRACEABILITY_MATRIX.md` (A3 traceability section)
- `docs/operations/OPERATIONS.md` (inventory operations section)
- `docs/development/DEVELOPMENT.md` (inventory verification commands)
- `docs/reports/MISSION_A1_1_CORRECTIONS_REPORT.md` (regression addendum)
- `docs/reports/MISSION_A2_CATALOG_FOUNDATION_REPORT.md` (regression addendum)
- `docs/reports/MISSION_A3_INVENTORY_FOUNDATION_REPORT.md` (this report)
- `README.md` (status and report link)
- `tools/validate_docs_a02.py`, `validate_docs_a04.py`, `validate_docs_a05.py` (32 open decisions, range ODD-01..ODD-32)

Artifacts:

- `docs/reports/artifacts/a3-browser/` (52 screenshots, `results-inventory.json`)

## 3. Models and ownership

| Model | Owner | Purpose / key fields |
| --- | --- | --- |
| `InventoryItem` | inventory | One immutable tracking shape per catalog product. `product_id` opaque UUID unique; `tracking_mode` in `pool`, `unit`. |
| `StockPool` | inventory | Homogeneous grouped stock. `inventory_item`, `product_id`, `batch_ref` (opaque), `readiness_class`, stored `on_hand`, `reserved`, `committed`, cost reference, location, notes. |
| `StockUnit` | inventory | Individual stock item. `inventory_item`, `product_id`, `animal_ref` (opaque UUID unique when present), `serial_ref` (unique per item when present), `batch_ref`, one exclusive `state` out of 13, optional `pool_ref`, photo asset refs, notes. No biological record is created. |
| `StockReservationGroup` | inventory | One group per checkout submission. `public_id`, unique `submission_key` UUID, `request_fingerprint`, `order_ref` opaque, `status`, `expires_at`, `expiry_deferred_until`, `payment_hold_until`, `payment_hold_reason`. |
| `StockReservation` | inventory | One allocation row for an order line and one pool or one unit. Exactly one of `pool`/`unit`; `quantity`, `committed_quantity`, `dispatched_quantity`, `status`, `expires_at`. |
| `StockMovement` | inventory | Append-only ledger row with exact bucket deltas (`on_hand_delta`, `reserved_delta`, `committed_delta`), unit state change, pool transfer refs, reservation/order/shipment refs, actor, reason, unique `idempotency_key`, cost evidence fields. |
| `StockReconciliation` | inventory | Physical count record; difference is applied only as a new correction movement. |
| `InventoryShortfall` | inventory | Evidence record for future order/payment orchestration when stock cannot be committed; never edits orders or payments. |

## 4. Services and transitions

Implemented services:

- Receipt and intake: `receive_pool_stock`, `intake_pools` (one pool per readiness class per batch), `intake_unit` (idempotent on `animal_ref` or serial/idempotency key).
- Adjustment and readiness: `adjust_pool_stock` (free stock only, reason required), `reclassify_pools` (paired transfer between homogeneous classes; staging transfers move complete committed allocations only and repoint reservations), `reclassify_unit` (explicit safe unreserved transitions; `returned` blocked by ODD-30).
- Loss and reconciliation: `record_loss` (`mortality`, `loss`, `damage_to_loss` only for unreserved/uncommitted free stock; held/dispatched/packed/returned stock rejected under ODD-31), `record_pool_reconciliation` (creates count record and new `reconciliation_gain`/`reconciliation_loss` movement; never edits movements), `record_shortfall`.
- Reservations: `reserve_stock` (multi-line atomic, unique `submission_key`, fingerprint conflict check, deterministic row locks, PostgreSQL advisory lock per submission), `protect_reservation`, `mark_captured`, `release_reservation`, `expire_due_reservations`, `tasks.expire_reservations`.
- Fulfilment: `commit_reservation`, `release_commitment`, `pack_order_lines`, `dispatch_order_lines`, `record_delivery`, `record_shortfall`.

Key semantics implemented and tested:

- Only `ready_for_sale` pools and `available` units enter new reservations. Pool `available = on_hand - reserved - committed` only for `ready_for_sale`; other classes return 0.
- `ready_for_shipping` is never saleable; database requires `reserved = 0` and `committed = on_hand`.
- Commitment moves `reserved -> committed`; `on_hand` unchanged.
- Packing writes zero-delta movement; unit `committed -> packed`.
- Dispatch is the single physical exit for customer shipments: `on_hand -= q`, `committed -= q` once; unit `packed -> dispatched`.
- Delivery writes a zero-delta movement; unit `dispatched -> delivered`.
- Duplicate dispatch returns the original result without a second decrement.
- No operation lets a bucket become negative.
- Pool automatic allocation uses ascending pool ID (ADR-010 §6). Unit reservations require an explicit `unit_id`; automatic unit selection is not invented (ODD-32).
- `returned` unit physical presence is open (ODD-30): transition blocked, reported separately in queries/admin and excluded from `physical`.
- Held-stock loss resolution is open (ODD-31): rejected, with `InventoryShortfall` evidence surface preserved.
- Outbox archive retention is ODD-29, separate from accounting retention ODD-11; archive rows stay durable, dedup markers and idempotency keys are preserved.
- Automatic reservation expiry **is approved** by ADR-010 §7 and assumption A-03 (TTL 1200s, grace 1800s, maximum hold 3600s). The Beat task and payment-hold semantics implement that policy exactly; captured-awaiting-commit groups never expire.

## 5. Database constraints and triggers

Created by `inventory/migrations/0001_initial.py` (PostgreSQL, not SQLite):

- 8 tables, 149 constraints, 71 indexes on a fresh database.
- Pool CHECKs: valid readiness; nonnegative buckets; `reserved + committed <= on_hand`; `reserved = 0` outside `ready_for_sale`; `committed = 0` outside `ready_for_sale`/`ready_for_shipping`; `ready_for_shipping` implies `reserved = 0 AND committed = on_hand`; non-sale classes hold no reserved/committed stock.
- Reservation CHECKs: exactly one of pool/unit; positive quantity; unit quantity 1; bounds `dispatched <= committed <= quantity`; valid status; unique `(group, order_line_ref, pool/unit)`; one active row per `(order_line_ref, pool)`/`(order_line_ref, unit)`.
- Unique `submission_key`; unique `StockMovement.idempotency_key`; unique `StockUnit.animal_ref` and `(inventory_item, serial_ref)`; unique `InventoryItem.product_id`.
- Triggers (4) and functions (4):
  - `inventory_item_immutable_fields_trigger`: `product_id` and `tracking_mode` immutable.
  - `inventory_pool_tracking_guard_trigger`: pool rows require a pool-mode item and matching product.
  - `inventory_unit_tracking_guard_trigger`: unit rows require a unit-mode item and matching product.
  - `inventory_movement_guard_trigger`: rejects `UPDATE`/`DELETE` (append-only) and rejects movement rows whose pool/unit shape does not match the item mode and ownership.
- Reverse SQL drops triggers/functions; Django drops the tables/constraints on reverse.

## 6. Migration evidence (real PostgreSQL 18.7)

Command: `bash tools/inventory_migration_check.sh aip_a3_mig` on disposable database `aip_a3_mig` (dropped after verification).

Observed output:

```
inventory
 [ ] 0001_initial
... all migrations applied from empty database ...
Applying inventory.0001_initial... OK
TABLES=inventory_inventoryitem,inventory_inventoryshortfall,inventory_stockmovement,inventory_stockpool,inventory_stockreconciliation,inventory_stockreservation,inventory_stockreservationgroup,inventory_stockunit
TRIGGERS=inventory_item_immutable_fields_trigger,inventory_movement_guard_trigger,inventory_pool_tracking_guard_trigger,inventory_unit_tracking_guard_trigger
FUNCTIONS=inventory_item_immutable_fields,inventory_movement_guard,inventory_pool_tracking_guard,inventory_unit_tracking_guard
CONSTRAINTS=149
INDEXES=71
SEEDED_ROWS 1 1 8797ce20-bc32-479d-b5bc-3039b2c42ec8 5 3
DB_GUARDS_REJECTED 7 OF 7
MODE_GUARD_REJECTED_POOL_FOR_UNIT_ITEM
PRODUCT_GUARD_REJECTED_MISMATCH
Unapplying inventory.0001_initial... OK
INVENTORY_TABLES_AFTER_REVERSE=0
INVENTORY_TRIGGERS_AFTER_REVERSE=0
CATALOG_TABLES_STILL_PRESENT=13
OTHER_APPS_PRESENT=audit,auth,catalog,core,django,identity,jobs,media
Applying inventory.0001_initial... OK
TABLES_AFTER_REAPPLY=8
TRIGGERS_AFTER_REAPPLY=4
CONSTRAINTS_AFTER_REAPPLY=149
No changes detected
inventory
 [X] 0001_initial
DROP DATABASE
MIGRATION CHECK COMPLETE
```

Direct database violations verified: movement UPDATE and DELETE, item tracking-mode change, `reserved=99`, `on_hand=-1`, readiness changed to `ready_for_shipping` on a pool with reserved stock, reserved/committed inconsistency (7 of 7 rejected); pool inserted for unit-mode item rejected; pool inserted with mismatched product rejected. The seed also confirmed a representative pooled receipt, reservation, and individual unit workflow.

## 7. Transaction boundaries and failure injection

`tests/test_inventory_failure_injection.py` (6 tests, real PostgreSQL transactions) injects failure in:

- receipt (audit failure) -> no pool or movement survives;
- adjustment (movement failure) -> bucket and movement unchanged;
- reservation after bucket/allocation preparation (allocation insert failure) -> no group, reservation, movement, or reserved increment survives;
- commit (outbox failure) -> remains active, reserved unchanged, no commitment movement;
- release_commitment (audit failure) -> remains committed, no commit_release movement;
- packing and dispatch (audit/movement failure) -> no packing/dispatch movement, `on_hand` and `committed` unchanged;
- reconciliation and shortfall (outbox/audit failure) -> count, movement, shortfall rolled back;
- duplicate receipt, duplicate reservation submission after client timeout, and duplicate unit intake are safe.

Every write service wraps stock changes, movement, audit, and outbox in one `transaction.atomic()` block.

## 8. PostgreSQL concurrency evidence

`tests/test_inventory_concurrency.py` (8 tests) uses `threading.Barrier`, independent connections (`connections.close_all()` per thread), and `transaction=True`:

1. Concurrent reservations on a 5-unit pool (two requests of 4) -> exactly one succeeds, one conflict; `reserved = 4`, `available = 1`, one group.
2. Two workers reserve the same individual unit -> exactly one succeeds; one reservation movement.
3. Concurrent identical `submission_key` -> both return the same group; `reserved` counted once.
4. Concurrent duplicate commit -> both return committed; one commitment movement; `committed = 5`.
5. Concurrent duplicate dispatch -> exactly one non-duplicate result, one duplicate result; `on_hand` and `committed` decremented once; one dispatch movement.
6. Concurrent reservations on two independent explicit pools both succeed without contention.
7. Concurrent reservations on two distinct units both succeed; concurrent duplicate release on one group returns success twice but writes one release movement.
8. Conflicting submission using an existing `submission_key` is rejected; one group and one reservation allocation remain.

## 9. Audit and Outbox behaviour

- Every material operation writes an audit event with actor, reason, metadata, and movement IDs in the same transaction via `audit_services.record`.
- Inventory publishes to the existing transactional outbox in the same transaction: `inventory.movement_posted`, `inventory.reservation_group_created`, `inventory.reservation_expired`, `inventory.stock_committed`, `inventory.dispatched`, and `inventory.mortality_recorded` for mortality. No production inventory event consumers are registered because no downstream module exists yet.
- Browser DB verification showed outbox records for both grouped and unit flows (`inventory.movement_posted`, `inventory.reservation_group_created`, `inventory.stock_committed`, `inventory.dispatched`).
- Outbox archive regression remains covered by `tests/test_retention.py`; archive failure rolls back, concurrent archive workers are safe, `ProcessedEvent` rows are preserved.

## 10. Staff permissions and admin workflows

Capabilities: `inventory.view`, `inventory.receive`, `inventory.adjust`, `inventory.reserve`, `inventory.commit`, `inventory.dispatch`, `inventory.policy.manage`.

- Owner and Administrator: all inventory capabilities including policy management.
- Inventory Manager: view, receive, adjust, reserve, commit, dispatch; no policy management.
- Content Editor: none.
- Customer and anonymous: none; admin requires staff session.

Django Admin model tables are read-only (add/change/delete denied). Mutations use capability-checked custom POST views: receive pool, receive unit, adjust/reclassify pool, reclassify unit, record reservation, commit/release/release-commitment/pack/dispatch/deliver reservation group. GET on state-changing actions is rejected (403). Forged POST from a content editor is 403 and changes nothing. Raw counter edits, bulk edits, public stock-quantity UI, and fake cart/checkout/payment/shipping controls are absent.

Defects found and fixed during the browser audit:

- Reservation action forms were nested inside the read-only admin change form; browsers merged them and buttons submitted the read-only admin form (403). Fixed by rendering action modules outside the admin form block.
- Inline `style` attributes in the reservation template caused CSP console violations. Removed all inline styles.
- Wide allocation tables caused horizontal overflow on narrow viewports. Added `static/admin_inventory.css` through admin `Media`.
- Admin had no language switching middleware and always rendered Persian. Added standard Django `LocaleMiddleware`, enabling `django_language` cookie switching; verified Persian RTL and English LTR.
- Added a capability-checked staff "Record reservation" admin view (calls `reserve_stock` with explicit UUID submission key) so the complete reservation workflow is usable in the browser without building checkout.

## 11. Actual Playwright workflow results

Command: `node tools/inventory_browser_check.mjs --base-url http://127.0.0.1:8011 --out-dir docs/reports/artifacts/a3-browser --seed-file a3-e2e-seed.json` against disposable `aip_e2e` with a real development server and PostgreSQL.

Observed result:

```
{
  "passed": true,
  "workflowSteps": 24,
  "viewportCases": 52,
  "failures": [],
  "consoleErrors": [],
  "failedRequests": [],
  "badResponses": []
}
```

Workflow steps executed:

- Inventory manager login.
- Grouped receipt via admin Receive grouped stock form (pool readiness visible).
- Reservation created with UUID submission key and explicit pool; idempotent retry returns the same group page.
- Over-reservation shows a meaningful conflict and changes nothing.
- Commit reservation via action form; physical stock remains.
- Staging reclassification of committed stock to `ready_for_shipping`.
- Pack, dispatch once, duplicate dispatch, delivery via action forms.
- Movement history page inspected.
- Individual unit receipt (serial), available state, reservation, competing reservation rejected with conflict, commit, pack, dispatch, delivery; state visible at each step; movement history inspected.
- Authorization: anonymous redirected to login and forged anonymous POST rejected with no effect; customer blocked; content editor gets 403 on list and forged POST; GET on commit action returns 403.
- Persian RTL and English LTR at viewports 320, 360, 375, 390, 430, 768, 1024, 1280, 1440 (52 page/viewport/language cases), checking `lang`, `dir`, no horizontal overflow, no console/CSP errors, no failed requests.

Post-run database verification on `aip_e2e`:

```
POOLS [{'id': 1, 'readiness_class': 'ready_for_sale', 'on_hand': 14, 'reserved': 0, 'committed': 0}, {'id': 2, 'readiness_class': 'ready_for_shipping', 'on_hand': 0, 'reserved': 0, 'committed': 0}]
UNITS [{'id': 1, 'state': 'delivered', ...}]
GROUPS [{'id': 2, 'status': 'dispatched'}, {'id': 1, 'status': 'dispatched'}]
MOVEMENT_COUNTS [{'kind': 'commitment', 'n': 2}, {'kind': 'delivery', 'n': 2}, {'kind': 'dispatch', 'n': 2}, {'kind': 'intake', 'n': 2}, {'kind': 'packing', 'n': 2}, {'kind': 'reclassify', 'n': 2}, {'kind': 'reservation', 'n': 2}]
UNIT_MOVES [('intake', 1, 0, 0), ('reservation', 0, 1, 0), ('commitment', 0, -1, 1), ('packing', 0, 0, 0), ('dispatch', -1, 0, -1), ('delivery', 0, 0, 0)]
P1_SUMMARY {'physical': 14, 'saleable': 14, 'reserved': 0, 'committed': 0, 'dispatched_total': 6}
```

Interpretation: grouped 20 received = 14 still on hand + 6 dispatched; staging pool ends at 0; duplicate dispatch did not add a second movement; packing and delivery have zero `on_hand`/`reserved`/`committed` deltas; unit has exactly one dispatch movement and one zero-delta delivery; all bucket equations hold.

Screenshots and JSON are stored in `docs/reports/artifacts/a3-browser/` (52 PNG screenshots + `results-inventory.json`). Viewport simulation is not physical-device testing.

## 12. Scheduled task evidence (real Beat and Worker)

Approved policy: ADR-010 §7 and assumption A-03 authorize automatic reservation expiry. Real processes were used against disposable `aip_e2e` with isolated Redis DB 12 and `AIP_INVENTORY_EXPIRY_INTERVAL_SECONDS=2`; one active reservation was seeded with `expires_at` in the past.

Observed logs:

```
[2026-12-18 01:12:14,704] Scheduler: Sending due task expire-reservations (inventory.tasks.expire_reservations)
Task inventory.tasks.expire_reservations[0f115cdc...] received
Task inventory.tasks.expire_reservations[0f115cdc...] succeeded ... {'expired_groups': 1, 'expired_allocations': 1}
... later runs succeeded with {'expired_groups': 0, 'expired_allocations': 0}
GROUP_STATUSES [(1, 'dispatched'), (2, 'dispatched'), (3, 'expired')]
EXPIRE_MOVEMENTS 1
POOL [{'on_hand': 14, 'reserved': 0, 'committed': 0}]
```

The first scheduled execution expired the due group and released its reserved quantity; repeated executions were idempotent; no active future reservation was released. Tests also verify `protect_reservation` and captured-hold groups are skipped.

Compose services after `docker compose up -d --build`: `postgres`, `redis`, `scheduler`, `web`, `worker` all `healthy`; `migrate` reported `No migrations to apply`; `/healthz` 200; `/readyz` returned `{"status": "ok", "checks": {"database": "ok", "cache": "ok", "worker": "ok", "scheduler": "ok"}, "capabilities": {"web": "ok", "asynchronous": "ok"}}`; worker ping returned `pong`; Beat sent `drain-outbox`, `worker-heartbeat`, `scheduler-heartbeat` and worker processed outbox tasks.

## 13. Query counts and catalog independence

- `tests/test_inventory_queries.py` passed: `stock_overview()` uses at most 5 queries for 7 products (constant vs row count); `availability()` uses at most 3 queries; `product_stock_summary()`, empty availability, empty order groups, and bounded movement history tested.
- Catalog publication does not create inventory records, and public catalog pages expose no inventory/stock/quantity/availability fields. Catalog never imports inventory (import-linter contract kept).

## 14. Final regression and quality evidence

After the last source change, the full suite ran:

```
149 passed in 100.48s (0:01:40)
EXIT=0
```

Counts: **149 passed, 0 failed, 0 skipped, 0 errors**. This includes all prior A1.1/A2 tests (outbox archive/retention, ProcessedEvent preservation, Redis outage fallback, LoginAttempt bounded cleanup, Pillow media security, real-worker outbox integration, WorkerHeartbeat ownership, MFA boundary, catalog dynamic attributes/media/public/admin/browser-independent tests, concurrency) plus A3 domain, concurrency, failure-injection, admin, and query tests.

Other final checks (all exit 0 unless noted):

- Ruff: `All checks passed!`
- MyPy: `Success: no issues found in 122 source files`
- Import-linter: `Contracts: 10 kept, 0 broken.`
- Secret scan: `Secret scan passed (249 files checked).`
- Django check (test settings): `System check identified no issues (0 silenced).`
- Migration drift: `No changes detected`
- Docs validators: `validate_docs_a02.py` (`Baseline requirement IDs: 84`, `Open decisions: 32 (ODD-01..ODD-32)`, `Structural errors: 0`), `validate_docs_a04.py` and `validate_docs_a05.py` all checks `PASS`, structural errors 0.
- Frontend: `npm run build` exit 0; `npm run validate` -> `Frontend validation passed (27 templates, CSS and JS bundles checked).`
- pip-audit: `No known vulnerabilities found`; npm audit: `found 0 vulnerabilities`.
- `docker compose config --quiet` exit 0; CI YAML parsed with `npx yaml` exit 0.
- Production check: exit 1 with only the expected intentional blocker `observability.E003` (MFA for `/admin/` is not implemented).
- Catalog browser regression (`node tools/catalog_browser_check.mjs` on disposable `aip_e2e`): `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`.
- Redis outage/recovery (`tools/redis_outage_throttle_check.py http://127.0.0.1:8010`): exit 0, `"passed": true`, `"failures": []`, Redis restarted and running.

## 15. CI status

`.github/workflows/ci.yml` now includes:

- A3 test files through the full `pytest -ra` step.
- Inventory migration reverse (`migrate inventory zero`) and reapply (`migrate inventory`) in the PostgreSQL service job.
- Ruff coverage of the new migration/seed tools.
- Docs validators for 32 open decisions.
- Inventory browser steps in the browser job (seed via `tools/seed_inventory_e2e.py`, run `tools/inventory_browser_check.mjs`, upload both catalog and inventory artifacts).

CI YAML was parsed locally only. **Remote GitHub Actions was not executed**; no remote CI result is claimed.

## 16. Unresolved decisions and known limitations

Open decisions remain open and are enforced by rejection or separation, not invented:

- **ODD-29:** Outbox archive history-table retention. Archive rows stay durable with no deletion duration. ODD-11 remains accounting retention and is not reused.
- **ODD-30:** Physical presence of a `returned` unit. Customer-return transition is blocked; queries report returned units separately and exclude them from `physical`.
- **ODD-31:** Loss of reserved, committed, or packed livestock. Rejected with a domain conflict; future orchestrator contract is preserved through `record_shortfall`; no order/payment/refund logic was invented.
- **ODD-32:** Automatic individual-unit allocation selection. Only explicit `unit_id` is allowed; no FIFO/FEFO/other unit selection was invented. Pooled automatic allocation uses the approved ascending pool ID rule (ADR-010 §6).
- **ODD-24/25:** Inventory valuation and breeding/mortality cost allocation remain unimplemented; historical cost evidence fields are stored only.
- **MFA:** Not implemented. Production `/admin/` stays blocked by middleware and `observability.E003`; do not expose admin publicly.
- **Consumers:** No production inventory event consumers exist; future Checkout, Payments, Shipping, Livestock, Breeding, and Accounting modules must call inventory services/queries and never edit counters.
- **Environment limits:** Remote GitHub Actions was not run; physical devices were not tested (viewport simulation only); performance budgets (LCP/INP/CLS, load tests) were not measured. The scheduled expiry proof used a 2-second local Beat interval against a disposable database; Compose default is 60 seconds and was verified by configuration, health, and Beat logs.

## 17. Final acceptance verdict

A3 inventory foundation meets the approved A0.5/ADR-010 architecture for the implemented scope:

- PostgreSQL enforces readiness, bucket, tracking-mode, product-ownership, reservation, and append-only movement invariants, and migrations were genuinely applied, reversed, and reapplied on disposable PostgreSQL 18.7.
- Grouped shrimp stock and individually tracked Betta-style stock complete reservation, commit, packing, dispatch, and delivery workflows with correct physical quantities: packing and delivery have zero physical delta; dispatch decrements exactly once; duplicate dispatch does not decrement again.
- Concurrent reservations cannot oversell a pool or double-reserve a unit; multi-line reservation and all tested failure injections roll back fully.
- Staff permissions, forged-POST denial, RTL/LTR, responsive layout, CSP cleanliness, and movement/audit/outbox evidence were verified in a real browser workflow.
- Automatic reservation expiry matches the explicitly approved ADR-010 §7 / A-03 policy and ran through real Beat and worker processes.

**Status: implementation complete for review; ready for independent architectural and engineering review.** Production release remains blocked by the intentional MFA boundary and open business decisions. No commit, push, deploy, or A4 work was performed.

---

## 18. A4 regression preservation addendum (2026-12-18)

Mission A4 consumes inventory services without changing inventory ownership. Verified after the final source change:

- Full suite passed with zero failures/skips/errors; inventory domain, concurrency, failure-injection, admin, and query tests remain green.
- Inventory browser workflow re-run on disposable `aip_a1a3_e2e` after seeding with `tools/seed_inventory_e2e.py`: `{"passed": true, "workflowSteps": 24, "viewportCases": 52, "failures": [], "consoleErrors": [], "failedRequests": [], "badResponses": []}` (fresh artifacts in `docs/reports/artifacts/a3-browser/`).
- A4 uses only inventory contracts: `reserve_stock` with checkout submission key, `protect_reservation` / `unresolved_attempt` hold, `mark_captured` (captured-awaiting-commit hold), separate `commit_reservation`, `release_reservation` on unpaid cancel, and `InventoryShortfall` evidence on post-capture shortfall. Inventory never reads order or payment rows.
- Capture/commit separation verified in domain, PostgreSQL concurrency, and browser E2E: when stock commitment fails after verified capture, the order remains financially paid, the capture persists, inventory enters `needs_stock_resolution`, and no fake refund or reversal occurs.
- Migration check on disposable PostgreSQL: inventory migrations still reverse/reapply cleanly within the full `tools/commerce_migration_check.sh` run (all migrations applied, commerce reverse/reapply, drift none).
- A3 open decisions ODD-29..32 remain open; no inventory invariant was weakened.

## Independent Audit Addendum (2026-12-18)

See `docs/reports/MASTER_A1_A4_INDEPENDENT_AUDIT_REPORT.md`. Inventory audit found AUD-01 (missing reservation group after capture left order stuck/aborted fulfilment) and AUD-02 (unpaid cancellation failed when reservation already expired), both corrected with regression tests in `tests/test_commerce_domain.py`; strict integer parsing (`AUD-03`) was also applied to inventory quantity helpers. Inventory browser regression rerun on fresh disposable PostgreSQL database via `tools/inventory_browser_check.mjs`: passed, 24 workflow steps, 52 viewport cases, zero failures/console/request errors. Full pytest 182 passed; import-linter 17 contracts kept.
