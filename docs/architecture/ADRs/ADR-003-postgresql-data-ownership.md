# ADR-003 — PostgreSQL as primary database with explicit data ownership

- **Status:** Proposed (revised in Mission A0.1)
- **Date:** 2026-12-15

## Context

The platform needs transactional integrity for money and stock, rich relational data, JSON only where appropriate, full-text search as a candidate, and strong constraints. Every entity needs one owner module.

## Decision

Use **PostgreSQL 18** as the primary relational database for all modules except the owner private ledger (separate database, ADR-013). Apply these rules:

1. Every persistent entity has exactly one **owner module**. Only the owner writes its tables.
2. Other modules read via the owner's `queries.py` public functions or application services, never via raw joins into private tables from another module's write code. Cross-module reporting queries live in `reporting`, not in domain modules.
3. Use database constraints for invariants: foreign keys, unique constraints, `CHECK` constraints (for example stock bucket checks where every bucket is `>= 0` and `reserved + quarantined + unavailable + damaged <= on_hand`; product attribute discriminator/typed-column checks), composite foreign keys added by migration SQL where needed (product attribute discriminator and option ownership), deferred constraint triggers for cross-row journal balance, and conditional unique indexes. A normal `CHECK` constraint never reads another table.
4. Store money as non-negative integer Rial (IRR) with an explicit `currency_code` column on every amount; Toman is a display denomination only (1 Toman = 10 Rial) via one shared formatter. No floating point. See SYSTEM_ARCHITECTURE section 8.1 and ADR-012.
5. Use `JSONField` only for non-commercial, schema-flexible metadata (for example raw provider payload, telemetry). Never for price, SKU, stock, status, or payment state.
6. Use PostgreSQL full-text search plus `pg_trgm` for catalog and knowledge search initially. Revisit with ODD-21.

## Alternatives considered

1. **MySQL/MariaDB.** Rejected: weaker constraint and indexing features for this design, and PostgreSQL is the Django community default with the best JSONB and full-text tooling.
2. **MongoDB or document store for catalog.** Rejected: relational pricing, stock, and order integrity are central.
3. **Schema-per-module inside one database.** Rejected for now: adds migration and tooling complexity with little benefit in a single-team monolith. Ownership is enforced by code rules and tests. The private ledger is the exception because its risk is different.

## Advantages

- Strong constraints catch overselling and duplicate financial effects at the database level.
- One backup and restore path for business data.
- Good Django and psycopg 3 support.

## Disadvantages

- Cross-module queries need clear interfaces.
- Team must respect ownership rules and review them.

## Consequences

- Each module has an ownership table in the architecture document.
- A test contract verifies module imports. Code review checks cross-module table access.

## Security implications

- Database roles separate web, migration, and private ledger access where practical.
- Row-level security is not the primary tenant boundary; application-level ownership and explicit filters are. RLS is not used initially.

## Performance implications

- Indexes are defined per query pattern. Query-count budgets are tested for hot pages.

## Operational implications

- Backups use logical dumps plus WAL archiving if feasible on one VPS; at minimum nightly `pg_dump` with tested restore.

## Migration implications

- Django migrations are owned per app. Module boundary violations would surface as migration dependencies; these are not allowed across modules except through stable keys.

## Conditions that justify revisiting

- Search volume needs a dedicated search engine (ODD-21).
- A read-heavy analytics workload degrades the primary database; move reporting to a replica or extracted store.
