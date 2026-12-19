"""SEO growth intelligence models: GSC connections, metrics, suggestions, redirects."""

from __future__ import annotations

import uuid

from django.db import models

SUGGESTION_CATEGORIES = [
    ("metadata", "Metadata"),
    ("content", "Content"),
    ("technical", "Technical"),
    ("internal_linking", "Internal linking"),
]


class GscConnection(models.Model):
    STATUS_PENDING = "pending"
    STATUS_CONNECTED = "connected"
    STATUS_REVOKED = "revoked"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONNECTED, "Connected"),
        (STATUS_REVOKED, "Revoked"),
        (STATUS_ERROR, "Error"),
    ]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    site_url = models.CharField(max_length=300)
    access_token_encrypted = models.TextField(blank=True)
    refresh_token_encrypted = models.TextField(blank=True)
    scopes = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    connected_by = models.UUIDField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "seo_gsc_connection"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(site_url=""), name="seo_gsc_site_nonempty"),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "connected", "revoked", "error"]),
                name="seo_gsc_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"GSC {self.site_url} ({self.status})"

    @property
    def has_tokens(self) -> bool:
        return bool(self.access_token_encrypted or self.refresh_token_encrypted)


class GscMetric(models.Model):
    connection = models.ForeignKey(GscConnection, on_delete=models.CASCADE, related_name="metrics")
    date = models.DateField()
    query = models.CharField(max_length=400, blank=True)
    page = models.CharField(max_length=400, blank=True)
    country = models.CharField(max_length=8, blank=True)
    device = models.CharField(max_length=16, blank=True)
    clicks = models.PositiveIntegerField(default=0)
    impressions = models.PositiveIntegerField(default=0)
    ctr = models.FloatField(default=0.0)
    position = models.FloatField(default=0.0)
    synced_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"GscMetric {self.pk}"

    class Meta:
        db_table = "seo_gsc_metric"
        ordering = ["-date", "-impressions", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "date", "query", "page", "country", "device"],
                name="seo_gsc_metric_unique_row",
            ),
        ]
        indexes = [
            models.Index(fields=["connection", "date"], name="seo_gsc_metric_date_idx"),
            models.Index(fields=["query"], name="seo_gsc_metric_query_idx"),
        ]


class GscSyncRun(models.Model):
    STATUS_RUNNING = "running"
    STATUS_SUCCEEDED = "succeeded"
    STATUS_FAILED = "failed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    connection = models.ForeignKey(GscConnection, on_delete=models.CASCADE, related_name="sync_runs")
    idempotency_key = models.CharField(max_length=120, unique=True)
    status = models.CharField(
        max_length=16,
        choices=[
            (STATUS_RUNNING, "Running"),
            (STATUS_SUCCEEDED, "Succeeded"),
            (STATUS_FAILED, "Failed"),
        ],
        default=STATUS_RUNNING,
    )
    start_date = models.DateField()
    end_date = models.DateField()
    pages_fetched = models.PositiveIntegerField(default=0)
    rows_fetched = models.PositiveIntegerField(default=0)
    error_message = models.CharField(max_length=300, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"GscSyncRun {self.pk}"

    class Meta:
        db_table = "seo_gsc_syncrun"
        ordering = ["-started_at", "-id"]


class SeoSuggestion(models.Model):
    STATUS_SUGGESTED = "suggested"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_APPLIED = "applied"
    STATUS_CHOICES = [
        (STATUS_SUGGESTED, "Suggested"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_APPLIED, "Applied"),
    ]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    entity_type = models.CharField(max_length=20)
    entity_id = models.CharField(max_length=64)
    language = models.CharField(max_length=2, default="fa")
    category = models.CharField(max_length=24, choices=SUGGESTION_CATEGORIES)
    issue = models.CharField(max_length=300)
    why_it_matters = models.TextField()
    proposed_change = models.JSONField(default=dict, blank=True)
    expected_benefit = models.TextField(blank=True)
    evidence = models.JSONField(default=dict, blank=True)
    source = models.CharField(
        max_length=16, choices=[("audit", "Deterministic audit"), ("ai", "AI suggestion")], default="audit"
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_SUGGESTED, db_index=True)
    created_by = models.UUIDField(null=True, blank=True)
    approver = models.UUIDField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    application_result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "seo_suggestion"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "category"], name="seo_suggestion_status_idx"),
            models.Index(fields=["entity_type", "entity_id"], name="seo_suggestion_entity_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["suggested", "approved", "rejected", "applied"]),
                name="seo_suggestion_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(source__in=["audit", "ai"]), name="seo_suggestion_source_valid"
            ),
            models.CheckConstraint(
                condition=~models.Q(why_it_matters="") & ~models.Q(issue="") & ~models.Q(expected_benefit=""),
                name="seo_suggestion_explanation_nonempty",
            ),
            models.CheckConstraint(
                condition=~models.Q(status__in=["approved", "applied"]) | models.Q(approver__isnull=False),
                name="seo_suggestion_approved_requires_approver",
            ),
        ]

    def __str__(self) -> str:
        return f"Suggestion {self.public_id} [{self.status}]"


class SeoRedirect(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    from_path = models.CharField(max_length=400, unique=True)
    to_path = models.CharField(max_length=400)
    status_code = models.PositiveSmallIntegerField(default=301)
    entity_type = models.CharField(max_length=20, blank=True)
    entity_id = models.CharField(max_length=64, blank=True)
    suggestion = models.ForeignKey(
        SeoSuggestion, null=True, blank=True, on_delete=models.SET_NULL, related_name="redirects"
    )
    is_active = models.BooleanField(default=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"SeoRedirect {self.pk}"

    class Meta:
        db_table = "seo_redirect"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status_code__in=[301, 302]), name="seo_redirect_status_valid"
            ),
            models.CheckConstraint(
                condition=~models.Q(from_path="") & ~models.Q(to_path=""),
                name="seo_redirect_paths_nonempty",
            ),
            models.CheckConstraint(
                condition=~models.Q(from_path=models.F("to_path")), name="seo_redirect_not_self"
            ),
        ]
