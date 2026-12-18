# ADR-001 — Modular monolith architecture

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

The product has three layers (store, intelligence, business OS) and about thirty functional areas. The team is small and operates one VPS. The mission asks for independently understandable modules, but not independently deployed services.

## Decision

Build one Django project as a **modular monolith**. Each bounded area is a Django app under `apps/` with a fixed layer. Modules own their data and expose application services (`services.py`) and query interfaces (`queries.py`). Cross-module writes happen only through the owner module's service. Dependency direction is enforced by an automated import-linter check in CI.

## Alternatives considered

1. **Microservices per layer or per domain.** Rejected. It adds network failure modes, distributed transactions, service discovery, and operations cost without a measured scaling need for one small team.
2. **Single unstructured Django project with shared models.** Rejected. It creates hidden coupling, no clear data ownership, and makes the private ledger isolation and AI permission rules harder to enforce.
3. **Modular monolith with event sourcing or CQRS.** Rejected. Full event sourcing and CQRS add major complexity. A simple transactional outbox with a few append-only ledgers covers the needs.

## Advantages

- One deploy artifact, one database transaction can cover critical operations, simple operations on one VPS.
- Clear boundaries make later extraction of a module possible without a rewrite.
- Automated dependency checks catch drift.

## Disadvantages

- Boundaries depend on discipline and tooling; Python does not enforce them at runtime.
- One process failure affects all layers.

## Consequences

- Module map, layer rules, and allowed dependencies are defined in [SYSTEM_ARCHITECTURE.md](../SYSTEM_ARCHITECTURE.md).
- Import-linter contracts become part of the test suite.
- Modules never import another module's `models.py` for writes. Reads use `queries.py` or public services.

## Security implications

- Process-level isolation is not available inside one app. Private ledger gets database-level isolation instead (ADR-013).
- AI tools have no write capability by design: the AI module has no service handle for write operations of commerce modules.

## Performance implications

- In-process calls avoid network overhead. Long jobs are offloaded to workers (ADR-005).

## Operational implications

- Single deployment pipeline and one migration stream.
- Modules can be extracted later if a scaling trigger is measured.

## Migration implications

- Extracting a module later requires splitting its tables and replacing in-process calls with an API. Layer rules keep that extraction plausible.

## Conditions that justify revisiting

- A module needs independent scaling that cannot be met by adding web workers.
- Team size grows enough that a single release stream blocks delivery.
- A legal or compliance requirement demands a separately hosted service (for example the private ledger).
