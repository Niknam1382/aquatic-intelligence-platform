# A7 Breeding Management Report

## Status

Implemented in `apps/l2/breeding` with migration `breeding.0001_initial`. Verified by `tests/test_a7_business_os.py` on disposable PostgreSQL 18.7.

## Ownership and boundaries

- `apps/l2/breeding` owns colonies, breeding cycles, breeding batches, parent/source records, population estimates, raw cost facts, water parameter logs, and breeding mortality facts.
- Breeding never stores saleable stock quantities or writes inventory tables directly.
- Sale-ready intake calls `inventory.services.intake_pools(..., idempotency_key="breeding-intake:<batch_uuid>")` only.

## Models

- `Colony`, `BreedingCycle`, `BreedingBatch` (`growing`/`sale_ready`/`archived`; `inventory_pool_ids` stores `[{"pool_id", "readiness_class"}]`).
- `ParentLink` (role `sire`/`dam`/`parent`/`unknown`, optional parent animal or colony).
- `SourceRecord`, `PopulationEstimate`.
- `BreedingCost`: category (`food`, `water`, `electricity`, `equipment`, `labor`, `quarantine`, `substrate`, `medication`, `other`), amount in Rial, `direct`/`shared`; DB constraint forbids an allocation basis on shared costs (no allocation inference).
- `WaterParameterLog`, `MortalityRecord` (biological fact; source movement ref unique; never changes inventory counters).

## Sale-ready handoff

`mark_sale_ready(actor=..., batch_id=..., quantities_by_readiness_class={...})`:

1. Locks the batch row with `select_for_update` inside a transaction.
2. If the batch is already `sale_ready`, returns it unchanged (idempotent retry; no new stock).
3. Otherwise calls `inventory.services.intake_pools` with the canonical key `breeding-intake:<batch_uuid>`, stores returned pool IDs, sets status `sale_ready` and `sale_ready_at`.
4. Emits `breeding.batch.sale_ready` in the same transaction; reporting records a receipt.

Test evidence: repeating `mark_sale_ready` returned the same batch and pool IDs; only one intake movement exists with a key starting `intake:breeding-intake:<batch_uuid>`. Shared cost with no allocation basis was accepted and stored without allocation inference.

## Performance and query quality

Queries return bounded lists and aggregates in `apps/l2/breeding/queries.py`; `cost_summary` reports raw totals and shared-cost limitations. No N+1 was measured for breeding screens.

## Limitations and open decisions

- ODD-25 remains open: no cost allocation, unit-cost inference, or COGS posting is applied. Accounting records a receipt for `breeding.cost_recorded` only.
- Management views are minimal forms; browser E2E not run (see `A7_BROWSER_AND_E2E_ACCEPTANCE_REPORT.md`).
