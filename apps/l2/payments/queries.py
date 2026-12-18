"""Safe payment status queries for customer and staff views (no provider secrets)."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l2.payments.models import (
    ATTEMPT_REDIRECTED,
    ATTEMPT_UNRESOLVED,
    INTENT_CAPTURED,
    PaymentAttempt,
    PaymentIntent,
    PaymentReconciliationIssue,
    PaymentSettlement,
)


def _uuid_or_none(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def status_for_order(order_ref: Any) -> dict[str, Any]:
    order_uuid = _uuid_or_none(order_ref)
    if order_uuid is None:
        return {"intent": None, "attempts": [], "can_initiate": False, "unresolved": False}
    intent = PaymentIntent.objects.filter(order_ref=order_uuid).first()
    if intent is None:
        return {"intent": None, "attempts": [], "can_initiate": False, "unresolved": False}
    attempts = list(PaymentAttempt.objects.filter(intent=intent).order_by("attempt_no", "id"))
    unresolved = [a for a in attempts if a.status in ATTEMPT_UNRESOLVED]
    latest = attempts[-1] if attempts else None
    can_initiate = (
        intent.status in {"created", "initiation_pending", "failed", "expired"}
        and not unresolved
        and intent.status != INTENT_CAPTURED
    )
    resume_url = ""
    if latest is not None and latest.status == ATTEMPT_REDIRECTED:
        resume_url = str(latest.raw_metadata.get("redirect_url") or "")
    return {
        "intent": {
            "public_id": intent.public_id,
            "status": intent.status,
            "amount_rial": intent.amount_rial,
            "currency_code": intent.currency_code,
            "provider_code": intent.provider_code,
            "captured_at": intent.captured_at,
        },
        "attempts": [
            {
                "public_id": a.public_id,
                "attempt_no": a.attempt_no,
                "status": a.status,
                "provider_code": a.provider_code,
                "amount_rial": a.amount_rial,
                "ref_id": a.ref_id,
                "resolution_reason": a.resolution_reason,
                "created_at": a.created_at,
                "resolved_at": a.resolved_at,
            }
            for a in attempts
        ],
        "unresolved": bool(unresolved),
        "can_initiate": can_initiate,
        "latest_attempt": latest,
        "resume_url": resume_url,
    }


def settlement_exists(provider_code: str, settlement_reference: str) -> bool:
    return PaymentSettlement.objects.filter(
        provider_code=provider_code, settlement_reference=settlement_reference
    ).exists()


def open_issues_for_order(order_ref: Any) -> list[PaymentReconciliationIssue]:
    order_uuid = _uuid_or_none(order_ref)
    if order_uuid is None:
        return []
    return list(
        PaymentReconciliationIssue.objects.filter(
            intent__order_ref=order_uuid, status="open"
        ).order_by("-opened_at")
    )


def attempts_for_order(order_ref: Any) -> list[PaymentAttempt]:
    order_uuid = _uuid_or_none(order_ref)
    if order_uuid is None:
        return []
    return list(
        PaymentAttempt.objects.filter(intent__order_ref=order_uuid)
        .select_related("intent")
        .order_by("attempt_no", "id")
    )
