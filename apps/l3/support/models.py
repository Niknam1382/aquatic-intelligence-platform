"""Support tickets and DOA claim intake.

Support owns claims, evidence records, review records, and ticket messages.
It does not own orders, shipping, payments, inventory, or accounting data.
No compensation automation exists while ODD-03 is open.
"""

from __future__ import annotations

import uuid

from django.db import models

TICKET_STATUSES = [
    ("open", "Open"),
    ("pending", "Pending"),
    ("resolved", "Resolved"),
    ("closed", "Closed"),
]

CLAIM_STATUSES = [
    ("submitted", "Submitted"),
    ("under_review", "Under review"),
    ("info_requested", "Information requested"),
    ("reviewed", "Reviewed"),
    ("withdrawn", "Withdrawn"),
    ("closed", "Closed"),
]

DECISION_CHOICES = [
    ("review_noted", "Review noted"),
    ("request_more_info", "Request more information"),
    ("close_no_action", "Close with no action"),
    ("close_withdrawn", "Close as withdrawn"),
]


class SupportTicket(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    customer_ref = models.UUIDField(db_index=True)
    subject = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    order_ref = models.UUIDField(null=True, blank=True, db_index=True)
    priority = models.CharField(max_length=16, default="normal")
    status = models.CharField(max_length=16, choices=TICKET_STATUSES, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "support_ticket"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["customer_ref", "status"], name="support_ticket_customer_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(subject=""), name="support_ticket_subject_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["open", "pending", "resolved", "closed"]),
                name="support_ticket_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=["normal", "high"]),
                name="support_ticket_priority_valid",
            ),
        ]


class TicketMessage(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    ticket = models.ForeignKey(SupportTicket, on_delete=models.PROTECT, related_name="messages")
    author_ref = models.UUIDField(null=True, blank=True)
    author_type = models.CharField(max_length=16, default="customer")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "support_ticketmessage"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["ticket", "created_at"], name="support_message_ticket_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(body=""), name="support_message_body_nonempty"),
            models.CheckConstraint(
                condition=models.Q(author_type__in=["customer", "staff", "system"]),
                name="support_message_author_type_valid",
            ),
        ]


class DoaClaim(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    claim_no = models.CharField(max_length=32, unique=True)
    customer_ref = models.UUIDField(db_index=True)
    ticket = models.ForeignKey(
        SupportTicket, on_delete=models.PROTECT, null=True, blank=True, related_name="claims"
    )
    order_ref = models.UUIDField(null=True, blank=True, db_index=True)
    order_line_ref = models.UUIDField(null=True, blank=True)
    # Opaque placeholder only; shipping module is not implemented, so no real
    # ShipmentItem reference is supported yet (A7-01 dependency audit blocker).
    shipment_item_ref = models.UUIDField(null=True, blank=True)
    reported_condition = models.CharField(max_length=200)
    reported_issue_date = models.DateField()
    description = models.TextField()
    status = models.CharField(max_length=16, choices=CLAIM_STATUSES, default="submitted")
    internal_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "support_doaclaim"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer_ref", "created_at"], name="support_claim_customer_idx"),
            models.Index(fields=["status", "created_at"], name="support_claim_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(reported_condition=""), name="support_claim_condition_nonempty"
            ),
            models.CheckConstraint(condition=~models.Q(description=""), name="support_claim_desc_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=[s for s, _ in CLAIM_STATUSES]),
                name="support_claim_status_valid",
            ),
        ]


class DoaEvidence(models.Model):
    """Private claim evidence linked to one media asset; never public."""

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    claim = models.ForeignKey(DoaClaim, on_delete=models.PROTECT, related_name="evidence")
    media_asset = models.ForeignKey("media.MediaAsset", on_delete=models.PROTECT, related_name="doa_evidence")
    original_filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=64)
    byte_size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "support_doaevidence"
        ordering = ["id"]
        indexes = [models.Index(fields=["claim", "created_at"], name="support_evidence_claim_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(sha256=""), name="support_evidence_sha_nonempty"),
        ]


class ClaimDecision(models.Model):
    """Auditable human review record. Never triggers compensation by itself."""

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    claim = models.ForeignKey(DoaClaim, on_delete=models.PROTECT, related_name="decisions")
    decision = models.CharField(max_length=24, choices=DECISION_CHOICES)
    note = models.TextField(blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    compensation_applied = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "support_claimdecision"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["claim", "created_at"], name="support_decision_claim_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(decision__in=[d for d, _ in DECISION_CHOICES]),
                name="support_decision_value_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(compensation_applied=False),
                name="support_decision_no_auto_compensation",
            ),
        ]
