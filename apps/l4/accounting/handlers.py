"""Accounting outbox consumers.

Posts deterministic entries from verified business facts only. Never creates
fake revenue recognition, fees, refunds, tax, valuation, or allocation.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.jobs.errors import PayloadValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l0.jobs.registry import register_handler
from apps.l4.accounting import services


def _int(payload: dict[str, Any], key: str, *, minimum: int = 0) -> int:
    value = payload.get(key)
    if type(value) is not int or value < minimum:
        raise PayloadValidationError(f"{key} must be an integer >= {minimum}")
    return value


def _uuid(payload: dict[str, Any], key: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(payload.get(key)))
    except (ValueError, TypeError) as exc:
        raise PayloadValidationError(f"{key} must be a UUID") from exc


def _optional_uuid(payload: dict[str, Any], key: str) -> uuid.UUID | None:
    raw = payload.get(key)
    if raw in (None, ""):
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError) as exc:
        raise PayloadValidationError(f"{key} must be a UUID") from exc


def _receipt(event: OutboxEvent, *, note: str, extra: dict[str, Any] | None = None) -> None:
    metadata: dict[str, Any] = {"event_type": event.event_type, "note": note}
    if extra:
        metadata.update(extra)
    audit_services.record(
        actor_type="job",
        action="accounting.event.recorded",
        target_type="OutboxEvent",
        target_public_id=str(event.event_id),
        module="accounting",
        source="worker",
        metadata=metadata,
    )


def handle_payment_captured(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    attempt_id = _uuid(payload, "attempt_id")
    amount = _int(payload, "amount_rial", minimum=1)
    if payload.get("currency_code", "IRR") != "IRR":
        raise PayloadValidationError("Only IRR capture events are supported (ODD-26).")
    services._post_entry_internal(
        source_type="payment.captured",
        source_id=str(attempt_id),
        external_key=f"payment.captured:{attempt_id}",
        accounting_date=timezone.localtime(event.occurred_at).date(),
        memo="Verified payment capture (clearing vs customer advances; ODD-23 open)",
        lines=[
            {"account_code": services.ACCOUNT_CLEARING, "debit": amount},
            {"account_code": services.ACCOUNT_ADVANCES, "credit": amount},
        ],
        actor_id=None,
    )


def handle_payment_fee_recorded(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    attempt_id = _uuid(payload, "attempt_id")
    fee_ref = str(payload.get("fee_ref") or "").strip()
    if not fee_ref:
        raise PayloadValidationError("fee_ref is required")
    amount_key = "fee_amount_rial" if "fee_amount_rial" in payload else "amount_rial"
    amount = _int(payload, amount_key, minimum=1)
    services._post_entry_internal(
        source_type="payment.fee_recorded",
        source_id=str(attempt_id),
        external_key=f"payment.fee_recorded:{attempt_id}:{fee_ref}",
        accounting_date=timezone.localtime(event.occurred_at).date(),
        memo="Gateway fee from recorded fee fact",
        lines=[
            {"account_code": services.ACCOUNT_GATEWAY_FEES, "debit": amount},
            {"account_code": services.ACCOUNT_CLEARING, "credit": amount},
        ],
        actor_id=None,
    )


def handle_refund_completed(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    refund_id = _uuid(payload, "refund_id")
    amount = _int(payload, "amount_rial", minimum=1)
    services._post_entry_internal(
        source_type="refund.completed",
        source_id=str(refund_id),
        external_key=f"refund.completed:{refund_id}",
        accounting_date=timezone.localtime(event.occurred_at).date(),
        memo="Verified refund completion (advance reversal; ODD-23 open)",
        lines=[
            {"account_code": services.ACCOUNT_ADVANCES, "debit": amount},
            {"account_code": services.ACCOUNT_CLEARING, "credit": amount},
        ],
        actor_id=None,
    )


def handle_settlement_recorded(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    settlement_id = _uuid(payload, "settlement_id")
    gross = _int(payload, "gross_amount_rial", minimum=1)
    fee = _int(payload, "fee_amount_rial", minimum=0)
    net = _int(payload, "net_amount_rial", minimum=0)
    if net + fee != gross:
        services.open_reconciliation_issue(
            kind="source_mismatch",
            severity="high",
            source_type="settlement.recorded",
            source_id=str(settlement_id),
            description="Settlement gross does not equal net plus fee; posting withheld.",
            details={"gross_rial": gross, "fee_rial": fee, "net_rial": net},
        )
        _receipt(
            event,
            note="settlement arithmetic mismatch; issue opened",
            extra={"settlement_id": str(settlement_id)},
        )
        return
    lines = [{"account_code": services.ACCOUNT_CASH, "debit": net}]
    if fee > 0:
        lines.append({"account_code": services.ACCOUNT_GATEWAY_FEES, "debit": fee})
    lines.append({"account_code": services.ACCOUNT_CLEARING, "credit": gross})
    services._post_entry_internal(
        source_type="settlement.recorded",
        source_id=str(settlement_id),
        external_key=f"settlement.recorded:{settlement_id}",
        accounting_date=timezone.localtime(event.occurred_at).date(),
        memo="Provider settlement: cash/bank + fees vs gateway clearing",
        lines=lines,
        actor_id=None,
    )


def handle_inventory_mortality(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    movement_id = _uuid(payload, "movement_id")
    quantity = _int(payload, "quantity", minimum=1)
    product_ref = _optional_uuid(payload, "inventory_item_id")
    batch_ref = _optional_uuid(payload, "batch_ref")
    unit_cost = payload.get("unit_cost_rial")
    cost_total = payload.get("cost_total_rial")
    cost_source = str(payload.get("cost_source") or "").strip()
    if type(unit_cost) is not int or unit_cost < 0:
        unit_cost = None
    if type(cost_total) is not int or cost_total < 0:
        cost_total = None
    cost: int | None = None
    if cost_total is not None:
        cost = cost_total
    elif unit_cost is not None:
        cost = unit_cost * quantity
    if cost is None or cost_source in {"", "unknown"}:
        services.open_reconciliation_issue(
            kind="missing_cost",
            severity="high",
            source_type="inventory.movement",
            source_id=str(movement_id),
            description="Mortality recorded without valid cost evidence; wastage posting withheld.",
            details={
                "movement_id": str(movement_id),
                "quantity": quantity,
                "cost_source": cost_source or "missing",
            },
        )
        _receipt(event, note="mortality missing cost; issue opened", extra={"movement_id": str(movement_id)})
        return
    if cost <= 0:
        _receipt(
            event, note="mortality zero cost; no value movement", extra={"movement_id": str(movement_id)}
        )
        return
    services._post_entry_internal(
        source_type="inventory.mortality_recorded",
        source_id=str(movement_id),
        external_key=f"inventory.mortality_recorded:{movement_id}",
        accounting_date=timezone.localtime(event.occurred_at).date(),
        memo="Mortality/wastage at recorded cost",
        lines=[
            {
                "account_code": services.ACCOUNT_MORTALITY,
                "debit": cost,
                "batch_ref": batch_ref,
                "product_ref": product_ref,
            },
            {
                "account_code": services.ACCOUNT_INVENTORY_LIVE,
                "credit": cost,
                "batch_ref": batch_ref,
                "product_ref": product_ref,
            },
        ],
        actor_id=None,
    )


def handle_breeding_cost_recorded(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    cost_id = _uuid(payload, "cost_id")
    _int(payload, "amount_rial", minimum=1)
    _receipt(
        event,
        note="breeding cost fact preserved; posting and allocation disabled (ODD-25 open)",
        extra={"cost_id": str(cost_id)},
    )


def handle_doa_claim_decided(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    claim_id = _uuid(payload, "claim_id")
    if payload.get("compensation_applied"):
        raise PayloadValidationError("DOA compensation automation is disabled (ODD-03 open)")
    _receipt(
        event,
        note="DOA claim review recorded; no compensation or financial posting (ODD-03/ODD-23 open)",
        extra={"claim_id": str(claim_id)},
    )


def handle_order_paid(event: OutboxEvent) -> None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    order_id = _uuid(payload, "order_id")
    _receipt(
        event,
        note="order receipt already posted from payment.captured; no duplicate posting",
        extra={"order_id": str(order_id)},
    )


def handle_delivery_event(event: OutboxEvent) -> None:
    _receipt(event, note="delivery/completion received; revenue recognition disabled (ODD-23 open)")


def register() -> None:
    mappings = {
        "payment.captured": handle_payment_captured,
        "payment.fee_recorded": handle_payment_fee_recorded,
        "refund.completed": handle_refund_completed,
        "settlement.recorded": handle_settlement_recorded,
        "inventory.mortality_recorded": handle_inventory_mortality,
        "breeding.cost_recorded": handle_breeding_cost_recorded,
        "doa.claim.decided": handle_doa_claim_decided,
        "order.paid": handle_order_paid,
        "shipment.delivered": handle_delivery_event,
        "order.completed": handle_delivery_event,
    }
    for event_type, func in mappings.items():
        register_handler(
            event_type,
            func,
            name=f"accounting.handlers.{event_type}",
            replace=True,
        )
