"""Payments data model following ADR-011 and A0.5.

payments owns provider configuration, PaymentIntent, PaymentAttempt, provider
settlement facts, reconciliation issues, and minimal callback receipts.
PaymentAttempt rows are created or claimed only by payments.services.initiate.
"""

from __future__ import annotations

import uuid

from django.db import models

ATTEMPT_INITIATED = "initiated"
ATTEMPT_REDIRECTED = "redirected"
ATTEMPT_VERIFICATION_PENDING = "verification_pending"
ATTEMPT_UNKNOWN = "unknown"
ATTEMPT_CAPTURED = "captured"
ATTEMPT_FAILED = "failed"
ATTEMPT_EXPIRED = "expired"
ATTEMPT_AMOUNT_MISMATCH = "amount_mismatch"
ATTEMPT_REVERSED = "reversed"
ATTEMPT_STATUS_CHOICES = [
    (ATTEMPT_INITIATED, "Initiated"),
    (ATTEMPT_REDIRECTED, "Redirected"),
    (ATTEMPT_VERIFICATION_PENDING, "Verification pending"),
    (ATTEMPT_UNKNOWN, "Unknown"),
    (ATTEMPT_CAPTURED, "Captured"),
    (ATTEMPT_FAILED, "Failed"),
    (ATTEMPT_EXPIRED, "Expired"),
    (ATTEMPT_AMOUNT_MISMATCH, "Amount mismatch"),
    (ATTEMPT_REVERSED, "Reversed"),
]
ATTEMPT_STATUS_VALUES = [value for value, _label in ATTEMPT_STATUS_CHOICES]
ATTEMPT_UNRESOLVED = [
    ATTEMPT_INITIATED,
    ATTEMPT_REDIRECTED,
    ATTEMPT_VERIFICATION_PENDING,
    ATTEMPT_UNKNOWN,
    ATTEMPT_AMOUNT_MISMATCH,
]
ATTEMPT_TERMINAL = [ATTEMPT_FAILED, ATTEMPT_EXPIRED, ATTEMPT_REVERSED]

INTENT_CREATED = "created"
INTENT_INITIATION_PENDING = "initiation_pending"
INTENT_AWAITING_PAYMENT = "awaiting_payment"
INTENT_VERIFICATION_PENDING = "verification_pending"
INTENT_UNRESOLVED = "unresolved"
INTENT_CAPTURED = "captured"
INTENT_FAILED = "failed"
INTENT_EXPIRED = "expired"
INTENT_CANCELLED = "cancelled"
INTENT_STATUS_CHOICES = [
    (INTENT_CREATED, "Created"),
    (INTENT_INITIATION_PENDING, "Initiation pending"),
    (INTENT_AWAITING_PAYMENT, "Awaiting payment"),
    (INTENT_VERIFICATION_PENDING, "Verification pending"),
    (INTENT_UNRESOLVED, "Unresolved"),
    (INTENT_CAPTURED, "Captured"),
    (INTENT_FAILED, "Failed"),
    (INTENT_EXPIRED, "Expired"),
    (INTENT_CANCELLED, "Cancelled"),
]
INTENT_STATUS_VALUES = [value for value, _label in INTENT_STATUS_CHOICES]

SETTLEMENT_RECORDED = "recorded"
SETTLEMENT_RECONCILED = "reconciled"
SETTLEMENT_DISPUTED = "disputed"
SETTLEMENT_STATUS_CHOICES = [
    (SETTLEMENT_RECORDED, "Recorded"),
    (SETTLEMENT_RECONCILED, "Reconciled"),
    (SETTLEMENT_DISPUTED, "Disputed"),
]


