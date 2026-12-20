# A7 Livestock Passport Implementation Report

## Status

Implemented in `apps/l2/livestock` with migration `livestock.0001_initial`. Verified by `tests/test_a7_business_os.py` (batch, animal, health, holding parameter, readiness, passport privacy and public view tests passed against disposable PostgreSQL 18.7 on 2026-12-20).

## Ownership and boundaries

- `apps/l2/livestock` owns biological batch identity, individual animal identity, health observations, holding parameter logs, and public passport publications.
- Livestock stores no stock quantity and never writes inventory tables directly.
- Animal registration calls `inventory.services.intake_unit` with `animal_ref`.
- Readiness requests call `inventory.services.set_readiness`; inventory owns unit/pool state and movements.
- Mortality consumption: livestock handler reacts to `inventory.mortality_recorded` and marks the animal or records a batch observation.
- Species facts are read through the species query interface only.

## Models

- `LivestockBatch`: public code, optional species/product UUID refs, variety, color, grade, origin, supplier ref/price (private), internal notes (private), status (`draft`/`active`/`archived`).
- `IndividualAnimal`: public code, batch, species/product refs, status (`active`/`deceased`/`archived`).
- `HealthObservation`: exactly one of animal/batch, date, type, description, visibility (`internal`/`public`).
- `HoldingParameterLog`: exactly one of animal/batch, parameter, decimal value, recorded time, visibility.
- `PassportPublication`: exactly one of animal/batch, optional species ref, public origin text, approved media UUID list, publication state (`draft`/`published`/`unpublished`), timestamps and publisher UUID. Partial unique constraints allow one published publication per animal and per batch.

## Public passport projection

`queries.public_passport(publication_id, language)` uses an explicit allowlist:

- publication id, published time, subject type, public code, variety, color, grade, public origin summary, entry date;
- public species summary when resolvable;
- public health observations and public holding parameters only;
- inventory readiness status (derived from inventory queries);
- approved media URLs only (media route verifies the asset UUID is in `approved_media`).

Never included: `supplier_ref`, `supplier_price_rial`, `internal_notes`, internal observations, internal parameters, inventory item/pool/unit IDs, costs, customers, or accounting data.

## Readiness mapping

`livestock.services.request_readiness` accepts an animal or a batch and calls `inventory.services.set_readiness(state=..., reason=...)`. Readiness values are the inventory readiness classes (for example `ready_for_sale`). The call and audit event are transaction-bound; the outbox event `livestock.readiness.requested` is consumed by reporting receipts.

## Tests and evidence

- `test_livestock_batch_animal_health_parameter_readiness_and_passport`: creates a catalog product fixture, batch, animal (idempotent inventory unit), public and internal health observations, holding parameter, readiness change, and published passport; asserts private notes, supplier ref, supplier price and internal health text do not appear in the public projection.
- `test_passport_public_view_and_private_field_isolation`: public passport HTML route returns 200 and does not leak private fields.
- `pytest tests/test_a7_business_os.py`: 20 passed (A7 suite; see master verification report for full regression).

## Limitations and open decisions

- ODD-26 live-sale rules and legal/scientific claims remain gated; `AIP_LIVESTOCK_LIVE_SALES_ENABLED` defaults false and no live-sale automation exists.
- Management screens are minimal server-rendered forms; no browser E2E was run in this continuation (see `A7_BROWSER_AND_E2E_ACCEPTANCE_REPORT.md`).
