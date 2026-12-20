"""Support and DOA claim read queries with ownership scoping."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l3.support.models import ClaimDecision, DoaClaim, DoaEvidence, SupportTicket, TicketMessage


def _as_uuid(value: Any) -> uuid.UUID:
    return uuid.UUID(str(value))


def list_tickets_for_customer(customer_ref: Any) -> list[SupportTicket]:
    return list(
        SupportTicket.objects.filter(customer_ref=_as_uuid(customer_ref)).order_by("-created_at", "-id")[:100]
    )


def list_claims_for_customer(customer_ref: Any) -> list[DoaClaim]:
    return list(
        DoaClaim.objects.filter(customer_ref=_as_uuid(customer_ref)).order_by("-created_at", "-id")[:100]
    )


def get_claim_for_customer(customer_ref: Any, claim_id: Any) -> DoaClaim | None:
    try:
        return DoaClaim.objects.filter(
            public_id=_as_uuid(claim_id), customer_ref=_as_uuid(customer_ref)
        ).first()
    except ValueError, TypeError:
        return None


def list_all_claims(*, limit: int = 200) -> list[DoaClaim]:
    return list(DoaClaim.objects.all().order_by("-created_at", "-id")[: max(1, min(limit, 500))])


def list_all_tickets(*, limit: int = 200) -> list[SupportTicket]:
    return list(SupportTicket.objects.all().order_by("-created_at", "-id")[: max(1, min(limit, 500))])


def get_claim_for_staff(claim_id: Any) -> DoaClaim | None:
    try:
        return DoaClaim.objects.filter(public_id=_as_uuid(claim_id)).first()
    except ValueError, TypeError:
        return None


def list_evidence(claim: DoaClaim) -> list[DoaEvidence]:
    return list(DoaEvidence.objects.filter(claim=claim).select_related("media_asset").order_by("id"))


def get_evidence(claim: DoaClaim, evidence_id: Any) -> DoaEvidence | None:
    try:
        return (
            DoaEvidence.objects.select_related("media_asset")
            .filter(claim=claim, public_id=_as_uuid(evidence_id))
            .first()
        )
    except ValueError, TypeError:
        return None


def list_decisions(claim: DoaClaim) -> list[ClaimDecision]:
    return list(ClaimDecision.objects.filter(claim=claim).order_by("created_at", "id"))


def list_messages(ticket: SupportTicket) -> list[TicketMessage]:
    return list(TicketMessage.objects.filter(ticket=ticket).order_by("created_at", "id"))