class PaymentProvider(models.Model):
    code = models.CharField(max_length=32, unique=True)
    display_name = models.CharField(max_length=120)
    enabled = models.BooleanField(default=False)
    environment = models.CharField(
        max_length=16,
        choices=[("sandbox", "Sandbox"), ("live", "Live")],
        default="sandbox",
    )
    priority = models.PositiveIntegerField(default=100)
    currency_code = models.CharField(max_length=3, default="IRR")
    config = models.JSONField(default=dict, blank=True)
    auto_verify_expected = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments_paymentprovider"
        ordering = ["priority", "code"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(code=""), name="payments_provider_code_nonempt"),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="payments_provider_currency_irr"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({'enabled' if self.enabled else 'disabled'})"


class PaymentIntent(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    order_ref = models.UUIDField(unique=True, help_text="Opaque orders.Order.public_id.")
    amount_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    status = models.CharField(
        max_length=24, choices=INTENT_STATUS_CHOICES, default=INTENT_CREATED, db_index=True
    )
    idempotency_key = models.CharField(max_length=96, unique=True)
    provider_code = models.CharField(max_length=32)
    captured_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments_paymentintent"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "created_at"], name="payments_intent_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_rial__gte=1), name="payments_intent_amount_positiv"
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="payments_intent_currency_irr"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=INTENT_STATUS_VALUES),
                name="payments_intent_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(provider_code=""), name="payments_intent_provider_nonem"
            ),
            models.CheckConstraint(
                condition=~models.Q(idempotency_key=""), name="payments_intent_key_nonempty"
            ),
        ]

    def __str__(self) -> str:
        return f"Intent {self.public_id} ({self.status})"


class PaymentAttempt(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    intent = models.ForeignKey(PaymentIntent, on_delete=models.PROTECT, related_name="attempts")
    attempt_no = models.PositiveIntegerField()
    provider_code = models.CharField(max_length=32)
    idempotency_key = models.CharField(max_length=96, unique=True)
    # NULL means no provider authority was received; empty string is not a valid authority.
    provider_reference = models.CharField(max_length=128, null=True, blank=True)  # noqa: DJ001
    provider_amount = models.PositiveBigIntegerField()
    provider_currency = models.CharField(max_length=3, default="IRR")
    provider_order_id = models.UUIDField(default=uuid.uuid4)
    amount_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    status = models.CharField(
        max_length=24, choices=ATTEMPT_STATUS_CHOICES, default=ATTEMPT_INITIATED, db_index=True
    )
    verification_claimed_at = models.DateTimeField(null=True, blank=True)
    verification_claim_token = models.CharField(max_length=64, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_reason = models.CharField(max_length=255, blank=True)
    captured_amount_rial = models.PositiveBigIntegerField(null=True, blank=True)
    ref_id = models.CharField(max_length=128, blank=True)
    fee_rial = models.PositiveBigIntegerField(null=True, blank=True)
    raw_metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments_paymentattempt"
        ordering = ["intent_id", "attempt_no", "id"]
        indexes = [
            models.Index(fields=["intent", "status"], name="payments_attempt_intent_st_idx"),
            models.Index(fields=["status", "created_at"], name="payments_attempt_status_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["intent"],
                condition=models.Q(
                    status__in=[
                        "initiated",
                        "redirected",
                        "verification_pending",
                        "unknown",
                        "amount_mismatch",
                    ]
                ),
                name="payments_attempt_one_unresolved",
            ),
            models.UniqueConstraint(fields=["intent", "attempt_no"], name="payments_attempt_intent_no_uni"),
            models.UniqueConstraint(
                fields=["provider_code", "provider_reference"],
                condition=models.Q(provider_reference__isnull=False),
                name="payments_attempt_provider_ref_",
            ),
            models.CheckConstraint(
                condition=models.Q(attempt_no__gte=1), name="payments_attempt_no_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(amount_rial__gte=1), name="payments_attempt_amount_positi"
            ),
            models.CheckConstraint(
                condition=models.Q(provider_amount__gte=1), name="payments_attempt_provider_amou"
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="payments_attempt_currency_irr"
            ),
            models.CheckConstraint(
                condition=models.Q(provider_currency="IRR"),
                name="payments_attempt_provider_curr",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=ATTEMPT_STATUS_VALUES),
                name="payments_attempt_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(provider_code=""), name="payments_attempt_provider_none"
            ),
            models.CheckConstraint(
                condition=~models.Q(idempotency_key=""), name="payments_attempt_key_nonempty"
            ),
            models.CheckConstraint(
                condition=~models.Q(status="captured")
                | (
                    models.Q(captured_amount_rial__isnull=False)
                    & models.Q(captured_amount_rial=models.F("amount_rial"))
                ),
                name="payments_attempt_captured_amou",
            ),
        ]

    def __str__(self) -> str:
        return f"Attempt {self.public_id} ({self.status})"


class PaymentSettlement(models.Model):
    """Provider settlement fact owned by payments; accounting posts it later."""

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    provider_code = models.CharField(max_length=32)
    settlement_reference = models.CharField(max_length=128)
    settlement_date = models.DateField()
    gross_amount_rial = models.PositiveBigIntegerField()
    fee_amount_rial = models.PositiveBigIntegerField(default=0)
    net_amount_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    status = models.CharField(
        max_length=16, choices=SETTLEMENT_STATUS_CHOICES, default=SETTLEMENT_RECORDED
    )
    imported_by = models.UUIDField(null=True, blank=True)
    evidence_ref = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payments_paymentsettlement"
        ordering = ["-settlement_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider_code", "settlement_reference"],
                name="payments_settlement_provider_r",
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="payments_settlement_currency_i"
            ),
            models.CheckConstraint(
                condition=models.Q(fee_amount_rial__lte=models.F("gross_amount_rial")),
                name="payments_settlement_fee_within",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    net_amount_rial=models.F("gross_amount_rial") - models.F("fee_amount_rial")
                ),
                name="payments_settlement_net_formul",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["recorded", "reconciled", "disputed"]),
                name="payments_settlement_status_val",
            ),
            models.CheckConstraint(
                condition=~models.Q(provider_code="") & ~models.Q(settlement_reference=""),
                name="payments_settlement_identifier",
            ),
        ]

    def __str__(self) -> str:
        return f"Settlement {self.provider_code}/{self.settlement_reference}"


