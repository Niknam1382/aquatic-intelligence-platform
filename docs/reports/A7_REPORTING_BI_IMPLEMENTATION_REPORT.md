# A7 Reporting and BI Implementation Report

## Status

Implemented in `apps/l4/reporting` with migration `reporting.0001_initial`. Verified by `tests/test_a7_business_os.py` (all nine report types, role filtering, saved reports, snapshots, exports, scenarios, HTTP routes and CSV injection test passed).

## Scope and read-only rule

Reporting is a read model only. It imports source models/queries for reads and never writes orders, payments, inventory, livestock, breeding, accounting, or the private ledger. Import-linter contracts forbid `apps.l4.reporting` from importing the private ledger, observability, assistant, or config.

## Services (`services.py`)

- `validate_filters`: allowlist `date_from` and `date_to` only; rejects unknown keys, non-ISO dates, and reversed ranges. Saved reports store only these validated filters; no SQL or expressions are accepted.
- `build_report(actor, report_type, filters)`: checks every capability required by the report type using `identity.capabilities.can`. Report types and required capabilities:
  - `sales_summary`: `reporting.view`, `orders.view`
  - `payments_verified`: `reporting.view`, `payments.view`
  - `accounting_summary`: `reporting.view`, `accounting.view`
  - `inventory_summary`: `reporting.view`, `inventory.view` (accounting ledger balance included only with `accounting.view`)
  - `breeding_costs`: `reporting.view`, `breeding.view`
  - `mortality_wastage`: `reporting.view`, `inventory.view`
  - `operating_expenses`: `reporting.view`, `accounting.view`
  - `reconciliation_status`: `reporting.view`, `accounting.view`
  - `support_summary`: `reporting.view`, `support.view`
- Saved reports: create/update/delete/list/run; owned reports are private; shared reports require `reporting.manage`; run re-checks current capabilities.
- Snapshots: immutable `ReportSnapshot` rows plus outbox `report.generated` and audit metadata (no private data).
- Exports: `export_report` requires `reporting.view` and `reporting.export`; records audit event with actor, report type, format, filters; returns CSV/XLSX/PDF bytes.
- Dashboard: widgets filtered by capability and `DashboardWidgetConfig` per role; widget config changes require `reporting.manage` and are audited.
- Scenario: deterministic linear percentage (-100..100) on `sales_summary` or `operating_expenses` base totals, Decimal half-up rounding to integer Rial, explicit non-forecast limitations.

## Query correctness (`queries.py`)

- Order totals are labelled as order values, not revenue. Verified payments and settlements are separate from accounting-posted revenue and expenses.
- Accounting summary reports trial balance, P&L with revenue recognition policy state, cash flow, and inventory ledger balance with ODD-24 valuation limitation.
- Inventory summary reports stock quantities; no valuation inference.
- Breeding cost totals are raw facts with ODD-25 limitation; shared costs are not allocated.
- Mortality/wastage reports recorded cost only and counts missing-cost records.
- Reconciliation reports counts, policy gates, open decisions, and issue metadata (no amounts).
- No private ledger data is queried anywhere.

## Exports (`exports.py`)

- CSV: UTF-8, `Metric,Value` header, formula-injection neutralization prefixes `=`, `+`, `-`, `@`, tab, CR with an apostrophe (tested).
- XLSX: stdlib zip with escaped inline strings, correct content types/relationships; tested only for zip signature and export consistency.
- PDF (A7 baseline): minimal valid PDF header/trailer/xref with ASCII-safe escaped text; tested for `%PDF-` signature. Non-ASCII characters were replaced with `?` by design. **Superseded in A7.1:** PDF export now embeds Vazirmatn, shapes Persian/Arabic text and applies RTL bidi; see `docs/reports/A7_1_POST_ACCEPTANCE_HARDENING_REPORT.md`.

## Event handlers (`handlers.py`)

Registers audit-receipt handlers for real produced events with no other domain consumer: `livestock.batch.created`, `livestock.readiness.requested`, `breeding.batch.created`, `breeding.batch.sale_ready`, `doa.claim.opened`, `support.ticket.updated`, `accounting.entry_posted`, `accounting.reconciliation_issue`, `accounting.alert_raised`, `report.generated`. The placeholder constant from the earlier draft was removed. Handlers are idempotent receipts, bounded, retry-safe, and do not mutate source records.

## Frontend

Templates: `reporting/dashboard.html`, `build.html`, `saved.html`, `saved_detail.html`, `scenario.html`, `snapshots.html`, `widgets.html`. Routes: `/manage/reports/`, `/build/`, `/export/`, `/saved/`, `/saved/<uuid>/`, `/scenario/`, `/snapshots/`, `/widgets/`. Export route returns 403 for a support-role user without `reporting.export`. Empty states exist for reports with no rows.

## Limitations

- Query-count/N+1 benchmarks and export memory/runtime measurements were not run in this continuation.
- XLSX and PDF files were not opened in a spreadsheet/PDF viewer locally; only signatures and consistency were tested.
- Browser E2E and accessibility checks were not run (see browser report).
