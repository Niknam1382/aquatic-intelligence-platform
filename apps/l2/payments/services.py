"""Payment orchestration services (ADR-011, A0.5).

Single-owner rules:
- payments.services.initiate is the only creator/claimer of PaymentAttempt.
- Checkout creates Order and PaymentIntent only.
- External provider calls run outside every transaction and row lock.
- Step 3a records the verified capture fact, marks the order financially paid,
  sets the inventory capture hold, and commits independently of stock.
- Step 3b commits inventory separately; a stock shortfall leaves the payment
  captured and the order financially paid with stock_status =
  needs_stock_resolution.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    UnavailableError,
    ValidationError,
)
from apps.l0.core.money import parse_integer
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import require_capability
from apps.l2.inventory import queries as inventory_queries
from apps.l2.inventory import services as inventory_services
from apps.l2.orders import queries as order_queries
from apps.l2.orders import services as order_services
from apps.l2.payments import gateways
from apps.l2.payments.gateways import (
    GatewayError,
    PaymentInitiation,
    VerificationResult,
)
from apps.l2.payments.models import (
    ATTEMPT_AMOUNT_MISMATCH,
    ATTEMPT_CAPTURED,
    ATTEMPT_FAILED,
    ATTEMPT_INITIATED,
    ATTEMPT_REDIRECTED,
    ATTEMPT_TERMINAL,
    ATTEMPT_UNKNOWN,
    ATTEMPT_UNRESOLVED,
    ATTEMPT_VERIFICATION_PENDING,
    INTENT_AWAITING_PAYMENT,
    INTENT_CANCELLED,
    INTENT_CAPTURED,
    INTENT_CREATED,
    INTENT_FAILED,
    INTENT_INITIATION_PENDING,
    INTENT_UNRESOLVED,
    INTENT_VERIFICATION_PENDING,
    PaymentAttempt,
    PaymentIntent,
    PaymentProvider,
    PaymentReconciliationIssue,
    PaymentSettlement,
    ProviderCallbackLog,
)

CLAIM_TTL = timedelta(minutes=2)
UNRESOLVED = list(ATTEMPT_UNRESOLVED)
TERMINAL = list(ATTEMPT_TERMINAL)


@dataclass
class InitiationResult:
    intent: PaymentIntent
    attempt: PaymentAttempt | None
    created: bool
    blocked: bool = False
    provider_call_made: bool = False
    redirect_url: str = ""


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _request_key(value: Any) -> str:
    text = str(value) if isinstance(value, uuid.UUID) else str(value or "").strip()
    if not text or len(text) > 96:
        raise ValidationError("request_id must be a non-empty identifier up to 96 characters.")
    return text


def _staff_actor(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _audit(
    *,
    action: str,
    actor_id: uuid.UUID | None = None,
    target_type: str,
    target_public_id: Any,
    reason: str = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_id,
        actor_type="user" if actor_id else "system",
        target_type=target_type,
        target_public_id=str(target_public_id),
        module="payments",
        source="web" if actor_id else "system",
        reason=reason,
        metadata=metadata or {},
    )


def _log_callback(
    provider_code: str,
    outcome: str,
    *,
    attempt: PaymentAttempt | None = None,
    reason: str = "",
) -> None:
    ProviderCallbackLog.objects.create(
        provider_code=provider_code[:32],
        correlated_attempt=attempt,
        outcome=outcome[:32],
        reason=reason[:255],
    )


def select_provider(preferred_code: str | None = None) -> PaymentProvider:
    queryset = PaymentProvider.objects.filter(enabled=True, currency_code="IRR")
    if preferred_code:
        provider = queryset.filter(code=preferred_code).first()
    else:
        provider = queryset.order_by("priority", "code").first()
    if provider is None:
        raise UnavailableError("No payment provider is enabled.")
    return provider


def create_intent(
    *,
    order_ref: Any,
    amount_rial: Any,
    idempotency_key: str,
    currency_code: str = "IRR",
    provider_code: str | None = None,
) -> PaymentIntent:
    """Create the one PaymentIntent for an order (called by checkout). No attempt is created."""
    order_uuid = _uuid(order_ref, "order_ref")
    if currency_code != "IRR":
        raise ValidationError("Only IRR is supported as the payment currency.")
    try:
        amount = parse_integer(amount_rial, "amount_rial", minimum=1)
    except ValueError as exc:
        raise ValidationError("amount_rial must be a positive integer Rial amount.") from exc
    key = (idempotency_key or "").strip()
    if not key or len(key) > 96:
        raise ValidationError("A stable idempotency key is required for the payment intent.")
    with transaction.atomic():
        order_data = order_queries.order_amount(order_uuid)
        if order_data is None:
            raise NotFoundError("Order not found.")
        if order_data["total_rial"] != amount:
            raise ValidationError("PaymentIntent amount must match the order payable total.")
        if order_data["currency_code"] != "IRR":
            raise ValidationError("Order currency must be IRR.")
        existing = PaymentIntent.objects.select_for_update().filter(order_ref=order_uuid).first()
        if existing is not None:
            if existing.idempotency_key == key and existing.amount_rial == amount:
                return existing
            raise ConflictError("An active PaymentIntent already exists for this order.")
        provider = select_provider(provider_code)
        intent = PaymentIntent.objects.create(
            order_ref=order_uuid,
            amount_rial=amount,
            currency_code="IRR",
            status=INTENT_CREATED,
            idempotency_key=key,
            provider_code=provider.code,
        )
        _audit(
            action="payments.intent.created",
            target_type="PaymentIntent",
            target_public_id=intent.public_id,
            metadata={
                "order_ref": str(order_uuid),
                "amount_rial": amount,
                "provider_code": provider.code,
            },
        )
    return intent


def _existing_attempt_result(intent: PaymentIntent, attempt: PaymentAttempt) -> InitiationResult:
    redirect_url = ""
    if attempt.status == ATTEMPT_REDIRECTED:
        redirect_url = str(attempt.raw_metadata.get("redirect_url") or "")
    return InitiationResult(
        intent=intent,
        attempt=attempt,
        created=False,
        blocked=attempt.status in UNRESOLVED or attempt.status == ATTEMPT_CAPTURED,
        redirect_url=redirect_url,
    )


def initiate(intent_id: Any, request_id: Any) -> InitiationResult:
    """Claim or create the single active PaymentAttempt and contact the provider outside locks."""
    intent_uuid = _uuid(intent_id, "intent_id")
    key = _request_key(request_id)
    created = False
    attempt_uuid: uuid.UUID | None = None
    with transaction.atomic():
        intent = (
            PaymentIntent.objects.select_for_update().filter(public_id=intent_uuid).first()
        )
        if intent is None:
            raise NotFoundError("PaymentIntent not found.")
        existing_by_request = PaymentAttempt.objects.filter(
            intent=intent, idempotency_key=key
        ).first()
        if existing_by_request is not None:
            return _existing_attempt_result(intent, existing_by_request)
        attempts = list(
            PaymentAttempt.objects.select_for_update()
            .filter(intent=intent)
            .order_by("attempt_no", "id")
        )
        unresolved = [a for a in attempts if a.status in UNRESOLVED]
        if unresolved:
            return InitiationResult(
                intent=intent,
                attempt=unresolved[-1],
                created=False,
                blocked=True,
                redirect_url=(
                    str(unresolved[-1].raw_metadata.get("redirect_url") or "")
                    if unresolved[-1].status == ATTEMPT_REDIRECTED
                    else ""
                ),
            )
        captured = [a for a in attempts if a.status == ATTEMPT_CAPTURED]
        if captured or intent.status == INTENT_CAPTURED:
            raise ConflictError("PaymentIntent is already captured and cannot be retried.")
        if intent.status == INTENT_CANCELLED:
            raise ConflictError("PaymentIntent is cancelled.")
        if any(a.status not in TERMINAL for a in attempts):
            # Defensive: all non-terminal states are unresolved; this should be unreachable.
            raise ConflictError("An earlier payment attempt is not terminal.")
        order_data = order_queries.order_amount(intent.order_ref)
        if order_data is None:
            raise NotFoundError("Order not found.")
        if order_data["financial_status"] == "paid":
            raise ConflictError("Order is already financially paid.")
        provider = select_provider(intent.provider_code)
        gateway = gateways.get_gateway(provider.code, provider)
        del gateway  # Adapter validated before any database write; provider call happens after commit.
        attempt_no = (max((a.attempt_no for a in attempts), default=0)) + 1
        attempt = PaymentAttempt.objects.create(
            intent=intent,
            attempt_no=attempt_no,
            provider_code=provider.code,
            idempotency_key=key,
            provider_amount=intent.amount_rial,
            provider_currency=intent.currency_code,
            provider_order_id=uuid.uuid4(),
            amount_rial=intent.amount_rial,
            currency_code=intent.currency_code,
            status=ATTEMPT_INITIATED,
            raw_metadata={},
        )
        reservation_state = inventory_services.protect_reservation(intent.order_ref)
        if reservation_state == "expired":
            raise ConflictError(
                "The inventory reservation for this order has expired; start checkout again."
            )
        intent.status = INTENT_INITIATION_PENDING
        intent.save(update_fields=["status", "updated_at"])
        outbox.publish(
            "payment.initiated",
            aggregate_type="PaymentAttempt",
            aggregate_id=attempt.public_id,
            payload={
                "attempt_id": str(attempt.public_id),
                "intent_id": str(intent.public_id),
                "order_ref": str(intent.order_ref),
                "amount_rial": attempt.amount_rial,
                "currency_code": attempt.currency_code,
                "provider_code": provider.code,
            },
        )
        _audit(
            action="payments.attempt.initiated",
            target_type="PaymentAttempt",
            target_public_id=attempt.public_id,
            metadata={
                "intent_id": str(intent.public_id),
                "attempt_no": attempt_no,
                "amount_rial": attempt.amount_rial,
                "provider_code": provider.code,
            },
        )
        created = True
        attempt_uuid = attempt.public_id
    # Step 1 committed. External provider call runs outside every transaction/lock.
    assert attempt_uuid is not None
    intent = PaymentIntent.objects.get(public_id=intent_uuid)
    attempt = PaymentAttempt.objects.get(public_id=attempt_uuid)
    provider = PaymentProvider.objects.get(code=attempt.provider_code)
    outcome: PaymentInitiation
    try:
        gateway = gateways.get_gateway(provider.code, provider)
        outcome = gateway.create_payment(intent, attempt)
    except (GatewayError, AppError):
        outcome = PaymentInitiation(outcome="unknown", error_code="provider_unavailable")
    except Exception:
        outcome = PaymentInitiation(outcome="unknown", error_code="provider_error")
    with transaction.atomic():
        locked_intent = PaymentIntent.objects.select_for_update().get(public_id=intent_uuid)
        locked_attempt = PaymentAttempt.objects.select_for_update().get(public_id=attempt_uuid)
        if locked_attempt.status != ATTEMPT_INITIATED:
            return _existing_attempt_result(locked_intent, locked_attempt)
        now = timezone.now()
        if outcome.outcome == "accepted" and outcome.provider_reference:
            if locked_intent.status == INTENT_CAPTURED:
                return _existing_attempt_result(locked_intent, locked_attempt)
            locked_attempt.provider_reference = outcome.provider_reference[:128]
            locked_attempt.status = ATTEMPT_REDIRECTED
            locked_attempt.raw_metadata = {"redirect_url": outcome.redirect_url}
            locked_attempt.save(
                update_fields=["provider_reference", "status", "raw_metadata", "updated_at"]
            )
            locked_intent.status = INTENT_AWAITING_PAYMENT
            locked_intent.save(update_fields=["status", "updated_at"])
            return InitiationResult(
                intent=locked_intent,
                attempt=locked_attempt,
                created=created,
                redirect_url=outcome.redirect_url,
            )
        if outcome.outcome == "rejected":
            locked_attempt.status = ATTEMPT_FAILED
            locked_attempt.resolved_at = now
            locked_attempt.resolution_reason = (outcome.error_code or "provider_rejected")[:255]
            locked_attempt.save(
                update_fields=["status", "resolved_at", "resolution_reason", "updated_at"]
            )
            if not PaymentAttempt.objects.filter(intent=locked_intent, status__in=UNRESOLVED).exists():
                locked_intent.status = INTENT_FAILED
                locked_intent.save(update_fields=["status", "updated_at"])
            outbox.publish(
                "payment.failed",
                aggregate_type="PaymentAttempt",
                aggregate_id=locked_attempt.public_id,
                payload={
                    "attempt_id": str(locked_attempt.public_id),
                    "intent_id": str(locked_intent.public_id),
                    "reason": locked_attempt.resolution_reason,
                },
            )
            _audit(
                action="payments.attempt.failed",
                target_type="PaymentAttempt",
                target_public_id=locked_attempt.public_id,
                metadata={"reason": locked_attempt.resolution_reason},
            )
            return InitiationResult(
                intent=locked_intent, attempt=locked_attempt, created=created, blocked=True
            )
        # Timeout, unreadable, or ambiguous response: unknown, never failed.
        locked_attempt.status = ATTEMPT_UNKNOWN
        locked_attempt.provider_reference = None
        locked_attempt.resolved_at = None
        locked_attempt.resolution_reason = "initiation_unknown"
        locked_attempt.save(
            update_fields=[
                "status",
                "provider_reference",
                "resolved_at",
                "resolution_reason",
                "updated_at",
            ]
        )
        locked_intent.status = INTENT_UNRESOLVED
        locked_intent.save(update_fields=["status", "updated_at"])
        outbox.publish(
            "payment.unknown",
            aggregate_type="PaymentAttempt",
            aggregate_id=locked_attempt.public_id,
            payload={
                "attempt_id": str(locked_attempt.public_id),
                "intent_id": str(locked_intent.public_id),
                "reason": "initiation_unknown",
            },
        )
        _audit(
            action="payments.attempt.unknown",
            target_type="PaymentAttempt",
            target_public_id=locked_attempt.public_id,
            metadata={"phase": "initiation"},
        )
        return InitiationResult(
            intent=locked_intent, attempt=locked_attempt, created=created, blocked=True
        )


# ---------------------------------------------------------------------------
# Verification and capture
# ---------------------------------------------------------------------------


def _open_issue(
    intent: PaymentIntent,
    attempt: PaymentAttempt | None,
    kind: str,
    *,
    priority: str = "high",
    note: str = "",
) -> PaymentReconciliationIssue:
    return PaymentReconciliationIssue.objects.create(
        intent=intent,
        attempt=attempt,
        kind=kind[:64],
        priority=priority,
        note=note[:2000],
    )


def _close_issues(
    intent: PaymentIntent,
    attempt: PaymentAttempt | None,
    *,
    resolution: str,
    operator_id: uuid.UUID | None,
    evidence_ref: str = "",
    note: str = "",
) -> None:
    query = PaymentReconciliationIssue.objects.filter(intent=intent, status="open")
    if attempt is not None:
        query = query.filter(attempt=attempt)
    now = timezone.now()
    for issue in query.select_for_update():
        issue.status = "resolved"
        issue.resolved_at = now
        issue.resolution = resolution[:64]
        issue.operator_id = operator_id
        issue.evidence_ref = evidence_ref[:255]
        if note:
            issue.note = (issue.note + "\n" + note)[:2000]
        issue.save(
            update_fields=[
                "status",
                "resolved_at",
                "resolution",
                "operator_id",
                "evidence_ref",
                "note",
            ]
        )


def _apply_capture_locked(
    intent: PaymentIntent,
    attempt: PaymentAttempt,
    *,
    ref_id: str,
    fee_rial: int | None,
    result_reference: str,
) -> bool:
    """Step 3a inside an existing transaction with intent and attempt row locks.

    Locks Order next (through orders), sets inventory capture hold, marks the
    order financially paid (emits order.paid), marks attempt/intent captured,
    and emits payment.captured. Never changes stock quantities.
    """
    if attempt.status == ATTEMPT_CAPTURED and intent.status == INTENT_CAPTURED:
        return False
    order_services.lock_order(intent.order_ref)
    inventory_services.mark_captured(intent.order_ref)
    order_services.mark_paid_financial(
        intent.order_ref,
        payment_ref=attempt.public_id,
        captured_amount_rial=attempt.amount_rial,
        actor_id=None,
    )
    now = timezone.now()
    attempt.status = ATTEMPT_CAPTURED
    attempt.captured_amount_rial = attempt.amount_rial
    attempt.ref_id = (ref_id or "")[:128]
    attempt.fee_rial = fee_rial
    attempt.resolved_at = now
    attempt.resolution_reason = "verified_capture"
    attempt.verification_claim_token = ""
    attempt.verification_claimed_at = None
    metadata = dict(attempt.raw_metadata or {})
    metadata["verified_reference"] = result_reference[:128]
    attempt.raw_metadata = metadata
    attempt.save(
        update_fields=[
            "status",
            "captured_amount_rial",
            "ref_id",
            "fee_rial",
            "resolved_at",
            "resolution_reason",
            "verification_claim_token",
            "verification_claimed_at",
            "raw_metadata",
            "updated_at",
        ]
    )
    intent.status = INTENT_CAPTURED
    intent.captured_at = now
    intent.save(update_fields=["status", "captured_at", "updated_at"])
    outbox.publish(
        "payment.captured",
        aggregate_type="PaymentAttempt",
        aggregate_id=attempt.public_id,
        payload={
            "attempt_id": str(attempt.public_id),
            "intent_id": str(intent.public_id),
            "order_ref": str(intent.order_ref),
            "amount_rial": attempt.amount_rial,
            "currency_code": attempt.currency_code,
            "provider_code": attempt.provider_code,
            "ref_id": attempt.ref_id,
        },
    )
    _audit(
        action="payments.capture.recorded",
        target_type="PaymentAttempt",
        target_public_id=attempt.public_id,
        metadata={
            "intent_id": str(intent.public_id),
            "order_ref": str(intent.order_ref),
            "amount_rial": attempt.amount_rial,
            "ref_id": attempt.ref_id,
        },
    )
    return True


def _apply_verification(
    *,
    attempt_public_id: uuid.UUID,
    token: str,
    result: VerificationResult,
    provider_code: str,
    callback_status: str = "",
) -> dict[str, Any]:
    """Apply a server-side verification result in short transaction(s)."""
    order_ref: uuid.UUID | None = None
    outcome = "unknown"
    with transaction.atomic():
        intent = None
        attempt = (
            PaymentAttempt.objects.select_for_update().filter(public_id=attempt_public_id).first()
        )
        if attempt is None:
            return {"outcome": "missing"}
        intent = PaymentIntent.objects.select_for_update().get(pk=attempt.intent_id)
        order_ref = intent.order_ref
        if attempt.verification_claim_token != token:
            if attempt.status == ATTEMPT_CAPTURED:
                return {"outcome": "captured", "duplicate": True, "order_ref": str(order_ref)}
            _log_callback(provider_code, "stale_claim", attempt=attempt)
            return {"outcome": "stale", "order_ref": str(order_ref)}
        if attempt.status == ATTEMPT_CAPTURED or intent.status == INTENT_CAPTURED:
            _log_callback(provider_code, "duplicate_captured", attempt=attempt)
            return {"outcome": "captured", "duplicate": True, "order_ref": str(order_ref)}
        authority = attempt.provider_reference or ""
        correlation_error = ""
        if result.outcome in {"verified", "already_verified"} and (
            not authority
            or (result.provider_reference or "") != authority
            or result.amount_rial is None
            or result.amount_rial != attempt.provider_amount
            or (result.currency_code or "") != attempt.provider_currency
            or attempt.provider_amount != intent.amount_rial
            or attempt.provider_currency != intent.currency_code
            or attempt.amount_rial != intent.amount_rial
        ):
            correlation_error = "verification_correlation_failed"
        now = timezone.now()
        if result.outcome in {"verified", "already_verified"} and not correlation_error:
            _apply_capture_locked(
                intent,
                attempt,
                ref_id=result.ref_id,
                fee_rial=result.fee_rial,
                result_reference=result.provider_reference or authority,
            )
            if callback_status.upper() == "NOK":
                _open_issue(
                    intent,
                    attempt,
                    "contradictory_callback",
                    priority="normal",
                    note="A NOK callback verified as captured; captured by correlated evidence.",
                )
            _close_issues(
                intent,
                attempt,
                resolution="resolved_captured",
                operator_id=None,
                note="Verified capture closed open issues.",
            )
            _log_callback(provider_code, "captured", attempt=attempt)
            outcome = "captured"
        elif correlation_error or result.outcome == "amount_mismatch":
            attempt.status = ATTEMPT_AMOUNT_MISMATCH
            attempt.verification_claim_token = ""
            attempt.verification_claimed_at = None
            attempt.resolved_at = None
            attempt.resolution_reason = (
                correlation_error or "provider_amount_mismatch"
            )[:255]
            attempt.save(
                update_fields=[
                    "status",
                    "verification_claim_token",
                    "verification_claimed_at",
                    "resolved_at",
                    "resolution_reason",
                    "updated_at",
                ]
            )
            intent.status = INTENT_UNRESOLVED
            intent.save(update_fields=["status", "updated_at"])
            kind = correlation_error or "amount_mismatch"
            if not PaymentReconciliationIssue.objects.filter(
                intent=intent, attempt=attempt, kind=kind, status="open"
            ).exists():
                _open_issue(
                    intent,
                    attempt,
                    kind,
                    priority="high",
                    note="Provider verification requires operator review with evidence.",
                )
            outbox.publish(
                "payment.amount_mismatch",
                aggregate_type="PaymentAttempt",
                aggregate_id=attempt.public_id,
                payload={
                    "attempt_id": str(attempt.public_id),
                    "intent_id": str(intent.public_id),
                    "reason": kind,
                },
            )
            _audit(
                action="payments.attempt.amount_mismatch",
                target_type="PaymentAttempt",
                target_public_id=attempt.public_id,
                metadata={"kind": kind},
            )
            _log_callback(provider_code, kind, attempt=attempt)
            outcome = "amount_mismatch"
        elif result.outcome in {"not_paid", "invalid_authority", "failed"}:
            attempt.status = ATTEMPT_FAILED
            attempt.verification_claim_token = ""
            attempt.verification_claimed_at = None
            attempt.resolved_at = now
            attempt.resolution_reason = result.outcome[:255]
            attempt.save(
                update_fields=[
                    "status",
                    "verification_claim_token",
                    "verification_claimed_at",
                    "resolved_at",
                    "resolution_reason",
                    "updated_at",
                ]
            )
            if not PaymentAttempt.objects.filter(
                intent=intent, status__in=UNRESOLVED
            ).exclude(pk=attempt.pk).exists():
                intent.status = INTENT_FAILED
                intent.save(update_fields=["status", "updated_at"])
            outbox.publish(
                "payment.failed",
                aggregate_type="PaymentAttempt",
                aggregate_id=attempt.public_id,
                payload={
                    "attempt_id": str(attempt.public_id),
                    "intent_id": str(intent.public_id),
                    "reason": result.outcome,
                },
            )
            _audit(
                action="payments.attempt.failed",
                target_type="PaymentAttempt",
                target_public_id=attempt.public_id,
                metadata={"reason": result.outcome},
            )
            _log_callback(provider_code, "failed", attempt=attempt)
            outcome = "failed"
        else:
            attempt.status = ATTEMPT_UNKNOWN
            attempt.verification_claim_token = ""
            attempt.verification_claimed_at = None
            attempt.resolved_at = None
            attempt.resolution_reason = f"verification_{result.outcome}"[:255]
            attempt.save(
                update_fields=[
                    "status",
                    "verification_claim_token",
                    "verification_claimed_at",
                    "resolved_at",
                    "resolution_reason",
                    "updated_at",
                ]
            )
            intent.status = INTENT_UNRESOLVED
            intent.save(update_fields=["status", "updated_at"])
            outbox.publish(
                "payment.unknown",
                aggregate_type="PaymentAttempt",
                aggregate_id=attempt.public_id,
                payload={
                    "attempt_id": str(attempt.public_id),
                    "intent_id": str(intent.public_id),
                    "reason": result.outcome,
                },
            )
            _audit(
                action="payments.attempt.unknown",
                target_type="PaymentAttempt",
                target_public_id=attempt.public_id,
                metadata={"phase": "verification", "reason": result.outcome},
            )
            _log_callback(provider_code, "unknown", attempt=attempt)
            outcome = "unknown"
    result_payload: dict[str, Any] = {"outcome": outcome, "order_ref": str(order_ref)}
    if outcome == "captured" and order_ref is not None:
        result_payload["fulfilment"] = fulfil_captured(order_ref)
    return result_payload


def _claim_for_verification(
    *,
    intent_public_id: uuid.UUID | None = None,
    attempt_public_id: uuid.UUID | None = None,
    provider_code: str = "",
    authority: str | None = None,
) -> dict[str, Any]:
    """Short claim transaction: correlate, lock intent then attempt, claim verification."""
    with transaction.atomic():
        if intent_public_id is not None:
            intent = (
                PaymentIntent.objects.select_for_update()
                .filter(public_id=intent_public_id)
                .first()
            )
            if intent is None:
                _log_callback(provider_code, "rejected_unknown_intent", reason="intent not found")
                return {"state": "rejected"}
            if not authority:
                _log_callback(provider_code, "rejected_missing_authority")
                return {"state": "rejected"}
            attempt = (
                PaymentAttempt.objects.select_for_update()
                .filter(intent=intent, provider_code=provider_code, provider_reference=authority)
                .first()
            )
            if attempt is None:
                _log_callback(provider_code, "rejected_unknown_authority", reason="no stored attempt")
                return {"state": "rejected"}
        else:
            if attempt_public_id is None:
                return {"state": "missing"}
            attempt = (
                PaymentAttempt.objects.select_for_update()
                .filter(public_id=attempt_public_id)
                .first()
            )
            if attempt is None:
                return {"state": "missing"}
            intent = PaymentIntent.objects.select_for_update().get(pk=attempt.intent_id)
            if not attempt.provider_reference:
                _log_callback(provider_code or attempt.provider_code, "rejected_no_authority")
                return {"state": "rejected"}
        if attempt.status == ATTEMPT_CAPTURED and intent.status == INTENT_CAPTURED:
            _log_callback(provider_code or attempt.provider_code, "duplicate_captured", attempt=attempt)
            return {"state": "captured", "attempt_id": attempt.public_id, "order_ref": intent.order_ref}
        now = timezone.now()
        if (
            attempt.verification_claimed_at is not None
            and now - attempt.verification_claimed_at < CLAIM_TTL
        ):
            _log_callback(provider_code or attempt.provider_code, "verification_in_flight", attempt=attempt)
            return {"state": "processing", "attempt_id": attempt.public_id, "order_ref": intent.order_ref}
        token = uuid.uuid4().hex
        previous_intent_status = intent.status
        attempt.status = ATTEMPT_VERIFICATION_PENDING
        attempt.verification_claim_token = token
        attempt.verification_claimed_at = now
        attempt.save(
            update_fields=[
                "status",
                "verification_claim_token",
                "verification_claimed_at",
                "updated_at",
            ]
        )
        if intent.status != INTENT_CAPTURED:
            intent.status = INTENT_VERIFICATION_PENDING
            intent.save(update_fields=["status", "updated_at"])
        _log_callback(provider_code or attempt.provider_code, "verification_claimed", attempt=attempt)
        return {
            "state": "verify",
            "token": token,
            "attempt_id": attempt.public_id,
            "intent_id": intent.public_id,
            "order_ref": intent.order_ref,
            "provider_code": attempt.provider_code,
            "provider_reference": attempt.provider_reference or "",
            "provider_amount": attempt.provider_amount,
            "provider_currency": attempt.provider_currency,
            "previous_intent_status": previous_intent_status,
        }


def handle_callback(
    provider_code: str, intent_public_id: Any, query_params: dict[str, Any]
) -> dict[str, Any]:
    """Callback endpoint logic: callback is a trigger; server-side verify decides."""
    intent_uuid = _uuid(intent_public_id, "intent_public_id")
    authority = str(
        query_params.get("Authority") or query_params.get("authority") or ""
    ).strip()
    callback_status = str(query_params.get("Status") or query_params.get("status") or "").strip()
    claim = _claim_for_verification(
        intent_public_id=intent_uuid,
        provider_code=provider_code,
        authority=authority or None,
    )
    if claim["state"] == "captured":
        return {
            "outcome": "captured",
            "duplicate": True,
            "state": "captured",
            "order_ref": str(claim.get("order_ref") or ""),
        }
    if claim["state"] != "verify":
        payload = dict(claim)
        payload.setdefault("outcome", claim["state"])
        return payload
    intent = PaymentIntent.objects.get(public_id=intent_uuid)
    attempt_obj = PaymentAttempt.objects.get(public_id=claim["attempt_id"])
    provider = PaymentProvider.objects.filter(code=provider_code).first()
    result: VerificationResult
    try:
        gateway = gateways.get_gateway(provider_code, provider)
        result = gateway.verify_payment(
            intent,
            attempt_obj,
            claim["provider_reference"],
            claim["provider_amount"],
            claim["provider_currency"],
            {"authority": authority, "status": callback_status},
        )
    except (GatewayError, AppError):
        result = VerificationResult(outcome="timeout", code=None)
    except Exception:
        result = VerificationResult(outcome="unreadable", code=None)
    return _apply_verification(
        attempt_public_id=claim["attempt_id"],
        token=claim["token"],
        result=result,
        provider_code=provider_code,
        callback_status=callback_status,
    )


def verify_attempt(
    attempt_public_id: Any,
    *,
    actor: Any = None,
    payload: dict[str, Any] | None = None,
    inquiry: bool = False,
) -> dict[str, Any]:
    """Server-side verification/inquiry for one attempt (staff or reconciliation task)."""
    actor_id = _staff_actor(actor, "payments.reconcile") if actor is not None else None
    attempt_uuid = _uuid(attempt_public_id, "attempt_public_id")
    claim = _claim_for_verification(attempt_public_id=attempt_uuid)
    if claim["state"] != "verify":
        result = dict(claim)
        result["attempt_id"] = str(attempt_uuid)
        return result
    intent = PaymentIntent.objects.get(public_id=claim["intent_id"])
    attempt = PaymentAttempt.objects.get(public_id=attempt_uuid)
    provider = PaymentProvider.objects.filter(code=attempt.provider_code).first()
    result_verify: VerificationResult
    try:
        gateway = gateways.get_gateway(attempt.provider_code, provider)
        if inquiry and gateway.capabilities().supports_inquiry:
            result_verify = gateway.query_payment(
                intent, attempt, claim["provider_reference"]
            )
        else:
            result_verify = gateway.verify_payment(
                intent,
                attempt,
                claim["provider_reference"],
                claim["provider_amount"],
                claim["provider_currency"],
                payload or {},
            )
    except (GatewayError, AppError):
        result_verify = VerificationResult(outcome="timeout", code=None)
    except Exception:
        result_verify = VerificationResult(outcome="unreadable", code=None)
    applied = _apply_verification(
        attempt_public_id=attempt_uuid,
        token=claim["token"],
        result=result_verify,
        provider_code=attempt.provider_code,
    )
    if actor_id is not None:
        _audit(
            action="payments.attempt.verified_by_staff",
            actor_id=actor_id,
            target_type="PaymentAttempt",
            target_public_id=attempt_uuid,
            metadata={"outcome": applied.get("outcome")},
        )
    return applied


# ---------------------------------------------------------------------------
# Step 3b: inventory commitment (separate transaction)
# ---------------------------------------------------------------------------


def fulfil_captured(order_ref: Any) -> dict[str, Any]:
    """Commit reserved inventory after a verified capture, in its own transaction.

    Idempotent. On shortfall: record an InventoryShortfall, move the order to
    needs_stock_resolution, open a reconciliation issue, and never change the
    order's financial status or the capture fact.
    """
    order_uuid = _uuid(order_ref, "order_ref")
    with transaction.atomic():
        intent = (
            PaymentIntent.objects.select_for_update()
            .filter(order_ref=order_uuid, status=INTENT_CAPTURED)
            .first()
        )
        if intent is None:
            return {"outcome": "no_captured_intent"}
        order = order_services.lock_order(order_uuid)
        if order.stock_status in {
            "committed",
            "packed",
            "partially_dispatched",
            "dispatched",
            "shortfall_resolved",
        }:
            return {"outcome": order.stock_status, "idempotent": True}
        if order.stock_status == "needs_stock_resolution":
            return {"outcome": "needs_stock_resolution", "idempotent": True}
        try:
            group = inventory_services.commit_reservation(
                order_ref=order_uuid,
                reason=f"Verified payment {intent.public_id}",
            )
        except (ConflictError, NotFoundError) as exc:
            group_row = inventory_queries.latest_reservation_group(order_uuid)
            requested = inventory_queries.order_reserved_quantity(order_uuid)
            shortfall = inventory_services.record_shortfall(
                order_ref=order_uuid,
                group_public_id=group_row.public_id if group_row else None,
                requested_quantity=max(requested, 1),
                reason=f"Stock commitment failed after verified capture: {exc.message}",
            )
            existing_issue = PaymentReconciliationIssue.objects.filter(
                intent=intent, kind="stock_shortfall_after_capture", status="open"
            ).first()
            if existing_issue is None:
                PaymentReconciliationIssue.objects.create(
                    intent=intent,
                    kind="stock_shortfall_after_capture",
                    priority="high",
                    note=f"InventoryShortfall {shortfall.pk}: {exc.message}",
                )
            order_services.mark_stock_outcome(
                order_uuid,
                "needs_stock_resolution",
                shortfall_ref=str(shortfall.pk),
                actor_id=None,
            )
            _audit(
                action="payments.stock_shortfall_after_capture",
                target_type="Order",
                target_public_id=order_uuid,
                metadata={
                    "intent_id": str(intent.public_id),
                    "shortfall_id": shortfall.pk,
                    "reason": exc.message,
                },
            )
            return {
                "outcome": "needs_stock_resolution",
                "shortfall_id": shortfall.pk,
                "order_ref": str(order_uuid),
            }
        except AppError as exc:
            raise exc
        order_services.mark_stock_outcome(order_uuid, "committed", actor_id=None)
        return {
            "outcome": "committed",
            "group_public_id": str(group.public_id),
            "order_ref": str(order_uuid),
        }


# ---------------------------------------------------------------------------
# Operator resolution, settlements, provider toggles, reconciliation
# ---------------------------------------------------------------------------


def resolve_attempt(
    attempt_public_id: Any,
    *,
    resolution: str,
    actor: Any,
    reason: str,
    evidence_ref: str = "",
) -> dict[str, Any]:
    """Operator resolution of an unresolved attempt using recorded evidence.

    Supported resolutions: resolved_not_paid (attempt failed) and
    resolved_captured (record verified capture fact). resolved_refunded is not
    approved in A4 because refund policy is unresolved (ODD-03).
    """
    actor_id = _staff_actor(actor, "payments.reconcile")
    attempt_uuid = _uuid(attempt_public_id, "attempt_public_id")
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValidationError("A resolution reason is required.")
    if resolution == "resolved_refunded":
        raise UnavailableError(
            "Refund policy is unresolved (ODD-03/ODD-04); resolved_refunded is not available. "
            "Record evidence and resolve through an approved refund workflow later."
        )
    if resolution not in {"resolved_not_paid", "resolved_captured"}:
        raise ValidationError("Unsupported manual resolution.")
    clean_evidence = (evidence_ref or "").strip()
    if not clean_evidence:
        raise ValidationError("An evidence reference is required for manual payment resolution.")
    if resolution == "resolved_captured":
        # High-risk manual capture requires the elevated provider-management capability
        # in addition to payments.reconcile.
        _staff_actor(actor, "payments.provider.manage")
    order_uuid: uuid.UUID | None = None
    captured = False
    with transaction.atomic():
        attempt_pre = (
            PaymentAttempt.objects.select_for_update().filter(public_id=attempt_uuid).first()
        )
        if attempt_pre is None:
            raise NotFoundError("PaymentAttempt not found.")
        intent = PaymentIntent.objects.select_for_update().get(pk=attempt_pre.intent_id)
        attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt_pre.pk)
        order_uuid = intent.order_ref
        if attempt.status not in {ATTEMPT_UNKNOWN, ATTEMPT_AMOUNT_MISMATCH}:
            raise ConflictError(
                f"Attempt status {attempt.status} cannot be resolved manually with this action."
            )
        now = timezone.now()
        if resolution == "resolved_not_paid":
            attempt.status = ATTEMPT_FAILED
            attempt.resolved_at = now
            attempt.resolution_reason = "manual_resolved_not_paid"
            attempt.verification_claim_token = ""
            attempt.verification_claimed_at = None
            attempt.save(
                update_fields=[
                    "status",
                    "resolved_at",
                    "resolution_reason",
                    "verification_claim_token",
                    "verification_claimed_at",
                    "updated_at",
                ]
            )
            if not PaymentAttempt.objects.filter(
                intent=intent, status__in=UNRESOLVED
            ).exclude(pk=attempt.pk).exists():
                intent.status = INTENT_FAILED
                intent.save(update_fields=["status", "updated_at"])
            outbox.publish(
                "payment.failed",
                aggregate_type="PaymentAttempt",
                aggregate_id=attempt.public_id,
                payload={
                    "attempt_id": str(attempt.public_id),
                    "intent_id": str(intent.public_id),
                    "reason": "manual_resolved_not_paid",
                },
            )
            _audit(
                action="payments.attempt.manually_resolved",
                actor_id=actor_id,
                target_type="PaymentAttempt",
                target_public_id=attempt.public_id,
                reason=clean_reason,
                metadata={"resolution": resolution, "evidence_ref": clean_evidence},
            )
        else:
            _apply_capture_locked(
                intent,
                attempt,
                ref_id=attempt.ref_id,
                fee_rial=attempt.fee_rial,
                result_reference=attempt.provider_reference or "operator_evidence",
            )
            captured = True
            _audit(
                action="payments.attempt.manually_resolved",
                actor_id=actor_id,
                target_type="PaymentAttempt",
                target_public_id=attempt.public_id,
                reason=clean_reason,
                metadata={"resolution": resolution, "evidence_ref": clean_evidence},
            )
        _close_issues(
            intent,
            attempt,
            resolution=resolution,
            operator_id=actor_id,
            evidence_ref=clean_evidence,
            note=clean_reason,
        )
    result: dict[str, Any] = {"outcome": resolution, "order_ref": str(order_uuid)}
    if captured and order_uuid is not None:
        result["fulfilment"] = fulfil_captured(order_uuid)
    return result


def record_settlement(
    *,
    provider_code: str,
    settlement_reference: str,
    settlement_date: Any,
    gross_amount_rial: Any,
    fee_amount_rial: Any = 0,
    net_amount_rial: Any = None,
    currency_code: str = "IRR",
    evidence_ref: str = "",
    actor: Any = None,
) -> PaymentSettlement:
    """Record an idempotent provider settlement fact and emit settlement.recorded once."""
    actor_id = _staff_actor(actor, "payments.settlement.manage")
    clean_provider = (provider_code or "").strip()
    clean_ref = (settlement_reference or "").strip()
    if currency_code != "IRR":
        raise ValidationError("Only IRR settlement facts are supported.")
    if not clean_provider or not PaymentProvider.objects.filter(code=clean_provider).exists():
        raise ValidationError("Unknown payment provider for settlement.")
    if not clean_ref:
        raise ValidationError("settlement_reference is required.")
    try:
        gross = parse_integer(gross_amount_rial, "gross_amount_rial", minimum=0)
        fee = parse_integer(fee_amount_rial, "fee_amount_rial", minimum=0)
    except ValueError as exc:
        raise ValidationError("Settlement amounts must be non-negative integer Rial values.") from exc
    if fee > gross:
        raise ValidationError("Settlement amounts are out of range.")
    computed_net = gross - fee
    if net_amount_rial is not None:
        try:
            net = parse_integer(net_amount_rial, "net_amount_rial", minimum=0)
        except ValueError as exc:
            raise ValidationError("net_amount_rial must be a non-negative integer Rial value.") from exc
        if net != computed_net:
            raise ValidationError("net_amount_rial must equal gross minus fee.")
    with transaction.atomic():
        existing = PaymentSettlement.objects.select_for_update().filter(
            provider_code=clean_provider, settlement_reference=clean_ref
        ).first()
        if existing is not None:
            if (
                existing.gross_amount_rial == gross
                and existing.fee_amount_rial == fee
                and existing.net_amount_rial == computed_net
            ):
                return existing
            raise ConflictError("Settlement reference already recorded with different amounts.")
        settlement = PaymentSettlement.objects.create(
            provider_code=clean_provider,
            settlement_reference=clean_ref[:128],
            settlement_date=settlement_date,
            gross_amount_rial=gross,
            fee_amount_rial=fee,
            net_amount_rial=computed_net,
            currency_code="IRR",
            status="recorded",
            imported_by=actor_id,
            evidence_ref=evidence_ref[:255],
        )
        outbox.publish(
            "settlement.recorded",
            aggregate_type="PaymentSettlement",
            aggregate_id=settlement.public_id,
            payload={
                "settlement_id": str(settlement.public_id),
                "provider_code": settlement.provider_code,
                "settlement_reference": settlement.settlement_reference,
                "settlement_date": str(settlement.settlement_date),
                "gross_amount_rial": settlement.gross_amount_rial,
                "fee_amount_rial": settlement.fee_amount_rial,
                "net_amount_rial": settlement.net_amount_rial,
                "currency_code": settlement.currency_code,
            },
        )
        _audit(
            action="payments.settlement.recorded",
            actor_id=actor_id,
            target_type="PaymentSettlement",
            target_public_id=settlement.public_id,
            metadata={
                "provider_code": settlement.provider_code,
                "settlement_reference": settlement.settlement_reference,
                "gross_amount_rial": settlement.gross_amount_rial,
                "fee_amount_rial": settlement.fee_amount_rial,
                "net_amount_rial": settlement.net_amount_rial,
            },
        )
    return settlement


def toggle_provider(code: str, *, enabled: bool, actor: Any, reason: str = "") -> PaymentProvider:
    actor_id = _staff_actor(actor, "payments.provider.manage")
    with transaction.atomic():
        provider = PaymentProvider.objects.select_for_update().filter(code=code).first()
        if provider is None:
            raise NotFoundError("Payment provider not found.")
        previous = provider.enabled
        provider.enabled = bool(enabled)
        provider.save(update_fields=["enabled", "updated_at"])
        outbox.publish(
            "payments.provider.toggled",
            aggregate_type="PaymentProvider",
            aggregate_id=uuid.uuid5(uuid.NAMESPACE_URL, f"payment-provider:{provider.code}"),
            payload={"provider_code": provider.code, "enabled": provider.enabled},
        )
        _audit(
            action="payments.provider.toggled",
            actor_id=actor_id,
            target_type="PaymentProvider",
            target_public_id=provider.code,
            reason=reason,
            metadata={"previous": previous, "enabled": provider.enabled},
        )
    return provider


def cancel_intent_for_order(order_ref: Any, *, reason: str = "order cancelled") -> int:
    """Cancel an unpaid intent when no unresolved attempt exists. Returns 1 if changed."""
    order_uuid = _uuid(order_ref, "order_ref")
    with transaction.atomic():
        intent = (
            PaymentIntent.objects.select_for_update().filter(order_ref=order_uuid).first()
        )
        if intent is None:
            return 0
        if intent.status == INTENT_CAPTURED:
            raise ConflictError("A captured PaymentIntent cannot be cancelled.")
        if intent.status == INTENT_CANCELLED:
            return 0
        if PaymentAttempt.objects.filter(intent=intent, status__in=UNRESOLVED).exists():
            raise ConflictError(
                "An unresolved payment attempt blocks cancellation; resolve it first."
            )
        intent.status = INTENT_CANCELLED
        intent.save(update_fields=["status", "updated_at"])
        _audit(
            action="payments.intent.cancelled",
            target_type="PaymentIntent",
            target_public_id=intent.public_id,
            reason=reason,
        )
    return 1


def reconcile_pending(limit: int = 50) -> dict[str, int]:
    """Verify attempts with a stored provider reference that are still unresolved."""
    checked = 0
    captured = 0
    attempts = list(
        PaymentAttempt.objects.filter(
            status__in=[ATTEMPT_UNKNOWN, ATTEMPT_REDIRECTED, ATTEMPT_VERIFICATION_PENDING],
            provider_reference__isnull=False,
        )
        .order_by("id")
        .values_list("public_id", flat=True)[:limit]
    )
    for attempt_uuid in attempts:
        checked += 1
        try:
            outcome = verify_attempt(attempt_uuid, actor=None, inquiry=True)
        except AppError:
            continue
        if outcome.get("outcome") == "captured":
            captured += 1
    return {"checked": checked, "captured": captured}


def fulfil_uncommitted_captured(limit: int = 50) -> dict[str, int]:
    """Recovery sweep for captured intents whose order stock is still reserved."""
    retried = 0
    committed = 0
    shortfalls = 0
    intents = list(
        PaymentIntent.objects.filter(status=INTENT_CAPTURED)
        .order_by("id")
        .values_list("order_ref", flat=True)[:limit]
    )
    for order_ref in intents:
        order_data = order_queries.order_amount(order_ref)
        if order_data is None or order_data["stock_status"] != "reserved":
            continue
        retried += 1
        outcome = fulfil_captured(order_ref)
        if outcome.get("outcome") == "committed":
            committed += 1
        elif outcome.get("outcome") == "needs_stock_resolution":
            shortfalls += 1
    return {"retried": retried, "committed": committed, "shortfalls": shortfalls}


def intent_for_order(order_ref: Any) -> PaymentIntent | None:
    return PaymentIntent.objects.filter(order_ref=_uuid(order_ref, "order_ref")).first()


def order_ref_for_intent(intent_public_id: Any) -> uuid.UUID | None:
    intent = PaymentIntent.objects.filter(public_id=_uuid(intent_public_id, "intent_public_id")).first()
    return intent.order_ref if intent else None


def ensure_test_provider(enabled: bool = True, config: dict[str, Any] | None = None) -> PaymentProvider:
    """Create/update the local test provider row for isolated tests and dev verification."""
    if not gateways.test_adapter_available():
        raise UnavailableError("The test payment adapter is not available in this runtime.")
    provider, _created = PaymentProvider.objects.update_or_create(
        code="test",
        defaults={
            "display_name": "Test payment adapter (no real money)",
            "enabled": enabled,
            "environment": "sandbox",
            "priority": 1,
            "currency_code": "IRR",
            "config": config or {"create_scenario": "accept", "verify_scenario": "success"},
        },
    )
    return provider


def settings_claim_ttl_seconds() -> int:
    return int(CLAIM_TTL.total_seconds())


def payment_reconcile_interval() -> float:
    return float(getattr(settings, "AIP_PAYMENT_RECONCILE_INTERVAL_SECONDS", 60))


def operations_summary() -> dict[str, Any]:
    """Safe commerce/payment health indicators for operator views."""
    from apps.l2.orders.models import Order

    return {
        "payments_unknown_attempts": PaymentAttempt.objects.filter(
            status=ATTEMPT_UNKNOWN
        ).count(),
        "payments_amount_mismatch_attempts": PaymentAttempt.objects.filter(
            status=ATTEMPT_AMOUNT_MISMATCH
        ).count(),
        "payments_open_reconciliation_issues": PaymentReconciliationIssue.objects.filter(
            status="open"
        ).count(),
        "orders_captured_awaiting_commit": Order.objects.filter(
            financial_status="paid", stock_status="reserved"
        ).count(),
    }
