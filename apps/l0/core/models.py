from __future__ import annotations

import uuid

from django.db import models


class PlatformSetting(models.Model):
    """Key/value platform configuration stored in PostgreSQL.

    Only known keys are read by code. This is not a generic executable
    configuration system.
    """

    key = models.CharField(max_length=128, unique=True)
    value = models.JSONField(default=dict)
    description = models.TextField(blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_platform_setting"
        ordering = ["key"]

    def __str__(self) -> str:
        return self.key


class FeatureFlag(models.Model):
    """Feature flag. Never authorizes access or bypasses financial rules."""

    key = models.CharField(max_length=128, unique=True)
    description = models.TextField(blank=True)
    enabled = models.BooleanField(default=False)
    config = models.JSONField(default=dict, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_feature_flag"
        ordering = ["key"]

    def __str__(self) -> str:
        return self.key


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()
