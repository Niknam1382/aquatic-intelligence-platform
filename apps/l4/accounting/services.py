"""Accounting posting, reversal, expenses, invoices, reconciliation, snapshots.

All postings are deterministic SQL/Python calculations on stored facts. No
tax, retention, valuation, or allocation policy is invented. Revenue
recognition stays gated by ODD-23; AP posting by accounting policy setting;
tax accounts carry zero activity until ODD-04.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent
from apps.l1.identity.capabilities import can
from apps.l4.accounting.models import (
    Account,
    AccountingReconciliationIssue,
    Alert,
    AlertRule,
    Expense,
    JournalEntry,
    JournalLine,
    LedgerConfig,
    PeriodSnapshot,
    SupplierInvoice,
)

CAP_VIEW = "accounting.view"
CAP_POST = "accounting.post"
CAP_REVERSE = "accounting.reverse"
CAP_EXPENSES = "accounting.expenses"
CAP_SETTINGS = "accounting.settings"

ACCOUNT_CASH = "1000"
ACCOUNT_CLEARING = "1010"
ACCOUNT_RECEIVABLE = "1020"
ACCOUNT_INVENTORY_LIVE = "1100"
ACCOUNT_INVENTORY_AQUARIUMS = "1110"
ACCOUNT_INVENTORY_EQUIPMENT = "1120"
ACCOUNT_PAYABLE = "2000"
ACCOUNT_ADVANCES = "2100"
ACCOUNT_TAX_PAYABLE = "2200"
ACCOUNT_EQUITY = "3000"
ACCOUNT_SALES_REVENUE = "4000"
ACCOUNT_SALES_RETURNS = "4010"
ACCOUNT_COGS = "5000"
ACCOUNT_GATEWAY_FEES = "5100"
ACCOUNT_MORTALITY = "5200"
ACCOUNT_BREEDING_COSTS = "5300"
ACCOUNT_OPERATING_EXPENSES = "6000"

# Curated chart of accounts. Seeded by management command / service, not by
# irreversible hardcoded data in migrations.
CHART_OF_ACCOUNTS: list[tuple[str, str, str, str | None]] = [
    ("1000", "Cash and Bank", "asset", None),
    ("1010", "Payment Gateway Clearing", "asset", None),
    ("1020", "Accounts Receivable", "asset", None),
    ("1100", "Inventory — Live Animals", "asset", None),
    ("1110", "Inventory — Aquariums", "asset", None),
    ("1120", "Inventory — Equipment", "asset", None),
    ("2000", "Accounts Payable", "liability", None),
    ("2100", "Customer Advances / Unearned Revenue", "liability", None),
    ("2200", "Tax Payable (zero activity until ODD-04)", "liability", None),
    ("3000", "Owner's Equity", "equity", None),
    ("4000", "Sales Revenue", "revenue", None),
    ("4010", "Sales Returns and Refunds", "revenue", None),
    ("5000", "Cost of Goods Sold", "expense", None),
    ("5100", "Gateway Fees", "expense", None),
    ("5200", "Mortality and Wastage Expense", "expense", None),
    ("5300", "Breeding Costs", "expense", None),
    ("6000", "Operating Expenses", "expense", None),
]

SOURCE_ENTRY_KEYS = {
    "payment.captured": ("attempt_id",),
    "payment.fee_recorded": ("attempt_id", "fee_ref"),
    "refund.completed": ("refund_id",),
    "settlement.recorded": ("settlement_id",),
    "inventory.mortality_recorded": ("movement_id",),
    "breeding.cost_recorded": ("cost_id",),
    "doa.claim.decided": ("claim_id",),
}


def _actor(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("Authentication is required.")
    if not can(actor, capability):
        raise PermissionDeniedError(f"Missing required capability: {capability}")
    return uuid.UUID(str(actor.public_id))


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _optional_uuid(value: Any, field: str) -> uuid.UUID | None:
    if value in (None, ""):
        return None
    return _uuid(value, field)


def _date(value: Any, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD).") from exc


def _money(value: Any, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, (bool, float)):
        raise ValidationError(f"{field} must be an integer Rial amount.")
    try:
        amount = int(value)
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be an integer Rial amount.") from exc
    if str(value).strip() != str(amount) and not isinstance(value, str):
        raise ValidationError(f"{field} must be an integer Rial amount.")
    if amount < minimum:
        raise ValidationError(f"{field} must be at least {minimum}.")
    return amount


def _clean(value: Any, limit: int = 300) -> str:
    return str(value or "").strip()[:limit]


def _audit(
    *,
    actor_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: Any,
    metadata: dict[str, Any] | None = None,
    reason: str = "",
    actor_type: str = "user",
) -> None:
    audit_services.record(
        actor_id=actor_id,
        actor_type=actor_type if actor_id is not None or actor_type != "user" else "system",
        action=action,
        target_type=target_type,
        target_public_id=str(target_id),
        module="accounting",
        source="worker" if actor_type == "job" else "web",
        metadata=metadata or {},
        reason=reason,
    )


def _event(event_type: str, *, aggregate_type: str, aggregate_id: uuid.UUID, payload: dict[str, Any]) -> None:
    outbox.publish(event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id, payload=payload)


def ensure_ledger_config() -> LedgerConfig:
    config = LedgerConfig.objects.filter(pk=1).first()
    if config is None:
        config, _ = LedgerConfig.objects.get_or_create(pk=1, defaults={"functional_currency": "IRR"})
    return config


def seed_chart_of_accounts(*, actor: Any = None) -> dict[str, Any]:
    actor_id = _actor(actor, CAP_SETTINGS) if actor is not None else None
    ensure_ledger_config()
    created: list[str] = []
    existing: list[str] = []
    with transaction.atomic():
        accounts_by_code: dict[str, Account] = {a.code: a for a in Account.objects.all()}
        for code, name, account_type, parent_code in CHART_OF_ACCOUNTS:
            if code in accounts_by_code:
                existing.append(code)
                continue
            parent = accounts_by_code.get(parent_code) if parent_code else None
            account = Account.objects.create(
                code=code,
                name=name,
                account_type=account_type,
                parent=parent,
                currency_code="IRR",
                is_active=True,
            )
            accounts_by_code[code] = account
            created.append(code)
        _audit(
            actor_id=actor_id,
            action="accounting.chart.seeded",
            target_type="LedgerConfig",
            target_id="1",
            metadata={"created_count": len(created), "existing_count": len(existing)},
        )
    return {"created": created, "existing": existing}


def create_account(
    *,
    actor: Any,
    code: str,
    name: str,
    account_type: str,
    name_fa: str = "",
    parent_code: str | None = None,
) -> Account:
    actor_id = _actor(actor, CAP_SETTINGS)
    clean_code = _clean(code, 32).upper()
    clean_name = _clean(name, 200)
    if not clean_code or not clean_name:
        raise ValidationError("Account code and name are required.")
    if account_type not in {"asset", "liability", "equity", "revenue", "expense"}:
        raise ValidationError("Invalid account type.")
    parent = None
    if parent_code:
        parent = Account.objects.filter(code=_clean(parent_code, 32).upper()).first()
        if parent is None:
            raise NotFoundError("Parent account not found.")
    with transaction.atomic():
        if Account.objects.filter(code=clean_code).exists():
            raise ConflictError("Account code already exists.")
        account = Account.objects.create(
            code=clean_code,
            name=clean_name,
            name_fa=_clean(name_fa, 200),
            account_type=account_type,
            parent=parent,
            currency_code="IRR",
        )
        _audit(
            actor_id=actor_id,
            action="accounting.account.created",
            target_type="Account",
            target_id=account.public_id,
            metadata={"code": account.code, "type": account_type},
        )
    return account


def _normalize_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(lines, list) or len(lines) < 2:
        raise ValidationError("A journal entry requires at least two lines.")
    normalized: list[dict[str, Any]] = []
    accounts_by_code = {a.code: a for a in Account.objects.select_related("parent").all()}
    for index, raw in enumerate(lines, start=1):
        if not isinstance(raw, dict):
            raise ValidationError("Each journal line must be an object.")
        account: Account | None = None
        if raw.get("account_code"):
            account = accounts_by_code.get(str(raw["account_code"]).upper())
        elif raw.get("account_id"):
            try:
                account = Account.objects.filter(public_id=uuid.UUID(str(raw["account_id"]))).first()
            except ValueError, TypeError:
                account = None
        if account is None:
            raise ValidationError("Journal line references an unknown account.")
        if not account.is_active:
            raise ValidationError(f"Account {account.code} is inactive.")
        if account.currency_code != "IRR":
            raise ValidationError("Only IRR accounts are supported under ODD-26.")
        debit = _money(raw.get("debit", 0), "debit")
        credit = _money(raw.get("credit", 0), "credit")
        if (debit > 0) == (credit > 0):
            raise ValidationError("Each line requires exactly one positive debit or credit amount.")
        normalized.append(
            {
                "line_no": index,
                "account": account,
                "debit": debit,
                "credit": credit,
                "batch_ref": _optional_uuid(raw.get("batch_ref"), "batch_ref"),
                "product_ref": _optional_uuid(raw.get("product_ref"), "product_ref"),
                "memo": _clean(raw.get("memo", ""), 300),
            }
        )
    total_debit = sum(line["debit"] for line in normalized)
    total_credit = sum(line["credit"] for line in normalized)
    if total_debit <= 0 or total_debit != total_credit:
        raise ValidationError("Journal entry must balance with positive total debits equal to credits.")
    return normalized


def _next_entry_no() -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval('accounting_journal_entry_no_seq')")
        return int(cursor.fetchone()[0])


def _post_entry_internal(
    *,
    source_type: str,
    source_id: str,
    external_key: str,
    accounting_date: date,
    memo: str,
    lines: list[dict[str, Any]],
    actor_id: uuid.UUID | None,
    entry_type: str = "original",
    reverses_entry: JournalEntry | None = None,
) -> tuple[JournalEntry, bool]:
    source_type = _clean(source_type, 64)
    source_id = _clean(source_id, 128)
    external_key = _clean(external_key, 160)
    if not source_type or not source_id or not external_key:
        raise ValidationError("source_type, source_id, and external_key are required.")
    config = ensure_ledger_config()
    if config.functional_currency != "IRR":
        raise ValidationError("Only the configured IRR functional currency is accepted (ODD-26).")
    if entry_type == "original":
        existing = JournalEntry.objects.filter(
            source_type=source_type, source_id=source_id, external_key=external_key
        ).first()
        if existing is not None:
            return existing, False
    normalized = _normalize_lines(lines)
    try:
        with transaction.atomic():
            entry_no = _next_entry_no()
            entry = JournalEntry.objects.create(
                entry_no=entry_no,
                accounting_date=_date(accounting_date, "accounting_date"),
                memo=_clean(memo, 500),
                source_type=source_type,
                source_id=source_id,
                external_key=external_key,
                entry_type=entry_type,
                reverses_entry=reverses_entry,
                currency_code=config.functional_currency,
                created_by=actor_id,
            )
            JournalLine.objects.bulk_create(
                [
                    JournalLine(
                        entry=entry,
                        line_no=line["line_no"],
                        account=line["account"],
                        debit_amount_rial=line["debit"],
                        credit_amount_rial=line["credit"],
                        currency_code=config.functional_currency,
                        batch_ref=line["batch_ref"],
                        product_ref=line["product_ref"],
                        memo=line["memo"],
                    )
                    for line in normalized
                ]
            )
    except IntegrityError as exc:
        existing = JournalEntry.objects.filter(
            source_type=source_type, source_id=source_id, external_key=external_key
        ).first()
        if existing is not None and entry_type == "original":
            return existing, False
        raise ConflictError("Journal entry violates a uniqueness or integrity constraint.") from exc
    _audit(
        actor_id=actor_id,
        action="accounting.entry.posted",
        target_type="JournalEntry",
        target_id=entry.public_id,
        metadata={"source_type": source_type, "entry_type": entry_type},
        actor_type="job" if actor_id is None else "user",
    )
    _event(
        "accounting.entry_posted",
        aggregate_type="JournalEntry",
        aggregate_id=entry.public_id,
        payload={
            "entry_id": str(entry.public_id),
            "entry_no": entry.entry_no,
            "entry_type": entry.entry_type,
            "source_type": entry.source_type,
            "source_id": entry.source_id,
        },
    )
    return entry, True


def post_entry(
    *,
    actor: Any,
    source_type: str,
    source_id: str,
    external_key: str,
    accounting_date: Any,
    memo: str,
    lines: list[dict[str, Any]],
) -> JournalEntry:
    actor_id = _actor(actor, CAP_POST)
    with transaction.atomic():
        entry, _created = _post_entry_internal(
            source_type=source_type,
            source_id=source_id,
            external_key=external_key,
            accounting_date=accounting_date,
            memo=memo,
            lines=lines,
            actor_id=actor_id,
        )
    return entry


def reverse_entry(*, actor: Any, entry_id: Any, reason: str, accounting_date: Any = None) -> JournalEntry:
    actor_id = _actor(actor, CAP_REVERSE)
    entry_uuid = _uuid(entry_id, "entry_id")
    clean_reason = _clean(reason, 300)
    if not clean_reason:
        raise ValidationError("A reversal reason is required.")
    original = JournalEntry.objects.filter(public_id=entry_uuid).first()
    if original is None:
        raise NotFoundError("Journal entry not found.")
    if original.entry_type != "original":
        raise ConflictError("A reversal entry cannot be reversed.")
    if JournalEntry.objects.filter(reverses_entry=original).exists():
        raise ConflictError("Journal entry is already reversed.")
    lines = [
        {
            "account_id": str(line.account.public_id),
            "debit": line.credit_amount_rial,
            "credit": line.debit_amount_rial,
            "batch_ref": line.batch_ref,
            "product_ref": line.product_ref,
            "memo": line.memo,
        }
        for line in original.lines.select_related("account").order_by("line_no")
    ]
    entry_date = _date(accounting_date, "accounting_date") if accounting_date else timezone.localdate()
    with transaction.atomic():
        try:
            entry, _created = _post_entry_internal(
                source_type="reversal",
                source_id=str(original.public_id),
                external_key=f"reversal:{original.public_id}",
                accounting_date=entry_date,
                memo=clean_reason,
                lines=lines,
                actor_id=actor_id,
                entry_type="reversal",
                reverses_entry=original,
            )
        except ConflictError as exc:
            raise ConflictError("Journal entry is already reversed or cannot be reversed.") from exc
        _audit(
            actor_id=actor_id,
            action="accounting.entry.reversed",
            target_type="JournalEntry",
            target_id=original.public_id,
            metadata={"reversal_entry_id": str(entry.public_id)},
            reason=clean_reason,
        )
    return entry


def record_expense(
    *,
    actor: Any,
    category: str,
    expense_date: Any,
    amount_rial: Any,
    description: str,
    credit_account_code: str = ACCOUNT_CASH,
    supplier_ref: str = "",
    invoice_ref: str = "",
    evidence_asset_ref: Any = None,
) -> Expense:
    actor_id = _actor(actor, CAP_EXPENSES)
    if category not in {
        c
        for c, _ in [
            ("operating", ""),
            ("rent", ""),
            ("utilities", ""),
            ("salaries", ""),
            ("supplies", ""),
            ("marketing", ""),
            ("maintenance", ""),
            ("other", ""),
        ]
    }:
        raise ValidationError("Invalid expense category.")
    amount = _money(amount_rial, "amount_rial", minimum=1)
    clean_desc = _clean(description, 500)
    if not clean_desc:
        raise ValidationError("Expense description is required.")
    credit_account = Account.objects.filter(
        code=_clean(credit_account_code, 32).upper(), is_active=True
    ).first()
    if credit_account is None:
        raise ValidationError("Credit account not found or inactive.")
    with transaction.atomic():
        ensure_ledger_config()
        expense = Expense.objects.create(
            category=category,
            expense_date=_date(expense_date, "expense_date"),
            amount_rial=amount,
            currency_code="IRR",
            description=clean_desc,
            supplier_ref=_clean(supplier_ref, 200),
            invoice_ref=_clean(invoice_ref, 200),
            evidence_asset_ref=_optional_uuid(evidence_asset_ref, "evidence_asset_ref"),
            credit_account_code=credit_account.code,
            recorded_by=actor_id,
        )
        _post_entry_internal(
            source_type="expense",
            source_id=str(expense.public_id),
            external_key=f"expense:{expense.public_id}",
            accounting_date=expense.expense_date,
            memo=f"Expense: {clean_desc}",
            lines=[
                {"account_code": ACCOUNT_OPERATING_EXPENSES, "debit": amount, "memo": clean_desc},
                {"account_code": credit_account.code, "credit": amount, "memo": clean_desc},
            ],
            actor_id=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="accounting.expense.recorded",
            target_type="Expense",
            target_id=expense.public_id,
            metadata={"category": category, "amount_rial": amount},
        )
    return expense


def record_supplier_invoice(
    *,
    actor: Any,
    invoice_no: str,
    supplier_ref: str,
    invoice_date: Any,
    amount_rial: Any,
    description: str = "",
    due_date: Any = None,
) -> SupplierInvoice:
    """Store a supplier invoice fact. AP posting stays gated/disabled by default."""
    actor_id = _actor(actor, CAP_EXPENSES)
    clean_no = _clean(invoice_no, 128)
    clean_supplier = _clean(supplier_ref, 200)
    if not clean_no or not clean_supplier:
        raise ValidationError("invoice_no and supplier_ref are required.")
    amount = _money(amount_rial, "amount_rial", minimum=1)
    with transaction.atomic():
        if SupplierInvoice.objects.filter(supplier_ref=clean_supplier, invoice_no=clean_no).exists():
            raise ConflictError("Supplier invoice already recorded.")
        invoice = SupplierInvoice.objects.create(
            invoice_no=clean_no,
            supplier_ref=clean_supplier,
            invoice_date=_date(invoice_date, "invoice_date"),
            due_date=_date(due_date, "due_date") if due_date else None,
            amount_rial=amount,
            currency_code="IRR",
            description=_clean(description, 500),
            status="recorded",
            recorded_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="accounting.supplier_invoice.recorded",
            target_type="SupplierInvoice",
            target_id=invoice.public_id,
            metadata={"amount_rial": amount},
        )
    return invoice


def set_supplier_invoice_status(*, actor: Any, invoice_id: Any, status: str) -> SupplierInvoice:
    actor_id = _actor(actor, CAP_EXPENSES)
    invoice_uuid = _uuid(invoice_id, "invoice_id")
    allowed = {
        "recorded": {"verified", "disputed", "cancelled"},
        "verified": {"disputed"},
        "disputed": {"verified", "cancelled"},
        "cancelled": set(),
    }
    if status not in allowed.get("recorded", set()) and status not in {"verified", "disputed", "cancelled"}:
        raise ValidationError("Invalid invoice status.")
    with transaction.atomic():
        invoice = SupplierInvoice.objects.select_for_update().filter(public_id=invoice_uuid).first()
        if invoice is None:
            raise NotFoundError("Supplier invoice not found.")
        if status not in allowed.get(invoice.status, set()):
            raise ConflictError(f"Cannot change invoice status from {invoice.status} to {status}.")
        invoice.status = status
        if status == "verified":
            invoice.verified_by = actor_id
            invoice.verified_at = timezone.now()
        invoice.save(update_fields=["status", "verified_by", "verified_at", "updated_at"])
        if status == "verified" and getattr(settings, "AIP_ACCOUNTING_AP_POSTING_ENABLED", False):
            _post_entry_internal(
                source_type="supplier_invoice",
                source_id=str(invoice.public_id),
                external_key=f"supplier_invoice:{invoice.public_id}",
                accounting_date=invoice.invoice_date,
                memo=f"Supplier invoice {invoice.invoice_no}",
                lines=[
                    {"account_code": ACCOUNT_OPERATING_EXPENSES, "debit": invoice.amount_rial},
                    {"account_code": ACCOUNT_PAYABLE, "credit": invoice.amount_rial},
                ],
                actor_id=actor_id,
            )
        _audit(
            actor_id=actor_id,
            action="accounting.supplier_invoice.status_changed",
            target_type="SupplierInvoice",
            target_id=invoice.public_id,
            metadata={"status": status},
        )
    return invoice


def open_reconciliation_issue(
    *,
    kind: str,
    severity: str,
    source_type: str,
    source_id: str,
    description: str,
    details: dict[str, Any] | None = None,
) -> AccountingReconciliationIssue:
    """Idempotently open one issue per kind + source while active."""
    existing = AccountingReconciliationIssue.objects.filter(
        kind=kind,
        source_type=source_type,
        source_id=source_id,
        status__in=["open", "investigating"],
    ).first()
    if existing is not None:
        return existing
    issue = AccountingReconciliationIssue.objects.create(
        kind=kind,
        severity=severity,
        status="open",
        source_type=source_type,
        source_id=source_id,
        description=description[:500],
        details=details or {},
    )
    _event(
        "accounting.reconciliation_issue",
        aggregate_type="AccountingReconciliationIssue",
        aggregate_id=issue.public_id,
        payload={
            "issue_id": str(issue.public_id),
            "kind": issue.kind,
            "severity": issue.severity,
            "source_type": issue.source_type,
        },
    )
    _audit(
        actor_id=None,
        actor_type="job",
        action="accounting.reconciliation_issue.opened",
        target_type="AccountingReconciliationIssue",
        target_id=issue.public_id,
        metadata={"kind": kind, "severity": severity},
    )
    return issue


def resolve_issue(*, actor: Any, issue_id: Any, status: str, note: str) -> AccountingReconciliationIssue:
    actor_id = _actor(actor, CAP_EXPENSES)
    if status not in {"investigating", "resolved", "closed"}:
        raise ValidationError("Invalid issue status.")
    issue = AccountingReconciliationIssue.objects.filter(public_id=_uuid(issue_id, "issue_id")).first()
    if issue is None:
        raise NotFoundError("Reconciliation issue not found.")
    if issue.status in {"resolved", "closed"}:
        raise ConflictError("Issue is already closed.")
    issue.status = status
    if status in {"resolved", "closed"}:
        issue.resolved_at = timezone.now()
        issue.resolved_by = actor_id
        issue.resolution_note = _clean(note, 1000)
    issue.save(update_fields=["status", "resolved_at", "resolved_by", "resolution_note", "updated_at"])
    _audit(
        actor_id=actor_id,
        action="accounting.reconciliation_issue.updated",
        target_type="AccountingReconciliationIssue",
        target_id=issue.public_id,
        metadata={"status": status},
    )
    return issue


def run_reconciliation() -> dict[str, Any]:
    """Deterministic reconciliation using posted entries and processed outbox facts."""
    from apps.l4.accounting import queries as accounting_queries

    issues_created = 0
    checked_events = 0
    event_specs = [
        ("payment.captured", "attempt_id", "payment.captured", "payment_not_posted"),
        ("settlement.recorded", "settlement_id", "settlement.recorded", "settlement_not_posted"),
        ("refund.completed", "refund_id", "refund.completed", "refund_not_posted"),
    ]
    event_totals: dict[str, int] = {}
    for event_type, id_key, source_type, issue_kind in event_specs:
        events = OutboxEvent.objects.filter(event_type=event_type, status=OutboxEvent.STATUS_PROCESSED)
        total = 0
        for event in events:
            if not isinstance(event.payload, dict):
                continue
            raw_id = event.payload.get(id_key)
            if not raw_id:
                continue
            checked_events += 1
            posted = JournalEntry.objects.filter(source_type=source_type, source_id=str(raw_id)).exists()
            if not posted:
                open_reconciliation_issue(
                    kind=issue_kind,
                    severity="high",
                    source_type=event_type,
                    source_id=str(raw_id),
                    description=f"Processed {event_type} event has no posted accounting entry.",
                    details={"event_id": str(event.event_id)},
                )
                issues_created += 1
                continue
            for amount_key in ("amount_rial", "gross_amount_rial"):
                raw_amount = event.payload.get(amount_key)
                if type(raw_amount) is int:
                    total += raw_amount
                    break
        if total:
            event_totals[source_type] = total
    # Verify posted entry totals equal processed source amounts.
    posted_totals = {
        "payment.captured": accounting_queries.posted_source_total("payment.captured", "debit"),
        "settlement.recorded": accounting_queries.posted_source_total("settlement.recorded", "credit"),
        "refund.completed": accounting_queries.posted_source_total("refund.completed", "debit"),
    }
    for source_type, event_total in event_totals.items():
        if posted_totals.get(source_type, 0) != event_total:
            open_reconciliation_issue(
                kind="source_mismatch",
                severity="high",
                source_type="total_crosscheck",
                source_id=source_type,
                description=(
                    f"Posted total for {source_type} ({posted_totals.get(source_type, 0)}) "
                    f"does not equal processed event total ({event_total})."
                ),
                details={
                    "event_total_rial": event_total,
                    "posted_total_rial": posted_totals.get(source_type, 0),
                },
            )
            issues_created += 1
    # Internal invariant: no duplicate source postings and no unbalanced entries.
    from django.db.models import Count

    dup_rows = (
        JournalEntry.objects.values("source_type", "source_id")
        .annotate(count=Count("id"))
        .filter(count__gt=1)
    )
    for dup_row in dup_rows:
        open_reconciliation_issue(
            kind="source_mismatch",
            severity="high",
            source_type="duplicate_source",
            source_id=f"{dup_row['source_type']}:{dup_row['source_id']}",
            description="Multiple journal entries reference the same source fact.",
            details={"count": int(dup_row["count"])},
        )
        issues_created += 1
    unbalanced = accounting_queries.unbalanced_entries()
    for unbal_row in unbalanced:
        open_reconciliation_issue(
            kind="unbalanced_entry",
            severity="high",
            source_type="journal_entry",
            source_id=str(unbal_row["entry_public_id"]),
            description="Journal entry debits do not equal credits.",
            details=dict(unbal_row),
        )
        issues_created += 1
    return {
        "checked_events": checked_events,
        "issues_created": issues_created,
        "open_issues": AccountingReconciliationIssue.objects.filter(
            status__in=["open", "investigating"]
        ).count(),
    }


def create_period_snapshot(
    *,
    actor: Any = None,
    period_start: Any,
    period_end: Any,
    label: str = "",
) -> PeriodSnapshot:
    from apps.l4.accounting import queries as accounting_queries

    actor_id = _actor(actor, CAP_POST) if actor is not None else None
    start = _date(period_start, "period_start")
    end = _date(period_end, "period_end")
    if end < start:
        raise ValidationError("period_end cannot be before period_start.")
    with transaction.atomic():
        if PeriodSnapshot.objects.filter(period_start=start, period_end=end).exists():
            raise ConflictError("A snapshot already exists for this period.")
        snapshot = PeriodSnapshot.objects.create(
            label=_clean(label, 120),
            period_start=start,
            period_end=end,
            trial_balance=accounting_queries.trial_balance(date_from=start, date_to=end),
            profit_and_loss=accounting_queries.profit_and_loss(date_from=start, date_to=end),
            cash_flow=accounting_queries.cash_flow(date_from=start, date_to=end),
            created_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="accounting.period_snapshot.created",
            target_type="PeriodSnapshot",
            target_id=snapshot.public_id,
            metadata={"period_start": str(start), "period_end": str(end)},
        )
    return snapshot


def create_alert_rule(
    *,
    actor: Any,
    code: str,
    name: str,
    metric: str,
    threshold_value: Any,
    enabled: bool = False,
) -> AlertRule:
    actor_id = _actor(actor, CAP_SETTINGS)
    clean_code = _clean(code, 64)
    if not clean_code:
        raise ValidationError("Alert rule code is required.")
    if metric not in {
        "open_reconciliation_issues",
        "high_severity_issues",
        "missing_cost_issues",
        "posted_entries",
    }:
        raise ValidationError("Invalid alert metric.")
    threshold = _money(threshold_value, "threshold_value", minimum=0)
    with transaction.atomic():
        if AlertRule.objects.filter(code=clean_code).exists():
            raise ConflictError("Alert rule code already exists.")
        rule = AlertRule.objects.create(
            code=clean_code,
            name=_clean(name, 200) or clean_code,
            metric=metric,
            threshold_value=threshold,
            enabled=bool(enabled),
            created_by=actor_id,
        )
        _audit(
            actor_id=actor_id,
            action="accounting.alert_rule.created",
            target_type="AlertRule",
            target_id=rule.public_id,
            metadata={"metric": metric, "threshold_value": threshold, "enabled": bool(enabled)},
        )
    return rule


def evaluate_alerts() -> dict[str, Any]:
    created = 0
    for rule in AlertRule.objects.filter(enabled=True):
        metric_value = _metric_value(rule.metric)
        if metric_value < rule.threshold_value:
            continue
        if Alert.objects.filter(rule=rule, status="open").exists():
            continue
        alert = Alert.objects.create(
            rule=rule,
            alert_type=rule.metric,
            severity="high"
            if rule.metric in {"open_reconciliation_issues", "high_severity_issues"}
            else "medium",
            message=f"{rule.name}: value {metric_value} reached threshold {rule.threshold_value}.",
            metadata={"metric": rule.metric, "value": metric_value, "threshold": rule.threshold_value},
        )
        _event(
            "accounting.alert_raised",
            aggregate_type="Alert",
            aggregate_id=alert.public_id,
            payload={
                "alert_id": str(alert.public_id),
                "alert_type": alert.alert_type,
                "severity": alert.severity,
            },
        )
        _audit(
            actor_id=None,
            actor_type="job",
            action="accounting.alert.raised",
            target_type="Alert",
            target_id=alert.public_id,
            metadata={"alert_type": alert.alert_type, "severity": alert.severity},
        )
        created += 1
    return {"created": created}


def _metric_value(metric: str) -> int:
    if metric == "open_reconciliation_issues":
        return AccountingReconciliationIssue.objects.filter(status__in=["open", "investigating"]).count()
    if metric == "high_severity_issues":
        return AccountingReconciliationIssue.objects.filter(
            status__in=["open", "investigating"], severity="high"
        ).count()
    if metric == "missing_cost_issues":
        return AccountingReconciliationIssue.objects.filter(
            status__in=["open", "investigating"], kind="missing_cost"
        ).count()
    if metric == "posted_entries":
        return JournalEntry.objects.count()
    return 0


def acknowledge_alert(*, actor: Any, alert_id: Any) -> Alert:
    actor_id = _actor(actor, CAP_EXPENSES)
    alert = Alert.objects.filter(public_id=_uuid(alert_id, "alert_id")).first()
    if alert is None:
        raise NotFoundError("Alert not found.")
    if alert.status != "open":
        raise ConflictError("Alert is not open.")
    alert.status = "acknowledged"
    alert.acknowledged_at = timezone.now()
    alert.acknowledged_by = actor_id
    alert.save(update_fields=["status", "acknowledged_at", "acknowledged_by"])
    _audit(
        actor_id=actor_id,
        action="accounting.alert.acknowledged",
        target_type="Alert",
        target_id=alert.public_id,
    )
    return alert
