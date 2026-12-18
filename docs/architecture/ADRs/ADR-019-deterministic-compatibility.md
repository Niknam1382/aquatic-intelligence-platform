# ADR-019 — Deterministic compatibility engine separate from AI

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

The compatibility engine must assess species, volume, water parameters, behavior, predation, injury risk, care requirements, and environment. Results are Compatible, Compatible with Conditions, High Risk, Incompatible, or Insufficient Information. AI may explain results but must not be the authoritative source. Evidence and rule version must be preserved.

## Decision

Build a **pure, deterministic rules engine** in the `compatibility` module:

- **Rule data is versioned and stored** (`RuleSet` with version, status draft/published, effective_from; `CompatibilityRule` with id, rule_set, rule_type, subject_species, object_species or factor, condition expression in a constrained structured format (no arbitrary code execution), severity level, message template per language, source reference, enabled flag).
- **Rule evaluation** takes a normalized input (`CompatibilityInput`: species IDs with counts, volume liters, temperature, pH, GH, KH, TDS, equipment or environment hints if available) and produces a deterministic result:
  - Findings: list of `RuleFinding(rule_id, rule_version, severity, explanation_key, evidence_reference, parameters)`.
  - Aggregate result: highest severity among findings, or `Insufficient Information` when required input fields are missing or species profile data is absent.
  - Output includes `evaluated_at`, `rule_set_version`, and the list of rules used with their source references. Results can be stored on aquarium profiles/plans for audit with their rule version.
- **Species data dependency:** rules read species profile parameters through `species.queries.get_profile(species_id)`, never duplicate values into rules. If a profile field is missing, the engine returns `Insufficient Information` for that factor.
- **Rule engine logic:** ordered deterministic evaluation, no randomness, no time-dependent behavior except version selection. Unit-tested with table-driven cases.
- **AI role:** the assistant can call `compatibility.evaluate()` through a read-only service and explain its findings. The assistant cannot create or override the verdict, and prompts state the engine result is authoritative.
- **Admin:** owners or content editors with scientific review rights can draft rule changes; publishing a rule set creates a new version and is audited. Previously stored results keep their old version reference.

## Alternatives considered

1. **LLM decides compatibility.** Rejected: non-deterministic, unauditable, unsafe for animal welfare.
2. **Rules hardcoded in Python if/else per species pair.** Possible for a tiny set; rejected for scalability and versioned evidence. Implementation may use a small declarative DSL evaluated by a pure Python evaluator, which is still deterministic code.
3. **External rules engine (Drools-like).** Rejected: operational and dependency cost.

## Advantages

- Traceable result with rule version and evidence.
- Tests are deterministic and table-driven.
- Content and scientific review can update rules without code deploy (data-driven), while logic stays in reviewed code.

## Disadvantages

- Rule authoring limits require careful design (operators, numeric ranges, existence checks).
- Every species profile field a rule needs must exist in `species` first.

## Consequences

- `compatibility` depends on `species` and optionally `aquariums` input data (by value, not storage).
- Rule set publication follows the content approval workflow (ADR-020).

## Security implications

- Rule conditions are parsed and validated against an allowlist; no code evaluation (`eval`, `exec`) is used.
- Admin rule editing is permissioned and audited.

## Performance implications

- Evaluation is in-memory and fast; species data is prefetched in one query.

## Operational implications

- Rule set versions are part of backups with the database.

## Migration implications

- New rule types extend the evaluator and require a new rule set version.

## Conditions that justify revisiting

- Rule complexity exceeds the declarative format (for example multi-step environmental simulations).
- External scientific data feeds require automated rule updates.
