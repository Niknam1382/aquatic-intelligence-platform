# A7 Accounting Ledger and Reconciliation Report

## Status

Implemented in `apps/l4/accounting` with migrations `0001_initial` and `0002_ledger_triggers`. Applied and verified on disposable PostgreSQL 18.7. Trigger SQL reviewed before application; all 12 accounting triggers created.

## Ledger rules

- Currency: integer Rial only (`currency_code` default `IRR`); DB trigger rejects any currency different from `LedgerConfig.functional_currency` and rejects a missing config row.
- Append-only: PostgreSQL triggers reject UPDATE/DELETE on `accounting_journalentry` and `accounting_journalline`; triggers reject UPDATE/DELETE on `accounting_expense` and `accounting_periodsnapshot`; supplier invoices reject DELETE and changes to financial fields (status workflow allowed); ledger config cannot be deleted and functional currency cannot change while entries exist.
- Balance: deferred constraint triggers verify each entry has at least two lines, debits equal credits, debits are positive, line currency equals entry currency, and entry currency equals functional currency. Verified by an unbalanced insert test that raised and rolled back.
- Reversal: reversal entries must target an original entry, only one reversal per original is allowed, and a deferred trigger verifies reversal lines mirror the original lines with debit/credit swapped. Reversing an already reversed entry raises.
- Sequence: `accounting_journal_entry_no_seq` supplies monotonic entry numbers (usage grant for the runtime role is a deployment step documented in operations).

## Chart of accounts and posting

- `seed_chart_of_accounts` / management command seeds configurable accounts (1000 Cash/Bank, 1010 Gateway Clearing, 1020 AR, 1100/1110/1120 Inventory asset accounts, 2000 AP, 2100 Customer Advances, 2200 Tax Payable with no activity, 3000 Equity, 4000 Sales Revenue, 4010 Sales Returns/Refunds, 5000 COGS, 5100 Gateway Fees, 5200 Mortality/Wastage, 5300 Breeding Costs, 6000 Operating Expenses). Idempotent.
- Source keys are idempotent: duplicates return the existing entry (`created=False`). A retry test confirmed one entry per source key.
- Verified consumers:
  - `payment.captured` -> Dr 1010 / Cr 2100 (advances; no revenue recognition, ODD-23 open).
  - `payment.fee_recorded` -> Dr 5100 / Cr 1010 (only from real fee facts).
  - `refund.completed` -> Dr 2100 / Cr 1010.
  - `settlement.recorded` -> Dr 1000 net + Dr 5100 fee / Cr 1010 gross when `net + fee == gross`; otherwise opens a high-severity `source_mismatch` issue and posts nothing.
  - `inventory.mortality_recorded` with recorded cost -> Dr 5200 / Cr 1100 at recorded cost with batch/product refs; missing/unknown cost opens a `missing_cost` reconciliation issue instead of guessing.
  - Receipt-only, no posting: `order.paid` (duplicate prevention), `breeding.cost_recorded` (ODD-25), `doa.claim.decided` (ODD-03/23), `shipment.delivered`, `order.completed`.
- Expense and supplier invoice workflows record facts; AP posting gate `AIP_ACCOUNTING_AP_POSTING_ENABLED` defaults false. Revenue policy `AIP_ACCOUNTING_REVENUE_POLICY` defaults unset; archive gate defaults false.
- Period snapshots store trial balance, P&L, cash flow, and inventory ledger balance (immutable).
- Reconciliation task `apps.l4.accounting.tasks.run_reconciliation_task` runs reconciliation and alert evaluation; also runnable from the management screen. Alerts and issues are deterministic.

## Triggers and migration verification

- Applied `0002_ledger_triggers` successfully on disposable PostgreSQL; verified trigger names exist.
- Forward/reverse/reapply of `0002` was not separately executed; reverse SQL drops triggers, functions, and the sequence.

## Tests and evidence

- `test_accounting_seed_post_balance_idempotent_reverse_and_triggers`: chart seed idempotency, balanced posting, duplicate key, unbalanced insert rejected, UPDATE/DELETE on journal rows rejected, reversal posted, second reversal rejected, net balances zero.
- `test_accounting_capture_settlement_fee_missing_cost_and_reconciliation`: capture idempotency, clearing vs advances accounts, fee posting, settlement arithmetic and mismatch issue, missing-cost issue, costed mortality posting with batch ref, receipt-only events, expense/invoice recording and immutability triggers, period snapshot immutability, reconciliation run.
- `test_accounting_retry_same_source_key_creates_one_entry`: retry creates one entry (true parallel-thread concurrency was not executed locally).
- HTTP: accounting dashboard returns 200 for owner and 403 for administrator (no accounting capability).

## Limitations and open decisions

- ODD-03, ODD-04 (tax), ODD-11 (retention), ODD-23 (revenue recognition), ODD-24 (valuation), ODD-25 (cost allocation), ODD-26 (multi-currency) remain open and gated. No tax logic, retention purge, valuation, or revenue recognition is implemented.
- The management views are minimal server-rendered screens; browser E2E not run (see browser report).
