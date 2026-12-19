"""AI gateway configuration, conversations, usage, and RAG chunks (ADR-014, ADR-020).

No plaintext provider secret is stored here: keys are encrypted with
`apps.l0.core.crypto` and never returned by any query or template.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

WORKFLOWS = (
    "aquatic_expert",
    "shopping",
    "aquarium_advisor",
    "order_assistant",
)
WORKFLOW_CHOICES = [(code, code.replace("_", " ").title()) for code in WORKFLOWS]

SOURCE_TYPES = (
    "knowledge",
    "species",
    "product",
    "store_page",
    "aquarium",
    "order",
)
SOURCE_TYPE_CHOICES = [(code, code.replace("_", " ").title()) for code in SOURCE_TYPES]

MESSAGE_USER = "user"
MESSAGE_ASSISTANT = "assistant"


class AIProviderConfig(models.Model):
    """Owner-managed provider configuration. The API key is write-only."""

    code = models.SlugField(max_length=32, unique=True, default="primary")
    provider_name = models.CharField(max_length=120, default="OpenAI-compatible")
    base_url = models.CharField(max_length=300, blank=True)
    key_encrypted = models.TextField(blank=True)
    model = models.CharField(max_length=120, blank=True)
    enabled = models.BooleanField(default=False)
    kill_switch = models.BooleanField(default=False)
    daily_token_quota = models.PositiveBigIntegerField(default=200000)
    per_conversation_token_limit = models.PositiveIntegerField(default=12000)
    timeout_seconds = models.PositiveIntegerField(default=20)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "assistant_providerconfig"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(timeout_seconds__gte=1, timeout_seconds__lte=120),
                name="assistant_provider_timeout_bounds",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({'enabled' if self.enabled and not self.kill_switch else 'disabled'})"

    @property
    def has_key(self) -> bool:
        return bool(self.key_encrypted)


class AIWorkflowConfig(models.Model):
    code = models.CharField(max_length=40, unique=True, choices=WORKFLOW_CHOICES)
    enabled = models.BooleanField(default=True)
    allowed_sources = models.JSONField(default=list)
    max_context_chunks = models.PositiveIntegerField(default=5)
    max_output_tokens = models.PositiveIntegerField(default=500)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "assistant_workflowconfig"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(max_context_chunks__gte=1, max_context_chunks__lte=12),
                name="assistant_workflow_chunks_bounds",
            ),
            models.CheckConstraint(
                condition=models.Q(max_output_tokens__gte=50, max_output_tokens__lte=2000),
                name="assistant_workflow_tokens_bounds",
            ),
        ]

    def __str__(self) -> str:
        return self.code


class AIConversation(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="ai_conversations",
    )
    guest_token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    workflow = models.CharField(max_length=40, choices=WORKFLOW_CHOICES, default="aquatic_expert")
    language = models.CharField(max_length=2, default="fa")
    status = models.CharField(
        max_length=16,
        choices=[("active", "Active"), ("claimed", "Claimed"), ("deleted", "Deleted")],
        default="active",
    )
    message_count = models.PositiveIntegerField(default=0)
    guest_message_count = models.PositiveIntegerField(default=0)
    claimed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "assistant_conversation"
        ordering = ["-updated_at", "-id"]
        indexes = [
            models.Index(fields=["owner", "-updated_at"], name="assistant_conv_owner_idx"),
            models.Index(fields=["guest_token_hash"], name="assistant_conv_guest_idx"),
        ]

    def __str__(self) -> str:
        return f"Conversation {self.public_id}"


class AIConversationClaimToken(models.Model):
    """One-time claim token: only the SHA-256 hash is stored."""

    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name="claim_tokens")
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    used_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AIConversationClaimToken {self.pk}"

    class Meta:
        db_table = "assistant_claimtoken"
        ordering = ["id"]


class AIMessage(models.Model):
    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=16, choices=[(MESSAGE_USER, "User"), (MESSAGE_ASSISTANT, "Assistant")])
    content = models.TextField()
    citations = models.JSONField(default=list, blank=True)
    provider_metadata = models.JSONField(default=dict, blank=True)
    error_state = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AIMessage {self.pk}"

    class Meta:
        db_table = "assistant_message"
        ordering = ["id"]
        indexes = [models.Index(fields=["conversation", "id"], name="assistant_message_conv_idx")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(content=""), name="assistant_message_content_nonempty"
            ),
        ]


class AIUsageRecord(models.Model):
    conversation = models.ForeignKey(
        AIConversation, null=True, blank=True, on_delete=models.SET_NULL, related_name="usage_records"
    )
    provider_code = models.CharField(max_length=32, default="primary")
    workflow = models.CharField(max_length=40)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    success = models.BooleanField(default=True)
    error_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"AIUsageRecord {self.pk}"

    class Meta:
        db_table = "assistant_usagerecord"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["created_at"], name="assistant_usage_created_idx")]


class AIProviderStatus(models.Model):
    provider_code = models.CharField(max_length=32, unique=True, default="primary")
    healthy = models.BooleanField(default=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    circuit_open_until = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_failure_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"AIProviderStatus {self.pk}"

    class Meta:
        db_table = "assistant_providerstatus"


class KnowledgeChunk(models.Model):
    """Permission-tagged retrieval chunk. Permission fields are filtered in SQL."""

    source_type = models.CharField(max_length=16, choices=SOURCE_TYPE_CHOICES)
    source_id = models.UUIDField()
    language = models.CharField(max_length=2, default="fa")
    visibility = models.CharField(
        max_length=16,
        choices=[("public", "Public"), ("private", "Private")],
        default="public",
    )
    permission_scope = models.CharField(max_length=80, default="public", db_index=True)
    permission_owner_ref = models.UUIDField(null=True, blank=True, db_index=True)
    title = models.CharField(max_length=300)
    content = models.TextField()
    content_hash = models.CharField(max_length=64)
    search_text = models.TextField(default="")
    url = models.CharField(max_length=400, blank=True)
    chunk_index = models.PositiveIntegerField(default=0)
    source_version = models.PositiveIntegerField(default=1)
    source_updated_at = models.DateTimeField(null=True, blank=True)
    indexed_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"KnowledgeChunk {self.pk}"

    class Meta:
        db_table = "assistant_knowledgechunk"
        ordering = ["source_type", "source_id", "language", "chunk_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "source_id", "language", "chunk_index"],
                name="assistant_chunk_source_lang_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(visibility__in=["public", "private"]),
                name="assistant_chunk_visibility_valid",
            ),
            models.CheckConstraint(
                condition=~(models.Q(visibility="public") & ~models.Q(permission_scope="public")),
                name="assistant_chunk_public_scope_public",
            ),
        ]
        indexes = [
            models.Index(
                fields=["visibility", "permission_scope", "language"], name="assistant_chunk_scope_idx"
            ),
            models.Index(fields=["source_type", "source_id"], name="assistant_chunk_source_idx"),
            models.Index(fields=["permission_owner_ref"], name="assistant_chunk_owner_idx"),
        ]
