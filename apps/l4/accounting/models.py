"""Double-entry business accounting ledger (ADR-012).

Journals are append-only: posted entries and lines are never updated or
deleted. Corrections use reversal entries. All monetary amounts are integer
Rial (IRR) and never binary floating point. Tax, retention, revenue
recognition, valuation, and cost allocation policies remain gated by the
open decisions (ODD-04, ODD-11, ODD-23, ODD-24, ODD-25, ODD-26).
"""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q

ACCOUNT_TYPES = [
    ("asset", "Asset"),
    ("liability", "Liability"),
    ("equity", "Equity"),
    ("revenue", "Revenue"),
    ("expense", "Expense"),
]

ENTRY_ORIGINAL = "original"
ENTRY_REVERSAL = "reversal"
ENTRY_TYPE_CHOICES = [(ENTRY_ORIGINAL, "Original"), (ENTRY_REVERSAL, "Reversal")]

EXPENSE_CATEGORIES = [
    ("operating", "Operating"),
    ("rent", "Rent"),
    ("utilities", "Utilities"),
    ("salaries", "Salaries"),
    ("supplies", "Supplies"),
    ("marketing", "Marketing"),
    ("maintenance", "Maintenance"),
    ("other", "Other"),
]

INVOICE_STATUSES = [
    ("recorded", "Recorded"),
    ("verified", "Verified"),
    ("disputed", "Disputed"),
    ("cancelled", "Cancelled"),
]

ISSUE_KINDS = [
    ("missing_cost", "Missing cost"),
    ("payment_not_posted", "Payment capture not posted"),
    ("settlement_not_posted", "Settlement not posted"),
    ("refund_not_posted", "Refund not posted"),
    ("unbalanced_entry", "Unbalanced entry"),
    ("source_mismatch", "Source fact mismatch"),
    ("breeding_cost_unallocated", "Breeding cost unallocated"),
    ("doa_policy_blocked", "DOA policy blocked"),
    ("other", "Other"),
]
ISSUE_STATUSES = [
    ("open", "Open"),
    ("investigating", "Investigating"),
    ("resolved", "Resolved"),
    ("closed", "Closed"),
]

ALERT_METRICS = [
    ("open_reconciliation_issues", "Open reconciliation issues"),
    ("high_severity_issues", "High severity issues"),
    ("missing_cost_issues", "Missing cost issues"),
    ("posted_entries", "Posted entries"),
]


class Account(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=200)
    name_fa = models.CharField(max_length=200, blank=True)
    account_type = models.CharField(max_length=16, choices=ACCOUNT_TYPES)
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    currency_code = models.CharField(max_length=3, default="IRR")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounting_account"
        ordering = ["code"]
        indexes = [models.Index(fields=["account_type", "is_active"], name="accounting_acct_type_idx")]
        constraints = [
            models.CheckConstraint(condition=~models.Q(code=""), name="accounting_account_code_nonempty"),
            models.CheckConstraint(condition=~models.Q(name=""), name="accounting_account_name_nonempty"),
            models.CheckConstraint(
                condition=models.Q(account_type__in=[t for t, _ in ACCOUNT_TYPES]),
                name="accounting_account_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="accounting_account_currency_irr"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class LedgerConfig(models.Model):
    """Single-row functional-currency configuration (CHECK id = 1)."""

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    functional_currency = models.CharField(max_length=3, default="IRR")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "accounting_ledgerconfig"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="accounting_ledgerconfig_single_row"),
            models.CheckConstraint(
                condition=Q(functional_currency="IRR"),
                name="accounting_ledgerconfig_currency_irr",
            ),
        ]


class JournalEntry(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    entry_no = models.BigIntegerField(unique=True, editable=False)
    accounting_date = models.DateField(db_index=True)
    posted_at = models.DateTimeField(auto_now_add=True)
    memo = models.CharField(max_length=500, blank=True)
    source_type = models.CharField(max_length=64)
    source_id = models.CharField(max_length=128)
    external_key = models.CharField(max_length=160)
    entry_type = models.CharField(max_length=16, choices=ENTRY_TYPE_CHOICES, default=ENTRY_ORIGINAL)
    reverses_entry = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversals"
    )
    currency_code = models.CharField(max_length=3, default="IRR")
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounting_journalentry"
        ordering = ["-accounting_date", "-id"]
        indexes = [
            models.Index(fields=["source_type", "source_id"], name="accounting_entry_source_idx"),
            models.Index(fields=["accounting_date", "id"], name="accounting_entry_date_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "source_id", "external_key"],
                name="accounting_entry_source_key_unique",
            ),
            models.CheckConstraint(
                condition=(
                    Q(entry_type="original", reverses_entry__isnull=True)
                    | Q(entry_type="reversal", reverses_entry__isnull=False)
                ),
                name="accounting_entry_reversal_consistent",
            ),
            models.UniqueConstraint(
                fields=["reverses_entry"],
                condition=Q(reverses_entry__isnull=False),
                name="accounting_entry_one_reversal",
            ),
            models.CheckConstraint(condition=Q(currency_code="IRR"), name="accounting_entry_currency_irr"),
        ]

    def __str__(self) -> str:
        return f"JE-{self.entry_no}"


