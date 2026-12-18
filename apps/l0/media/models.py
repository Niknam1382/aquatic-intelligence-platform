from __future__ import annotations

import uuid

from django.db import models


class MediaAsset(models.Model):
    """Provider-neutral media record owned by the media module (ADR-016)."""

    KIND_IMAGE = "image"
    KIND_VIDEO = "video"
    KIND_DOCUMENT = "document"
    KIND_CHOICES = [
        (KIND_IMAGE, "Image"),
        (KIND_VIDEO, "Video"),
        (KIND_DOCUMENT, "Document"),
    ]

    STATUS_PENDING = "pending"
    STATUS_READY = "ready"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_READY, "Ready"),
        (STATUS_REJECTED, "Rejected"),
    ]

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=KIND_IMAGE)
    original_filename = models.CharField(max_length=255)
    storage_key = models.CharField(max_length=512, unique=True)
    mime_type = models.CharField(max_length=64)
    byte_size = models.PositiveBigIntegerField()
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    checksum = models.CharField(max_length=64)
    uploaded_by = models.UUIDField(null=True, blank=True)
    owner_module = models.CharField(max_length=64)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_READY)
    rights_ownership = models.CharField(max_length=64, default="store_owned")
    license_type = models.CharField(max_length=128, blank=True)
    credit = models.CharField(max_length=255, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "media_asset"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=["image", "video", "document"]),
                name="media_asset_kind_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "ready", "rejected"]),
                name="media_asset_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["owner_module", "public_id"], name="media_asset_owner_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.original_filename} [{self.public_id}]"


class MediaAssetTranslation(models.Model):
    asset = models.ForeignKey(MediaAsset, on_delete=models.CASCADE, related_name="translations")
    language_code = models.CharField(max_length=2, choices=[("fa", "Persian"), ("en", "English")])
    alt_text = models.CharField(max_length=255, blank=True)
    caption = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "media_asset_translation"
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "language_code"], name="media_asset_translation_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="media_asset_translation_language_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.asset_id}:{self.language_code}"


class MediaVariant(models.Model):
    """Variant metadata record. Variant generation is deferred to a media worker."""

    asset = models.ForeignKey(MediaAsset, on_delete=models.CASCADE, related_name="variants")
    name = models.CharField(max_length=128)
    storage_key = models.CharField(max_length=512)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    format = models.CharField(max_length=16, blank=True)
    byte_size = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "media_variant"
        ordering = ["asset_id", "name"]
        constraints = [
            models.UniqueConstraint(fields=["asset", "name"], name="media_variant_asset_name_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.asset_id}:{self.name}"


class MediaUsage(models.Model):
    asset = models.ForeignKey(MediaAsset, on_delete=models.PROTECT, related_name="usages")
    module = models.CharField(max_length=64)
    object_type = models.CharField(max_length=64)
    object_id = models.UUIDField()
    field = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "media_usage"
        indexes = [
            models.Index(
                fields=["module", "object_type", "object_id"], name="media_usage_object_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "module", "object_type", "object_id", "field"],
                name="media_usage_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.asset_id}:{self.module}:{self.object_type}:{self.object_id}"
