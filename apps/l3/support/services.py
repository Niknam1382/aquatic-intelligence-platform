"""Support and DOA claim services.

ODD-03 remains open: claim intake, private evidence, neutral review, audit
history, and policy-disabled compensation actions only. No automatic refund,
replacement, store credit, payment reversal, inventory loss, or customer
compensation message is performed here.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from django.db import transaction

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l0.media import services as media_services
from apps.l0.media.models import MediaAsset
from apps.l1.identity.capabilities import can
from apps.l2.orders import queries as order_queries
from apps.l2.orders.models import OrderLine
from apps.l3.support.models import (
    DECISION_CHOICES,
    ClaimDecision,
    DoaClaim,
    DoaEvidence,
    SupportTicket,
    TicketMessage,
)

ODD03_COMPENSATION_AUTOMATION_ENABLED = False
MAX_EVIDENCE_PER_SUBMISSION = 8
EVIDENCE_KIND = "photo"


def _customer_actor(actor: Any) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("Authentication is required.")
    return uuid.UUID(str(actor.public_id))


def _staff_actor(actor: Any, capability: str) -> uuid.UUID:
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


def _clean(value: Any, limit: int = 300) -> str:
    return str(value or "").strip()[:limit]


def _date(value: Any, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD).") from exc


def _audit(
    *,
    actor_id: uuid.UUID | None,
    actor_type: str = "user",
    action: str,
    target_type: str,
    target_id: Any,
    metadata: dict[str, Any] | None = None,
    reason: str = "",
) -> None:
    audit_services.record(
        actor_id=actor_id,
        actor_type=actor_type,
        action=action,
        target_type=target_type,
        target_public_id=str(target_id),
        module="support",
        source="web",
        metadata=metadata or {},
        reason=reason,
    )


def _event(event_type: str, *, aggregate_type: str, aggregate_id: uuid.UUID, payload: dict[str, Any]) -> None:
    outbox.publish(event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id, payload=payload)


def open_ticket(
    *,
    actor: Any,
    subject: str,
    description: str = "",
    order_ref: Any = None,
    priority: str = "normal",
) -> SupportTicket:
    customer = _customer_actor(actor)
    clean_subject = _clean(subject, 200)
    if not clean_subject:
        raise ValidationError("Ticket subject is required.")
    if priority not in {"normal", "high"}:
        raise ValidationError("Invalid ticket priority.")
    order_uuid = _optional_uuid(order_ref, "order_ref")
    if order_uuid is not None and order_queries.order_for_customer(order_uuid, customer) is None:
        raise NotFoundError("Order not found for this customer.")
    with transaction.atomic():
        ticket = SupportTicket.objects.create(
            customer_ref=customer,
            subject=clean_subject,
            description=_clean(description, 4000),
            order_ref=order_uuid,
            priority=priority,
        )
        _event(
            "support.ticket.updated",
            aggregate_type="SupportTicket",
            aggregate_id=ticket.public_id,
            payload={"ticket_id": str(ticket.public_id), "status": ticket.status},
        )
        _audit(
            actor_id=customer,
            action="support.ticket.opened",
            target_type="SupportTicket",
            target_id=ticket.public_id,
        )
    return ticket


def add_message(*, actor: Any, ticket_id: Any, body: str) -> TicketMessage:
    if actor is None or not getattr(actor, "is_authenticated", False):
        raise PermissionDeniedError("Authentication is required.")
    actor_id = uuid.UUID(str(actor.public_id))
    ticket_uuid = _uuid(ticket_id, "ticket_id")
    ticket = SupportTicket.objects.filter(public_id=ticket_uuid).first()
    if ticket is None:
        raise NotFoundError("Ticket not found.")
    is_staff_actor = can(actor, "support.manage") or can(actor, "support.view")
    if not is_staff_actor and ticket.customer_ref != actor_id:
        raise NotFoundError("Ticket not found.")
    clean_body = _clean(body, 4000)
    if not clean_body:
        raise ValidationError("Message body is required.")
    with transaction.atomic():
        message = TicketMessage.objects.create(
            ticket=ticket,
            author_ref=actor_id,
            author_type="staff" if is_staff_actor else "customer",
            body=clean_body,
        )
        _event(
            "support.ticket.updated",
            aggregate_type="SupportTicket",
            aggregate_id=ticket.public_id,
            payload={"ticket_id": str(ticket.public_id), "status": ticket.status},
        )
        _audit(
            actor_id=actor_id,
            action="support.ticket.message_added",
            target_type="SupportTicket",
            target_id=ticket.public_id,
        )
    return message


def _store_evidence(
    *, claim: DoaClaim, uploaded_files: list[Any], uploaded_by: uuid.UUID
) -> list[DoaEvidence]:
    evidence_rows: list[DoaEvidence] = []
    for uploaded in uploaded_files[:MAX_EVIDENCE_PER_SUBMISSION]:
        if uploaded is None:
            continue
        asset = media_services.store_upload(
            uploaded_file=uploaded,
            owner_module="support",
            kind=MediaAsset.KIND_IMAGE,
            uploaded_by=uploaded_by,
            rights={"ownership": "customer_evidence"},
        )
        evidence = DoaEvidence.objects.create(
            claim=claim,
            media_asset=asset,
            original_filename=asset.original_filename,
            mime_type=asset.mime_type,
            byte_size=asset.byte_size,
            sha256=asset.checksum,
            uploaded_by=uploaded_by,
        )
        media_services.attach_usage(
            asset,
            module="support",
            object_type="DoaEvidence",
            object_id=evidence.public_id,
            field="evidence",
        )
        evidence_rows.append(evidence)
    return evidence_rows


def open_doa_claim(
    *,
    actor: Any,
    reported_condition: str,
    reported_issue_date: Any,
    description: str,
    order_ref: Any = None,
    order_line_ref: Any = None,
    shipment_item_ref: Any = None,
    evidence_files: list[Any] | None = None,
) -> DoaClaim:
    """Customer DOA claim intake with private evidence storage.

    shipping is not implemented, so no real ShipmentItem reference is accepted.
    No claim deadline is enforced (ODD-03 window is unset).
    """
    customer = _customer_actor(actor)
    if shipment_item_ref not in (None, ""):
        raise ConflictError("Shipping is not implemented; DOA claims cannot reference a shipment item yet.")
    order_uuid = _optional_uuid(order_ref, "order_ref")
    if order_uuid is not None and order_queries.order_for_customer(order_uuid, customer) is None:
        raise NotFoundError("Order not found for this customer.")
    line_uuid = _optional_uuid(order_line_ref, "order_line_ref")
    if line_uuid is not None:
        if order_uuid is None:
            raise ValidationError("order_line_ref requires order_ref.")
        line = OrderLine.objects.filter(public_id=line_uuid, order__public_id=order_uuid).first()
        if line is None:
            raise NotFoundError("Order line not found for this order.")
    condition = _clean(reported_condition, 200)
    text = _clean(description, 4000)
    if not condition:
        raise ValidationError("reported_condition is required.")
    if not text:
        raise ValidationError("description is required.")
    issue_date = _date(reported_issue_date, "reported_issue_date")
    files = list(evidence_files or [])
    if len(files) > MAX_EVIDENCE_PER_SUBMISSION:
        raise ValidationError("Too many evidence files in one submission.")
    with transaction.atomic():
        claim_no = f"DOA-{uuid.uuid4().hex[:10].upper()}"
        claim = DoaClaim.objects.create(
            claim_no=claim_no,
            customer_ref=customer,
            order_ref=order_uuid,
            order_line_ref=line_uuid,
            reported_condition=condition,
            reported_issue_date=issue_date,
            description=text,
            status="submitted",
        )
        if files:
            _store_evidence(claim=claim, uploaded_files=files, uploaded_by=customer)
        _event(
            "doa.claim.opened",
            aggregate_type="DoaClaim",
            aggregate_id=claim.public_id,
            payload={
                "claim_id": str(claim.public_id),
                "claim_no": claim.claim_no,
                "order_ref": str(order_uuid) if order_uuid else None,
                "status": claim.status,
            },
        )
        _audit(
            actor_id=customer,
            action="support.doa_claim.opened",
            target_type="DoaClaim",
            target_id=claim.public_id,
            metadata={"evidence_count": len(files)},
        )
    return claim


def add_internal_note(*, actor: Any, claim_id: Any, note: str) -> DoaClaim:
    staff = _staff_actor(actor, "support.manage")
    claim_uuid = _uuid(claim_id, "claim_id")
    clean = _clean(note, 2000)
    if not clean:
        raise ValidationError("Note is required.")
    with transaction.atomic():
        claim = DoaClaim.objects.select_for_update().filter(public_id=claim_uuid).first()
        if claim is None:
            raise NotFoundError("Claim not found.")
        stamp = datetime.now().isoformat(timespec="seconds")
        line = f"[{stamp}] {clean}"
        claim.internal_notes = (claim.internal_notes + "\n" + line).strip()
        claim.save(update_fields=["internal_notes", "updated_at"])
        _audit(
            actor_id=staff,
            action="support.doa_claim.internal_note_added",
            target_type="DoaClaim",
            target_id=claim.public_id,
        )
    return claim


def decide_claim(*, actor: Any, claim_id: Any, decision: str, note: str = "") -> ClaimDecision:
    """Record a neutral human review outcome. Never applies compensation."""
    staff = _staff_actor(actor, "support.decide")
    claim_uuid = _uuid(claim_id, "claim_id")
    if decision not in {d for d, _ in DECISION_CHOICES}:
        raise ValidationError("Invalid claim decision.")
    with transaction.atomic():
        claim = DoaClaim.objects.select_for_update().filter(public_id=claim_uuid).first()
        if claim is None:
            raise NotFoundError("Claim not found.")
        if claim.status in {"withdrawn", "closed"}:
            raise ConflictError("Closed or withdrawn claims cannot receive a new decision.")
        status_map = {
            "review_noted": "reviewed",
            "request_more_info": "info_requested",
            "close_no_action": "closed",
            "close_withdrawn": "withdrawn",
        }
        record = ClaimDecision.objects.create(
            claim=claim,
            decision=decision,
            note=_clean(note, 2000),
            actor_id=staff,
            compensation_applied=False,
        )
        claim.status = status_map[decision]
        claim.save(update_fields=["status", "updated_at"])
        _event(
            "doa.claim.decided",
            aggregate_type="DoaClaim",
            aggregate_id=claim.public_id,
            payload={
                "claim_id": str(claim.public_id),
                "order_ref": str(claim.order_ref) if claim.order_ref else None,
                "decision": decision,
                "compensation_applied": False,
                "policy_status": "ODD-03 open; no compensation automation",
            },
        )
        _audit(
            actor_id=staff,
            action="support.doa_claim.decided",
            target_type="DoaClaim",
            target_id=claim.public_id,
            metadata={"decision": decision, "compensation_applied": False},
            reason=_clean(note, 300),
        )
    return record


def request_compensation(*, actor: Any, claim_id: Any, **kwargs: Any) -> None:
    """Explicit refusal surface for compensation actions while ODD-03 is open."""
    _staff_actor(actor, "support.decide")
    raise ConflictError(
        "ODD-03 is open: DOA compensation automation is disabled. No refund, "
        "replacement, store credit, payment reversal, inventory loss, or customer "
        "compensation message is triggered."
    )


def claim_for_customer(customer_ref: Any, claim_id: Any) -> DoaClaim | None:
    try:
        return DoaClaim.objects.filter(
            public_id=_uuid(claim_id, "claim_id"), customer_ref=customer_ref
        ).first()
    except ValidationError:
        return None