class JournalLine(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    line_no = models.PositiveIntegerField()
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="journal_lines")
    debit_amount_rial = models.BigIntegerField(default=0)
    credit_amount_rial = models.BigIntegerField(default=0)
    currency_code = models.CharField(max_length=3, default="IRR")
    batch_ref = models.UUIDField(null=True, blank=True, db_index=True)
    product_ref = models.UUIDField(null=True, blank=True, db_index=True)
    memo = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "accounting_journalline"
        ordering = ["entry_id", "line_no"]
        indexes = [
            models.Index(fields=["account", "entry"], name="accounting_line_account_idx"),
            models.Index(fields=["entry", "line_no"], name="accounting_line_entry_no_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["entry", "line_no"], name="accounting_line_entry_line_unique"),
            models.CheckConstraint(
                condition=Q(debit_amount_rial__gte=0) & Q(credit_amount_rial__gte=0),
                name="accounting_line_amounts_nonneg",
            ),
            models.CheckConstraint(
                condition=(
                    Q(debit_amount_rial__gt=0, credit_amount_rial=0)
                    | Q(credit_amount_rial__gt=0, debit_amount_rial=0)
                ),
                name="accounting_line_one_side_positive",
            ),
            models.CheckConstraint(condition=Q(currency_code="IRR"), name="accounting_line_currency_irr"),
        ]


class Expense(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    category = models.CharField(max_length=24, choices=EXPENSE_CATEGORIES)
    expense_date = models.DateField()
    amount_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    description = models.CharField(max_length=500)
    supplier_ref = models.CharField(max_length=200, blank=True)
    invoice_ref = models.CharField(max_length=200, blank=True)
    evidence_asset_ref = models.UUIDField(null=True, blank=True)
    credit_account_code = models.CharField(max_length=32, default="1000")
    recorded_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounting_expense"
        ordering = ["-expense_date", "-id"]
        indexes = [models.Index(fields=["expense_date"], name="accounting_expense_date_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gte=1), name="accounting_expense_amount_positive"
            ),
            models.CheckConstraint(condition=Q(currency_code="IRR"), name="accounting_expense_currency_irr"),
            models.CheckConstraint(
                condition=Q(category__in=[c for c, _ in EXPENSE_CATEGORIES]),
                name="accounting_expense_category_valid",
            ),
        ]


class SupplierInvoice(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    invoice_no = models.CharField(max_length=128)
    supplier_ref = models.CharField(max_length=200)
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    amount_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    description = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=16, choices=INVOICE_STATUSES, default="recorded")
    recorded_by = models.UUIDField(null=True, blank=True)
    verified_by = models.UUIDField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounting_supplierinvoice"
        ordering = ["-invoice_date", "-id"]
        indexes = [models.Index(fields=["status", "invoice_date"], name="accounting_invoice_status_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["supplier_ref", "invoice_no"], name="accounting_invoice_supplier_no_unique"
            ),
            models.CheckConstraint(
                condition=Q(amount_rial__gte=1), name="accounting_invoice_amount_positive"
            ),
            models.CheckConstraint(condition=Q(currency_code="IRR"), name="accounting_invoice_currency_irr"),
            models.CheckConstraint(
                condition=Q(status__in=[s for s, _ in INVOICE_STATUSES]),
                name="accounting_invoice_status_valid",
            ),
        ]


class AccountingReconciliationIssue(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    kind = models.CharField(max_length=40, choices=ISSUE_KINDS)
    severity = models.CharField(max_length=12, default="medium")
    status = models.CharField(max_length=16, choices=ISSUE_STATUSES, default="open")
    source_type = models.CharField(max_length=64)
    source_id = models.CharField(max_length=128)
    description = models.CharField(max_length=500)
    details = models.JSONField(default=dict, blank=True)
    resolution_note = models.CharField(max_length=1000, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounting_reconciliationissue"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "kind"], name="accounting_issue_status_idx"),
            models.Index(fields=["source_type", "source_id"], name="accounting_issue_source_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=[k for k, _ in ISSUE_KINDS]),
                name="accounting_issue_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=[s for s, _ in ISSUE_STATUSES]),
                name="accounting_issue_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(severity__in=["info", "low", "medium", "high"]),
                name="accounting_issue_severity_valid",
            ),
        ]


class PeriodSnapshot(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    label = models.CharField(max_length=120, blank=True)
    period_start = models.DateField()
    period_end = models.DateField()
    trial_balance = models.JSONField(default=dict, blank=True)
    profit_and_loss = models.JSONField(default=dict, blank=True)
    cash_flow = models.JSONField(default=dict, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounting_periodsnapshot"
        ordering = ["-period_end", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["period_start", "period_end"], name="accounting_snapshot_period_unique"
            ),
            models.CheckConstraint(
                condition=Q(period_end__gte=models.F("period_start")),
                name="accounting_snapshot_dates_ordered",
            ),
        ]


class AlertRule(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200)
    metric = models.CharField(max_length=48, choices=ALERT_METRICS)
    threshold_value = models.BigIntegerField()
    enabled = models.BooleanField(default=False)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounting_alertrule"
        constraints = [
            models.CheckConstraint(
                condition=Q(threshold_value__gte=0), name="accounting_alertrule_threshold_nonneg"
            ),
            models.CheckConstraint(
                condition=Q(metric__in=[m for m, _ in ALERT_METRICS]),
                name="accounting_alertrule_metric_valid",
            ),
        ]


class Alert(models.Model):
    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    rule = models.ForeignKey(
        AlertRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="alerts"
    )
    alert_type = models.CharField(max_length=64)
    severity = models.CharField(max_length=12, default="medium")
    message = models.CharField(max_length=500)
    status = models.CharField(max_length=16, default="open")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "accounting_alert"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "severity"], name="accounting_alert_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["open", "acknowledged", "resolved"]),
                name="accounting_alert_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(severity__in=["info", "low", "medium", "high"]),
                name="accounting_alert_severity_valid",
            ),
        ]
