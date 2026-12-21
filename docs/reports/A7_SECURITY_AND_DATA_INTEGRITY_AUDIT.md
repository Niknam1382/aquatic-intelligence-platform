# A7 Security and Data Integrity Audit

## Scope

A7 Business OS modules: livestock, breeding, support/DOA, accounting, reporting, private ledger isolation foundation, role capabilities, outbox handlers, migrations and SQL triggers.

## Statically enforced boundaries

- Import-linter: 28 contracts kept, 0 broken, including 9 new A7 contracts (livestock, breeding, support, accounting, reporting, private ledger, no-importer-of-private-ledger, AI/catalog/knowledge isolation, inventory isolation).
- No cross-module ORM writes: livestock and breeding call inventory services (`intake_unit`, `set_readiness`, `intake_pools`); reporting is read-only; accounting consumes outbox events; support does not touch inventory/payments/accounting.
- Capabilities are server-side role checks; `is_superuser` is not a capability bypass. Owner is the only role with `private_ledger.access`. Administrator lacks all `accounting.*` capabilities.

## Accounting database integrity

Verified on disposable PostgreSQL 18.7 through real ORM/database operations:

- Append-only journal entry and line triggers reject UPDATE/DELETE.
- Deferred constraint triggers reject unbalanced entries and entries with fewer than two lines.
- Reversal guard prevents double reversal and wrong targets; deferred line-mirroring trigger verifies swapped debit/credit lines.
- Currency trigger enforces the configured functional currency (IRR) and fails when ledger config is missing.
- Expense and period snapshot triggers reject UPDATE/DELETE; supplier invoice financial fields immutable and rows not deletable; ledger config not deletable.
- Migration `0002_ledger_triggers` applied cleanly; reverse drops triggers/functions/sequence.

## Event contract and consumer audit

- Real event names verified against producers and consumers in code. Event types consumed by accounting: payment, fee, refund, settlement, mortality, breeding cost, DOA decided, order paid, delivery/completion. DOA decision and order paid produce receipt-only audit events, never financial postings. Fees post only from a real `payment.fee_recorded` fact or settlement fee field. Missing mortality cost creates a high-severity reconciliation issue instead of a guessed COGS/wastage value.
- Reporting registers receipt handlers for real A7 events that have no other domain consumer; the earlier invalid placeholder constant was removed.
- Outbox publish occurs inside active transactions in services; handlers use idempotent source keys and duplicate checks.

## Privacy

- Livestock public passport uses an explicit allowlist; tests assert supplier ref/price, internal notes, and internal observations are absent from both projection and HTML.
- DOA evidence is stored through media service and served only to owning customer or support staff with `private, no-store`.
- Private ledger routes require owner role + capability + MFA + recent password + gate + isolated alias; failures are generic 403/503 or login redirect; audit metadata contains no amounts.
- Reporting filters are allowlisted; CSV exports neutralize formula injection; export route requires `reporting.export` and records audit metadata.

## Open decisions and gates (not silently resolved)

ODD-03 (DOA compensation), ODD-04 (tax), ODD-11 (accounting retention), ODD-14 (private ledger domain), ODD-23 (revenue recognition), ODD-24 (inventory valuation), ODD-25 (cost allocation), ODD-26 (multi-currency), ODD-27 (private ledger isolation stage). All related automation is disabled by default or absent; production settings force the A7 gates off.

## Residual risks and limitations

- Stage 1 private ledger residual risk (web process holds both DB credentials) remains per ADR-013; split-role DB isolation was not executed on a live multi-role cluster in this continuation.
- No security penetration test or browser E2E was run in this continuation.
- PDF export replaces non-ASCII text with `?`; acceptable only as a minimal deterministic export. **Superseded in A7.1:** Unicode/RTL PDF export with embedded Vazirmatn (`docs/reports/A7_1_POST_ACCEPTANCE_HARDENING_REPORT.md`).

## Addendum — final acceptance hardening evidence (2026-12-20)

Browser E2E, true PostgreSQL concurrency, split-role private DB isolation, migration reverse/reapply drill, query/export performance, and the accounting atomicity fix were executed and documented in `A7_FINAL_SECURITY_AND_DATA_INTEGRITY_AUDIT.md` and `MASTER_A7_ACCEPTANCE_CLOSURE_REPORT.md`. The earlier "not executed" limitations in this report are superseded by that evidence; ODD-03/04/11/14/23/24/25/26/27 and release gates remain open.
