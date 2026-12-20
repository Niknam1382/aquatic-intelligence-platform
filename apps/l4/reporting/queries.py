"""Deterministic, read-only data gathering for A7 reports.

Every function returns plain JSON-serializable data and never mutates state or
touches the private ledger database.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from django.db.models import Count, Sum
from django.utils import timezone

from apps.l2.breeding.models import BreedingCost
from apps.l2.breeding.models import MortalityRecord as BreedingMortality
from apps.l2.inventory import queries as inventory_queries
from apps.l2.inventory.models import StockMovement
from apps.l2.orders.models import Order
from apps.l2.payments.models import PaymentAttempt, PaymentSettlement
from apps.l3.support.models import DoaClaim, SupportTicket
from apps.l4.accounting import queries as accounting_queries
from apps.l4.accounting.models import Expense
from apps.l4.reporting.models import DashboardWidgetConfig, ReportSnapshot, SavedReport

MORTALITY_KINDS = ("mortality", "loss", "damage_to_loss")


def _day_bounds(date_from: date | None, date_to: date | None):
    start = None
    end = None
    if date_from is not None:
        start = timezone.make_aware(
            datetime.combine(date_from, datetime.min.time()), timezone.get_current_timezone()
        )
    if date_to is not None:
        end = timezone.make_aware(
            datetime.combine(date_to, datetime.max.time()), timezone.get_current_timezone()
        )
    return start, end


def _int(value: Any) -> int:
    return int(value or 0)


def sales_summary(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    qs = Order.objects.all()
    if date_from is not None:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(created_at__date__lte=date_to)
    agg = qs.aggregate(count=Count("id"), total=Sum("total_rial"))
    by_status = [
        {
            "financial_status": row["financial_status"],
            "order_count": _int(row["count"]),
            "total_rial": _int(row["total"]),
        }
        for row in qs.values("financial_status")
        .annotate(count=Count("id"), total=Sum("total_rial"))
        .order_by("financial_status")
    ]
    return {
        "order_count": _int(agg.get("count")),
        "order_total_rial": _int(agg.get("total")),
        "orders_by_financial_status": by_status,
        "note": "Order totals are order values, not recognised revenue (ODD-23 open).",
    }


def payments_verified(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    qs = PaymentAttempt.objects.filter(status="captured")
    if date_from is not None:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(created_at__date__lte=date_to)
    settlements = PaymentSettlement.objects.all()
    if date_from is not None:
        settlements = settlements.filter(settlement_date__gte=date_from)
    if date_to is not None:
        settlements = settlements.filter(settlement_date__lte=date_to)
    return {
        "captured_count": qs.count(),
        "captured_total_rial": _int(qs.aggregate(total=Sum("captured_amount_rial")).get("total")),
        "settlement_count": settlements.count(),
        "settlement_gross_rial": _int(settlements.aggregate(total=Sum("gross_amount_rial")).get("total")),
        "settlement_fee_rial": _int(settlements.aggregate(total=Sum("fee_amount_rial")).get("total")),
        "settlement_net_rial": _int(settlements.aggregate(total=Sum("net_amount_rial")).get("total")),
        "note": "Only verified payment and settlement facts are included.",
    }


def accounting_summary(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    tb = accounting_queries.trial_balance(date_from=date_from, date_to=date_to)
    pl = accounting_queries.profit_and_loss(date_from=date_from, date_to=date_to)
    cf = accounting_queries.cash_flow(date_from=date_from, date_to=date_to)
    inv = accounting_queries.inventory_ledger_balance()
    return {
        "trial_balance": {
            "total_debit_rial": tb["total_debit_rial"],
            "total_credit_rial": tb["total_credit_rial"],
            "balanced": tb["balanced"],
            "rows": tb["rows"],
        },
        "profit_and_loss": {
            "revenue_total_rial": pl["revenue_total_rial"],
            "expense_total_rial": pl["expense_total_rial"],
            "net_result_rial": pl["net_result_rial"],
            "revenue_recognition_policy": pl["revenue_recognition_policy"],
        },
        "cash_flow": {
            "total_inflow_rial": cf["total_inflow_rial"],
            "total_outflow_rial": cf["total_outflow_rial"],
            "net_cash_change_rial": cf["net_cash_change_rial"],
        },
        "inventory_ledger": {
            "ledger_balance_rial": inv["ledger_balance_rial"],
            "valuation_status": inv["valuation_status"],
        },
    }


def inventory_summary(
    date_from: date | None, date_to: date | None, *, include_accounting: bool
) -> dict[str, Any]:
    rows = []
    for row in inventory_queries.stock_overview():
        rows.append(
            {
                "product_id": str(row.get("product_id") or row.get("product_public_id") or ""),
                "sku": row.get("sku", ""),
                "on_hand": row.get("on_hand", row.get("physical", 0)),
                "available": row.get("available", 0),
                "reserved": row.get("reserved", 0),
                "committed": row.get("committed", 0),
            }
        )
    data: dict[str, Any] = {
        "stock_rows": rows,
        "product_count": len(rows),
        "valuation_status": "ODD-24 open: quantities only; no inventory valuation method is applied.",
    }
    if include_accounting:
        data["inventory_ledger"] = accounting_queries.inventory_ledger_balance()
    else:
        data["inventory_ledger"] = "Not included: requires accounting.view capability."
    return data


def breeding_costs(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    qs = BreedingCost.objects.all()
    if date_from is not None:
        qs = qs.filter(cost_date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(cost_date__lte=date_to)
    rows = []
    for category in sorted(set(qs.values_list("category", flat=True))):
        part = qs.filter(category=category)
        rows.append(
            {
                "category": category,
                "cost_count": part.count(),
                "amount_rial": _int(part.aggregate(total=Sum("amount_rial")).get("total")),
                "direct_or_shared": sorted(set(part.values_list("direct_or_shared", flat=True))),
            }
        )
    return {
        "cost_count": qs.count(),
        "cost_total_rial": _int(qs.aggregate(total=Sum("amount_rial")).get("total")),
        "rows": rows,
        "limitations": [
            "ODD-25 open: costs are reported as raw facts; no allocation basis is applied or inferred.",
            "Shared costs are never allocated without a recorded basis.",
        ],
    }


def mortality_wastage(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    qs = StockMovement.objects.filter(kind__in=MORTALITY_KINDS)
    if date_from is not None:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(created_at__date__lte=date_to)
    missing_cost = qs.filter(cost_total_rial__isnull=True, unit_cost_rial__isnull=True).count()
    rated = qs.filter(cost_total_rial__isnull=False)
    unrated_with_unit = qs.filter(cost_total_rial__isnull=True, unit_cost_rial__isnull=False)
    unit_derived = 0
    for movement in unrated_with_unit:
        unit_derived += _int(movement.unit_cost_rial) * _int(movement.quantity)
    breeding_qs = BreedingMortality.objects.all()
    if date_from is not None:
        breeding_qs = breeding_qs.filter(recorded_at__date__gte=date_from)
    if date_to is not None:
        breeding_qs = breeding_qs.filter(recorded_at__date__lte=date_to)
    return {
        "inventory_mortality_count": qs.count(),
        "inventory_quantity": _int(qs.aggregate(total=Sum("quantity")).get("total")),
        "recorded_cost_rial": _int(rated.aggregate(total=Sum("cost_total_rial")).get("total")) + unit_derived,
        "missing_cost_count": missing_cost,
        "breeding_mortality_count": breeding_qs.count(),
        "breeding_mortality_quantity": _int(breeding_qs.aggregate(total=Sum("quantity")).get("total")),
        "limitations": [
            "ODD-24/ODD-25 open: no valuation method is applied; only recorded cost facts are summed.",
            "Missing cost is reported as a count and triggers an accounting reconciliation issue.",
        ],
    }


def operating_expenses(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    qs = Expense.objects.all()
    if date_from is not None:
        qs = qs.filter(expense_date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(expense_date__lte=date_to)
    rows = []
    for category in sorted(set(qs.values_list("category", flat=True))):
        part = qs.filter(category=category)
        rows.append(
            {
                "category": category,
                "expense_count": part.count(),
                "amount_rial": _int(part.aggregate(total=Sum("amount_rial")).get("total")),
            }
        )
    return {
        "expense_count": qs.count(),
        "expense_total_rial": _int(qs.aggregate(total=Sum("amount_rial")).get("total")),
        "rows": rows,
    }


def reconciliation_status(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    summary = accounting_queries.reconciliation_summary()
    issues = accounting_queries.list_issues(status=None, limit=50)
    return {
        "open_total": summary["open_total"],
        "high_severity_open": summary["high_severity_open"],
        "missing_cost_open": summary["missing_cost_open"],
        "open_alerts": summary["open_alerts"],
        "policy_gates": summary["policy_gates"],
        "open_decisions": summary["open_decisions"],
        "recent_issues": [
            {
                "kind": issue.kind,
                "severity": issue.severity,
                "status": issue.status,
                "source_type": issue.source_type,
                "source_id": issue.source_id,
            }
            for issue in issues
        ],
    }


def support_summary(date_from: date | None, date_to: date | None) -> dict[str, Any]:
    claims = DoaClaim.objects.all()
    tickets = SupportTicket.objects.all()
    if date_from is not None:
        claims = claims.filter(created_at__date__gte=date_from)
        tickets = tickets.filter(created_at__date__gte=date_from)
    if date_to is not None:
        claims = claims.filter(created_at__date__lte=date_to)
        tickets = tickets.filter(created_at__date__lte=date_to)
    return {
        "ticket_count": tickets.count(),
        "tickets_by_status": [
            {"status": status, "count": tickets.filter(status=status).count()}
            for status in sorted(set(tickets.values_list("status", flat=True)))
        ],
        "doa_claim_count": claims.count(),
        "claims_by_status": [
            {"status": status, "count": claims.filter(status=status).count()}
            for status in sorted(set(claims.values_list("status", flat=True)))
        ],
        "note": "DOA counts are review status only; no compensation automation (ODD-03 open).",
    }


def list_saved_reports(*, owner_ref: uuid.UUID | None = None, shared: bool = False) -> list[SavedReport]:
    qs = SavedReport.objects.all()
    if owner_ref is not None:
        qs = qs.filter(owner_ref=owner_ref)
    if shared:
        qs = qs.filter(is_shared=True)
    return list(qs.order_by("name", "id"))


def get_saved_report(saved_id: Any) -> SavedReport | None:
    try:
        return SavedReport.objects.filter(public_id=uuid.UUID(str(saved_id))).first()
    except ValueError, TypeError:
        return None


def list_snapshots(*, limit: int = 50) -> list[ReportSnapshot]:
    return list(ReportSnapshot.objects.all().order_by("-created_at", "-id")[: max(1, min(limit, 200))])


def get_snapshot(snapshot_id: Any) -> ReportSnapshot | None:
    try:
        return ReportSnapshot.objects.filter(public_id=uuid.UUID(str(snapshot_id))).first()
    except ValueError, TypeError:
        return None


def list_widget_configs() -> list[DashboardWidgetConfig]:
    return list(DashboardWidgetConfig.objects.select_related("role").all())