class PaymentReconciliationIssue(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    intent = models.ForeignKey(
        PaymentIntent, on_delete=models.PROTECT, related_name="reconciliation_issues"
    )
    attempt = models.ForeignKey(
        PaymentAttempt,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reconciliation_issues",
    )
    kind = models.CharField(max_length=64)
    priority = models.CharField(
        max_length=16, choices=[("high", "High"), ("normal", "Normal")], default="normal"
    )
    status = models.CharField(
        max_length=16, choices=[("open", "Open"), ("resolved", "Resolved")], default="open"
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution = models.CharField(max_length=64, blank=True)
    operator_id = models.UUIDField(null=True, blank=True)
    evidence_ref = models.CharField(max_length=255, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        db_table = "payments_reconciliationissue"
        ordering = ["-opened_at", "-id"]
        indexes = [models.Index(fields=["status", "priority"], name="payments_issue_status_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(kind=""), name="payments_issue_kind_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["open", "resolved"]),
                name="payments_issue_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=["high", "normal"]),
                name="payments_issue_priority_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Issue {self.public_id}"


class ProviderCallbackLog(models.Model):
    """Minimal callback receipt: no card data, no raw personal payloads."""

    id = models.BigAutoField(primary_key=True)
    provider_code = models.CharField(max_length=32)
    received_at = models.DateTimeField(auto_now_add=True)
    correlated_attempt = models.ForeignKey(
        PaymentAttempt,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="callback_logs",
    )
    outcome = models.CharField(max_length=32)
    reason = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "payments_providercallbacklog"
        ordering = ["-received_at", "-id"]
        indexes = [models.Index(fields=["provider_code", "outcome"], name="payments_callback_outcome_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(outcome=""), name="payments_callback_outcome_none"),
        ]

    def __str__(self) -> str:
        return f"Callback {self.provider_code}/{self.outcome}"
