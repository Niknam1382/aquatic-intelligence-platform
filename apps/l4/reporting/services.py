"""Reporting services: capability-filtered deterministic reports, saved reports,
exports, scenarios, and dashboard widget configuration.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import can
from apps.l1.identity.models import Role
from apps.l4.reporting import exports, queries
from apps.l4.reporting.models import DashboardWidgetConfig, ReportSnapshot, SavedReport

REPORT_ACCESS: dict[str, tuple[str, ...]] = {
    "sales_summary": ("reporting.view", "orders.view"),
    "payments_verified": ("reporting.view", "payments.view"),
    "accounting_summary": ("reporting.view", "accounting.view"),
    "inventory_summary": ("reporting.view", "inventory.view"),
    "breeding_costs": ("reporting.view", "breeding.view"),
    "mortality_wastage": ("reporting.view", "inventory.view"),
    "operating_expenses": ("reporting.view", "accounting.view"),
    "reconciliation_status": ("reporting.view", "accounting.view"),
    "support_summary": ("reporting.view", "support.view"),
}

REPORT_LABELS: dict[str, str] = {
    "sales_summary": "Sales orders summary",
    "payments_verified": "Verified payments and settlements",
    "accounting_summary": "Accounting summary",
    "inventory_summary": "Inventory summary",
    "breeding_costs": "Breeding costs (raw facts)",
    "mortality_wastage": "Mortality and wastage",
    "operating_expenses": "Operating expenses",
    "reconciliation_status": "Reconciliation status",
    "support_summary": "Support and DOA summary",
}

WIDGET_CODES = tuple(REPORT_ACCESS.keys())
ALLOWED_FILTER_KEYS = frozenset({"date_from", "date_to"})
EXPORT_FORMATS = ("csv", "xlsx", "pdf")


def _actor_uuid(actor: Any) -> uuid.UUID:
    if actor is None or not getattr(actor, "is_authenticated", False):
        raise PermissionDeniedError("Authentication is required.")
    raw = getattr(actor, "public_id", None)
    if raw is None:
        raise PermissionDeniedError("Authentication is required.")
    return uuid.UUID(str(raw))


def _require_capabilities(actor: Any, capabilities: tuple[str, ...] | list[str]) -> None:
    _actor_uuid(actor)
    for capability in capabilities:
        if not can(actor, capability):
            raise PermissionDeniedError(f"Missing capability: {capability}")


def _parse_date(value: Any, *, field: str) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD).") from exc


def validate_filters(filters: Any) -> dict[str, str | None]:
    if filters is None:
        return {"date_from": None, "date_to": None}
    if not isinstance(filters, dict):
        raise ValidationError("Filters must be a JSON object.")
    unknown = set(filters.keys()) - ALLOWED_FILTER_KEYS
    if unknown:
        raise ValidationError(f"Unsupported report filter(s): {', '.join(sorted(unknown))}.")
    date_from = _parse_date(filters.get("date_from"), field="date_from")
    date_to = _parse_date(filters.get("date_to"), field="date_to")
    if date_from and date_to and date_from > date_to:
        raise ValidationError("date_from must not be after date_to.")
    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
    }


def required_capabilities(report_type: str) -> tuple[str, ...]:
    caps = REPORT_ACCESS.get(report_type)
    if caps is None:
        raise ValidationError("Unknown report type.")
    return caps


def can_access_report(actor: Any, report_type: str) -> bool:
    caps = REPORT_ACCESS.get(report_type)
    if caps is None or actor is None or not getattr(actor, "is_authenticated", False):
        return False
    return all(can(actor, capability) for capability in caps)


def accessible_report_types(actor: Any) -> list[str]:
    return [code for code in REPORT_ACCESS if can_access_report(actor, code)]


def build_report(actor: Any, report_type: str, filters: Any = None) -> dict[str, Any]:
    caps = required_capabilities(report_type)
    _require_capabilities(actor, caps)
    cleaned = validate_filters(filters)
    date_from = date.fromisoformat(cleaned["date_from"]) if cleaned["date_from"] else None
    date_to = date.fromisoformat(cleaned["date_to"]) if cleaned["date_to"] else None

    if report_type == "sales_summary":
        data = queries.sales_summary(date_from, date_to)
    elif report_type == "payments_verified":
        data = queries.payments_verified(date_from, date_to)
    elif report_type == "accounting_summary":
        data = queries.accounting_summary(date_from, date_to)
    elif report_type == "inventory_summary":
        data = queries.inventory_summary(date_from, date_to, include_accounting=can(actor, "accounting.view"))
    elif report_type == "breeding_costs":
        data = queries.breeding_costs(date_from, date_to)
    elif report_type == "mortality_wastage":
        data = queries.mortality_wastage(date_from, date_to)
    elif report_type == "operating_expenses":
        data = queries.operating_expenses(date_from, date_to)
    elif report_type == "reconciliation_status":
        data = queries.reconciliation_status(date_from, date_to)
    elif report_type == "support_summary":
        data = queries.support_summary(date_from, date_to)
    else:  # pragma: no cover - guarded by required_capabilities
        raise ValidationError("Unknown report type.")

    return {
        "report_type": report_type,
        "label": REPORT_LABELS.get(report_type, report_type),
        "generated_at": timezone.now().isoformat(),
        "currency_code": "IRR",
        "filters": cleaned,
        "data": data,
    }


def report_rows(report: dict[str, Any]) -> list[tuple[str, Any]]:
    rows: list[tuple[str, Any]] = []
    data = report.get("data", {})
    if not isinstance(data, dict):
        return [("data", data)]

    def walk(prefix: str, value: Any) -> None:
        if len(rows) >= 1000:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                walk(f"{prefix}.{key}" if prefix else str(key), item)
        elif isinstance(value, (list, tuple)):
            if not value:
                rows.append((prefix or "items", "(none)"))
                return
            for index, item in enumerate(value):
                walk(f"{prefix}[{index}]", item)
        else:
            rows.append((prefix or "value", value))

    walk("", data)
    return rows


def _audit(actor: Any, action: str, *, target_type: str, target_id: str, metadata: dict[str, Any]) -> None:
    audit_services.record(
        actor_type="user",
        actor_id=_actor_uuid(actor),
        action=action,
        target_type=target_type,
        target_public_id=target_id,
        module="reporting",
        source="web",
        metadata=metadata,
    )


def snapshot_report(actor: Any, report_type: str, filters: Any = None) -> ReportSnapshot:
    report = build_report(actor, report_type, filters)
    with transaction.atomic():
        snapshot = ReportSnapshot.objects.create(
            report_type=report_type,
            filters=report["filters"],
            result=report,
            generated_by=_actor_uuid(actor),
        )
        outbox.publish(
            "report.generated",
            aggregate_type="ReportSnapshot",
            aggregate_id=snapshot.public_id,
            payload={"report_snapshot_id": str(snapshot.public_id), "report_type": report_type},
        )
        _audit(
            actor,
            "reporting.snapshot.generated",
            target_type="ReportSnapshot",
            target_id=str(snapshot.public_id),
            metadata={"report_type": report_type, "filters": report["filters"]},
        )
    return snapshot


def create_saved_report(
    actor: Any,
    *,
    name: str,
    report_type: str,
    filters: Any = None,
    is_shared: bool = False,
) -> SavedReport:
    caps = required_capabilities(report_type)
    _require_capabilities(actor, caps)
    cleaned_name = (name or "").strip()
    if not cleaned_name:
        raise ValidationError("Saved report name is required.")
    if len(cleaned_name) > 120:
        raise ValidationError("Saved report name must be at most 120 characters.")
    if is_shared and not can(actor, "reporting.manage"):
        raise PermissionDeniedError("Missing capability: reporting.manage")
    cleaned = validate_filters(filters)
    owner_ref = _actor_uuid(actor)
    if SavedReport.objects.filter(owner_ref=owner_ref, name=cleaned_name).exists():
        raise ConflictError("A saved report with this name already exists.")
    try:
        with transaction.atomic():
            saved = SavedReport.objects.create(
                owner_ref=owner_ref,
                name=cleaned_name,
                report_type=report_type,
                filters=cleaned,
                is_shared=is_shared,
                created_by=owner_ref,
            )
            _audit(
                actor,
                "reporting.saved_report.created",
                target_type="SavedReport",
                target_id=str(saved.public_id),
                metadata={"report_type": report_type, "filters": cleaned, "is_shared": is_shared},
            )
    except Exception as exc:
        if SavedReport.objects.filter(owner_ref=owner_ref, name=cleaned_name).exists():
            raise ConflictError("A saved report with this name already exists.") from exc
        raise
    return saved


def update_saved_report(
    actor: Any,
    saved_id: Any,
    *,
    name: str | None = None,
    filters: Any = None,
    is_shared: bool | None = None,
) -> SavedReport:
    _require_capabilities(actor, ("reporting.view",))
    saved = queries.get_saved_report(saved_id)
    owner_ref = _actor_uuid(actor)
    if saved is None or saved.owner_ref != owner_ref:
        raise NotFoundError("Saved report was not found.")
    if name is not None:
        cleaned_name = name.strip()
        if not cleaned_name or len(cleaned_name) > 120:
            raise ValidationError("Saved report name must be 1-120 characters.")
        if SavedReport.objects.filter(owner_ref=owner_ref, name=cleaned_name).exclude(pk=saved.pk).exists():
            raise ConflictError("A saved report with this name already exists.")
        saved.name = cleaned_name
    if filters is not None:
        saved.filters = validate_filters(filters)
        required_capabilities(saved.report_type)
    if is_shared is not None:
        if is_shared and not can(actor, "reporting.manage"):
            raise PermissionDeniedError("Missing capability: reporting.manage")
        saved.is_shared = bool(is_shared)
    with transaction.atomic():
        saved.save()
        _audit(
            actor,
            "reporting.saved_report.updated",
            target_type="SavedReport",
            target_id=str(saved.public_id),
            metadata={"report_type": saved.report_type, "filters": saved.filters},
        )
    return saved


def delete_saved_report(actor: Any, saved_id: Any) -> None:
    _require_capabilities(actor, ("reporting.view",))
    saved = queries.get_saved_report(saved_id)
    owner_ref = _actor_uuid(actor)
    if saved is None or saved.owner_ref != owner_ref:
        raise NotFoundError("Saved report was not found.")
    with transaction.atomic():
        public_id = str(saved.public_id)
        saved.delete()
        _audit(
            actor,
            "reporting.saved_report.deleted",
            target_type="SavedReport",
            target_id=public_id,
            metadata={},
        )


def list_visible_saved_reports(actor: Any) -> list[SavedReport]:
    _require_capabilities(actor, ("reporting.view",))
    owner_ref = _actor_uuid(actor)
    own = queries.list_saved_reports(owner_ref=owner_ref)
    others = [s for s in queries.list_saved_reports(shared=True) if s.owner_ref != owner_ref]
    visible = [saved for saved in [*own, *others] if can_access_report(actor, saved.report_type)]
    return sorted(visible, key=lambda item: (item.name.lower(), str(item.public_id)))


def run_saved_report(actor: Any, saved_id: Any, *, save_snapshot: bool = False) -> dict[str, Any]:
    _require_capabilities(actor, ("reporting.view",))
    saved = queries.get_saved_report(saved_id)
    if saved is None:
        raise NotFoundError("Saved report was not found.")
    owner_ref = _actor_uuid(actor)
    if saved.owner_ref != owner_ref and not saved.is_shared:
        raise NotFoundError("Saved report was not found.")
    report = build_report(actor, saved.report_type, saved.filters)
    snapshot = None
    if save_snapshot:
        snapshot = snapshot_report(actor, saved.report_type, saved.filters)
    return {"saved": saved, "report": report, "snapshot": snapshot}


def export_report(actor: Any, report_type: str, filters: Any = None, fmt: str = "csv") -> dict[str, Any]:
    _require_capabilities(actor, ("reporting.view", "reporting.export"))
    clean_fmt = (fmt or "").strip().lower()
    if clean_fmt not in EXPORT_FORMATS:
        raise ValidationError("Unsupported export format. Use csv, xlsx, or pdf.")
    report = build_report(actor, report_type, filters)
    rows = report_rows(report)
    if clean_fmt == "csv":
        content = exports.export_csv([(str(k), "" if v is None else str(v)) for k, v in rows])
    elif clean_fmt == "xlsx":
        content = exports.export_xlsx(
            [(str(k), "" if v is None else str(v)) for k, v in rows], sheet_title=report_type
        )
    else:
        content = exports.export_pdf(
            [(str(k), "" if v is None else str(v)) for k, v in rows],
            title=f"AIP report: {report_type}",
        )
    filename = f"{report_type}-{timezone.now().strftime('%Y%m%dT%H%M%SZ')}.{clean_fmt}"
    _audit(
        actor,
        "reporting.export.generated",
        target_type="ReportExport",
        target_id=report_type,
        metadata={"report_type": report_type, "format": clean_fmt, "filters": report["filters"]},
    )
    return {
        "content": content,
        "content_type": exports.CONTENT_TYPES[clean_fmt],
        "filename": filename,
        "report": report,
    }


def scenario(
    actor: Any,
    *,
    base_report_type: str = "operating_expenses",
    change_percent: Any = "0",
    filters: Any = None,
) -> dict[str, Any]:
    _require_capabilities(actor, ("reporting.view",))
    if base_report_type not in {"sales_summary", "operating_expenses"}:
        raise ValidationError("Scenario base_report_type must be sales_summary or operating_expenses.")
    try:
        change = Decimal(str(change_percent))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError("change_percent must be a decimal number between -100 and 100.") from exc
    if not change.is_finite() or change < Decimal("-100") or change > Decimal("100"):
        raise ValidationError("change_percent must be between -100 and 100.")
    change = change.normalize()
    base = build_report(actor, base_report_type, filters)
    if base_report_type == "sales_summary":
        base_value = int(base["data"].get("order_total_rial", 0))
    else:
        base_value = int(base["data"].get("expense_total_rial", 0))
    delta = int(
        (Decimal(base_value) * change / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    projected = base_value + delta
    return {
        "base_report_type": base_report_type,
        "base_label": REPORT_LABELS[base_report_type],
        "filters": base["filters"],
        "change_percent": str(change),
        "base_value_rial": base_value,
        "projected_delta_rial": delta,
        "projected_value_rial": projected,
        "currency_code": "IRR",
        "method": (
            "Deterministic linear percentage applied to an existing report total; "
            "integer Rial rounding half up."
        ),
        "assumptions": [
            "Only data already present in the base report is used.",
            "No new data, external inputs, machine learning, or forecasts are used.",
            "Result is a scenario, not a financial forecast or guarantee.",
        ],
        "limitations": [
            "ODD-23/ODD-24/ODD-25 remain open: base totals are order values or "
            "recorded expenses, not recognised revenue or valuation.",
        ],
    }


def _actor_role_codes(actor: Any) -> list[str]:
    try:
        return sorted(actor.role_memberships.values_list("role__code", flat=True))
    except Exception:
        return []


def dashboard(actor: Any, filters: Any = None) -> dict[str, Any]:
    _require_capabilities(actor, ("reporting.view",))
    cleaned = validate_filters(filters)
    role_codes = _actor_role_codes(actor)
    configs = list(DashboardWidgetConfig.objects.filter(role__code__in=role_codes)) if role_codes else []
    widgets = []
    for report_type in accessible_report_types(actor):
        matching = [cfg for cfg in configs if cfg.widget_code == report_type]
        if matching and not any(cfg.enabled for cfg in matching):
            continue
        widgets.append(
            {
                "widget_code": report_type,
                "label": REPORT_LABELS[report_type],
                "report": build_report(actor, report_type, cleaned),
            }
        )
    return {
        "widgets": widgets,
        "role_codes": role_codes,
        "available_report_types": accessible_report_types(actor),
    }


def list_widget_configs(actor: Any) -> list[DashboardWidgetConfig]:
    _require_capabilities(actor, ("reporting.manage",))
    return queries.list_widget_configs()


def set_widget_config(
    actor: Any,
    *,
    role_code: str,
    widget_code: str,
    enabled: bool,
    position: int = 0,
) -> DashboardWidgetConfig:
    _require_capabilities(actor, ("reporting.manage",))
    if widget_code not in WIDGET_CODES:
        raise ValidationError("Unknown widget code.")
    role = Role.objects.filter(code=(role_code or "").strip()).first()
    if role is None:
        raise NotFoundError("Role was not found.")
    if isinstance(position, bool) or not isinstance(position, int) or position < 0:
        raise ValidationError("position must be a non-negative integer.")
    with transaction.atomic():
        config, _ = DashboardWidgetConfig.objects.update_or_create(
            role=role,
            widget_code=widget_code,
            defaults={"enabled": bool(enabled), "position": position},
        )
        _audit(
            actor,
            "reporting.widget.configured",
            target_type="DashboardWidgetConfig",
            target_id=str(config.id),
            metadata={"role_code": role.code, "widget_code": widget_code, "enabled": bool(enabled)},
        )
    return config


def list_snapshots(actor: Any) -> list[ReportSnapshot]:
    _require_capabilities(actor, ("reporting.view",))
    return queries.list_snapshots()
