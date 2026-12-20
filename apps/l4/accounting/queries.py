"""Deterministic accounting read queries and financial reports (integer Rial)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from django.conf import settings
from django.db.models import Sum

from apps.l4.accounting.models import (
    Account,
    AccountingReconciliationIssue,
    Alert,
    AlertRule,
    Expense,
    JournalEntry,
    JournalLine,
    PeriodSnapshot,
    SupplierInvoice,
)

CASH_ACCOUNT_CODES = ("1000", "1010")
INVENTORY_ACCOUNT_CODES = ("1100", "1110", "1120")


def _as_uuid(value: Any) -> uuid.UUID:
    return uuid.UUID(str(value))


def _line_totals(*, date_from: date | None = None, date_to: date | None = None):
    qs = JournalLine.objects.select_related("entry", "account").all()
    if date_from is not None:
        qs = qs.filter(entry__accounting_date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(entry__accounting_date__lte=date_to)
    return qs


def trial_balance(*, date_from: Any = None, date_to: Any = None) -> dict[str, Any]:
    qs = _line_totals(date_from=date_from, date_to=date_to)
    rows = list(
        qs.values("account__code", "account__name", "account__account_type")
        .annotate(debit=Sum("debit_amount_rial"), credit=Sum("credit_amount_rial"))
        .order_by("account__code")
    )
    result_rows = []
    total_debit = 0
    total_credit = 0
    for row in rows:
        debit = int(row["debit"] or 0)
        credit = int(row["credit"] or 0)
        total_debit += debit
        total_credit += credit
        result_rows.append(
            {
                "account_code": row["account__code"],
                "account_name": row["account__name"],
                "account_type": row["account__account_type"],
                "debit_rial": debit,
                "credit_rial": credit,
                "balance_rial": debit - credit,
            }
        )
    return {
        "date_from": str(date_from) if date_from else None,
        "date_to": str(date_to) if date_to else None,
        "currency_code": "IRR",
        "rows": result_rows,
        "total_debit_rial": total_debit,
        "total_credit_rial": total_credit,
        "balanced": total_debit == total_credit,
    }


def profit_and_loss(*, date_from: Any = None, date_to: Any = None) -> dict[str, Any]:
    tb = trial_balance(date_from=date_from, date_to=date_to)
    revenue_rows = []
    expense_rows = []
    revenue_total = 0
    expense_total = 0
    for row in tb["rows"]:
        if row["account_type"] == "revenue":
            amount = row["credit_rial"] - row["debit_rial"]
            revenue_rows.append(
                {
                    "account_code": row["account_code"],
                    "account_name": row["account_name"],
                    "amount_rial": amount,
                }
            )
            revenue_total += amount
        elif row["account_type"] == "expense":
            amount = row["debit_rial"] - row["credit_rial"]
            expense_rows.append(
                {
                    "account_code": row["account_code"],
                    "account_name": row["account_name"],
                    "amount_rial": amount,
                }
            )
            expense_total += amount
    policy = getattr(settings, "AIP_ACCOUNTING_REVENUE_POLICY", "") or ""
    return {
        "date_from": str(date_from) if date_from else None,
        "date_to": str(date_to) if date_to else None,
        "currency_code": "IRR",
        "revenue": revenue_rows,
        "expenses": expense_rows,
        "revenue_total_rial": revenue_total,
        "expense_total_rial": expense_total,
        "net_result_rial": revenue_total - expense_total,
        "revenue_recognition_policy": policy or "unset (ODD-23 open; revenue recognition disabled)",
        "limitations": [
            "ODD-23 open: captures post to clearing vs customer advances, not revenue.",
            "ODD-04 open: no tax postings or tax rates are applied.",
            "ODD-24/ODD-25 open: no inventory valuation or cost allocation is applied.",
        ],
    }


def cash_flow(*, date_from: Any = None, date_to: Any = None) -> dict[str, Any]:
    qs = _line_totals(date_from=date_from, date_to=date_to).filter(account__code__in=CASH_ACCOUNT_CODES)
    rows = list(
        qs.values("account__code", "account__name")
        .annotate(inflow=Sum("debit_amount_rial"), outflow=Sum("credit_amount_rial"))
        .order_by("account__code")
    )
    result_rows = []
    total_in = 0
    total_out = 0
    for row in rows:
        inflow = int(row["inflow"] or 0)
        outflow = int(row["outflow"] or 0)
        total_in += inflow
        total_out += outflow
        result_rows.append(
            {
                "account_code": row["account__code"],
                "account_name": row["account__name"],
                "inflow_rial": inflow,
                "outflow_rial": outflow,
                "net_rial": inflow - outflow,
            }
        )
    return {
        "date_from": str(date_from) if date_from else None,
        "date_to": str(date_to) if date_to else None,
        "currency_code": "IRR",
        "accounts": result_rows,
        "total_inflow_rial": total_in,
        "total_outflow_rial": total_out,
        "net_cash_change_rial": total_in - total_out,
        "method": "Deterministic ledger movement over cash and payment clearing accounts.",
    }


def posted_source_total(source_type: str, side: str) -> int:
    field = "debit_amount_rial" if side == "debit" else "credit_amount_rial"
    total = (
        JournalLine.objects.filter(entry__source_type=source_type).aggregate(total=Sum(field)).get("total")
        or 0
    )
    return int(total)


def unbalanced_entries() -> list[dict[str, Any]]:
    rows = list(
        JournalLine.objects.values("entry__public_id", "entry__entry_no").annotate(
            debit=Sum("debit_amount_rial"), credit=Sum("credit_amount_rial")
        )
    )
    return [
        {
            "entry_public_id": str(row["entry__public_id"]),
            "entry_no": row["entry__entry_no"],
            "debit_rial": int(row["debit"] or 0),
            "credit_rial": int(row["credit"] or 0),
        }
        for row in rows
        if int(row["debit"] or 0) != int(row["credit"] or 0)
    ]


def list_accounts(*, active_only: bool = False) -> list[Account]:
    qs = Account.objects.select_related("parent").all()
    if active_only:
        qs = qs.filter(is_active=True)
    return list(qs.order_by("code"))


def get_account(account_id: Any) -> Account | None:
    try:
        return Account.objects.select_related("parent").filter(public_id=_as_uuid(account_id)).first()
    except ValueError, TypeError:
        return None


def list_entries(*, limit: int = 100, source_type: str | None = None) -> list[JournalEntry]:
    qs = JournalEntry.objects.all()
    if source_type:
        qs = qs.filter(source_type=source_type)
    return list(qs.order_by("-accounting_date", "-id")[: max(1, min(limit, 300))])


def get_entry(entry_id: Any) -> JournalEntry | None:
    try:
        return (
            JournalEntry.objects.select_related("reverses_entry")
            .prefetch_related("lines__account")
            .filter(public_id=_as_uuid(entry_id))
            .first()
        )
    except ValueError, TypeError:
        return None


def list_issues(*, status: str | None = None, limit: int = 200) -> list[AccountingReconciliationIssue]:
    qs = AccountingReconciliationIssue.objects.all()
    if status:
        qs = qs.filter(status=status)
    return list(qs.order_by("-created_at", "-id")[: max(1, min(limit, 500))])


def list_expenses(*, limit: int = 200) -> list[Expense]:
    return list(Expense.objects.all().order_by("-expense_date", "-id")[: max(1, min(limit, 500))])


def list_invoices(*, limit: int = 200) -> list[SupplierInvoice]:
    return list(SupplierInvoice.objects.all().order_by("-invoice_date", "-id")[: max(1, min(limit, 500))])


def list_snapshots(*, limit: int = 100) -> list[PeriodSnapshot]:
    return list(PeriodSnapshot.objects.all().order_by("-period_end", "-id")[: max(1, min(limit, 200))])


def list_alerts(*, limit: int = 100) -> list[Alert]:
    return list(
        Alert.objects.select_related("rule").all().order_by("-created_at", "-id")[: max(1, min(limit, 200))]
    )


def list_alert_rules() -> list[AlertRule]:
    return list(AlertRule.objects.all().order_by("code"))


def inventory_ledger_balance() -> dict[str, Any]:
    qs = JournalLine.objects.filter(account__code__in=INVENTORY_ACCOUNT_CODES)
    rows = list(
        qs.values("account__code", "account__name")
        .annotate(debit=Sum("debit_amount_rial"), credit=Sum("credit_amount_rial"))
        .order_by("account__code")
    )
    result_rows = []
    total = 0
    for row in rows:
        balance = int(row["debit"] or 0) - int(row["credit"] or 0)
        total += balance
        result_rows.append(
            {
                "account_code": row["account__code"],
                "account_name": row["account__name"],
                "balance_rial": balance,
            }
        )
    return {
        "currency_code": "IRR",
        "accounts": result_rows,
        "ledger_balance_rial": total,
        "valuation_status": (
            "ODD-24 open: ledger balance only; no FIFO/weighted-average/"
            "specific-identification method is applied."
        ),
    }


def batch_profitability(batch_ref: Any) -> dict[str, Any]:
    batch_uuid = _as_uuid(batch_ref)
    qs = JournalLine.objects.filter(batch_ref=batch_uuid)
    rows = list(
        qs.values("account__code", "account__name", "account__account_type")
        .annotate(debit=Sum("debit_amount_rial"), credit=Sum("credit_amount_rial"))
        .order_by("account__code")
    )
    return {
        "batch_ref": str(batch_uuid),
        "currency_code": "IRR",
        "rows": [
            {
                "account_code": row["account__code"],
                "account_name": row["account__name"],
                "account_type": row["account__account_type"],
                "debit_rial": int(row["debit"] or 0),
                "credit_rial": int(row["credit"] or 0),
            }
            for row in rows
        ],
        "status": "partial",
        "limitations": [
            "ODD-23 open: revenue recognition disabled; captures are not revenue.",
            "ODD-24/ODD-25 open: no valuation method or cost allocation is applied.",
            "Only posted journal lines with a batch reference are included.",
        ],
    }


def reconciliation_summary() -> dict[str, Any]:
    issues = AccountingReconciliationIssue.objects.all()
    open_issues = issues.filter(status__in=["open", "investigating"])
    by_kind: dict[str, int] = {}
    for row in open_issues.values("kind").annotate(n=Sum("id")).order_by():
        by_kind[row["kind"]] = open_issues.filter(kind=row["kind"]).count()
    return {
        "open_total": open_issues.count(),
        "high_severity_open": open_issues.filter(severity="high").count(),
        "missing_cost_open": open_issues.filter(kind="missing_cost").count(),
        "by_kind": by_kind,
        "open_alerts": Alert.objects.filter(status="open").count(),
        "policy_gates": {
            "revenue_recognition_policy": getattr(settings, "AIP_ACCOUNTING_REVENUE_POLICY", "") or "unset",
            "ap_posting_enabled": bool(getattr(settings, "AIP_ACCOUNTING_AP_POSTING_ENABLED", False)),
            "archive_enabled": bool(getattr(settings, "AIP_ACCOUNTING_ARCHIVE_ENABLED", False)),
        },
        "open_decisions": ["ODD-03", "ODD-04", "ODD-11", "ODD-23", "ODD-24", "ODD-25", "ODD-26"],
    }


def dashboard_summary() -> dict[str, Any]:
    return {
        "trial_balance": trial_balance(),
        "profit_and_loss": profit_and_loss(),
        "cash_flow": cash_flow(),
        "reconciliation": reconciliation_summary(),
        "inventory_ledger": inventory_ledger_balance(),
        "entry_count": JournalEntry.objects.count(),
    }
