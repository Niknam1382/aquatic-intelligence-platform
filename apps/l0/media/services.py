"""Media upload and usage services."""

from __future__ import annotations

import contextlib
import hashlib
import uuid
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.l0.core import hooks
from apps.l0.core.errors import ValidationError
from apps.l0.media.models import MediaAsset, MediaAssetTranslation, MediaUsage
from apps.l0.media.storage import get_storage
from apps.l0.media.validation import (
    MediaValidationError,
    normalize_image_bytes,
    sanitize_filename,
)

SUPPORTED_KINDS = {"image"}


def _max_bytes() -> int:
    return int(getattr(settings, "AIP_MEDIA_MAX_UPLOAD_BYTES", 5 * 1024 * 1024))


def store_upload(
    *,
    uploaded_file: Any,
    owner_module: str,
    kind: str = MediaAsset.KIND_IMAGE,
    uploaded_by: uuid.UUID | str | None = None,
    rights: dict[str, Any] | None = None,
    alt_texts: dict[str, dict[str, str]] | None = None,
) -> MediaAsset:
    """Validate and store an uploaded file, returning a ready MediaAsset.

    Authorization is enforced by the calling module (catalog) before this
    function runs. Provider-specific configuration stays out of callers.
    """
    if kind not in SUPPORTED_KINDS:
        raise ValidationError("Only image uploads are supported in this stage.")
    if not getattr(uploaded_file, "read", None):
        raise ValidationError("A file is required.")
    limit = _max_bytes()
    try:
        data = uploaded_file.read(limit + 1)
    except Exception as exc:
        raise ValidationError("Uploaded file could not be read.") from exc
    if not data:
        raise ValidationError("Uploaded file is empty.")
    if len(data) > limit:
        raise ValidationError(f"Uploaded file exceeds the {limit} byte limit.")
    try:
        filename = sanitize_filename(getattr(uploaded_file, "name", "upload"))
        data, mime_type, extension, width, height = normalize_image_bytes(data)
    except MediaValidationError as exc:
        raise ValidationError(str(exc)) from exc

    asset_public_id = uuid.uuid4()
    actor_uuid = uuid.UUID(str(uploaded_by)) if uploaded_by else None
    safe_owner = "".join(ch for ch in owner_module if ch.isalnum() or ch == "_")[:32] or "media"
    storage_key = f"{safe_owner}/{asset_public_id}.{extension}"
    checksum = hashlib.sha256(data).hexdigest()
    rights = rights or {}
    storage = get_storage()
    try:
        storage.save(storage_key, data)
    except Exception as exc:
        raise ValidationError("Uploaded file could not be stored.") from exc

    try:
        with transaction.atomic():
            asset = MediaAsset.objects.create(
                public_id=asset_public_id,
                kind=kind,
                original_filename=filename,
                storage_key=storage_key,
                mime_type=mime_type,
                byte_size=len(data),
                width=width,
                height=height,
                checksum=checksum,
                uploaded_by=actor_uuid,
                owner_module=owner_module[:64],
                status=MediaAsset.STATUS_READY,
                rights_ownership=str(rights.get("ownership", "store_owned"))[:64],
                license_type=str(rights.get("license_type", ""))[:128],
                credit=str(rights.get("credit", ""))[:255],
                expires_at=rights.get("expires_at"),
                created_at=timezone.now(),
            )
            for language, texts in (alt_texts or {}).items():
                if language not in {"fa", "en"}:
                    continue
                MediaAssetTranslation.objects.create(
                    asset=asset,
                    language_code=language,
                    alt_text=str(texts.get("alt_text", ""))[:255],
                    caption=str(texts.get("caption", ""))[:500],
                )
            hooks.emit_audit(
                actor_type="user" if actor_uuid else "system",
                actor_id=actor_uuid,
                action="media.asset.uploaded",
                target_type="MediaAsset",
                target_public_id=str(asset.public_id),
                module="media",
                metadata={
                    "mime_type": mime_type,
                    "byte_size": len(data),
                    "owner_module": owner_module,
                },
            )
    except Exception as exc:
        with contextlib.suppress(Exception):
            storage.delete(storage_key)
        if isinstance(exc, DjangoValidationError):
            raise ValidationError("Media asset could not be recorded.") from exc
        raise
    return asset


def attach_usage(
    asset: MediaAsset,
    *,
    module: str,
    object_type: str,
    object_id: uuid.UUID | str,
    field: str = "",
) -> MediaUsage:
    usage, _ = MediaUsage.objects.get_or_create(
        asset=asset,
        module=module[:64],
        object_type=object_type[:64],
        object_id=uuid.UUID(str(object_id)),
        field=field[:64],
    )
    return usage


def detach_usage(
    asset: MediaAsset,
    *,
    module: str,
    object_type: str,
    object_id: uuid.UUID | str,
    field: str = "",
) -> int:
    deleted, _ = MediaUsage.objects.filter(
        asset=asset,
        module=module[:64],
        object_type=object_type[:64],
        object_id=uuid.UUID(str(object_id)),
        field=field[:64],
    ).delete()
    return int(deleted)


def set_alt_texts(
    asset: MediaAsset,
    texts: dict[str, dict[str, str]],
    *,
    actor_id: uuid.UUID | str | None = None,
) -> None:
    """Update localized alt text/caption. English data is kept when disabled."""
    with transaction.atomic():
        for language, values in texts.items():
            if language not in {"fa", "en"}:
                raise ValidationError("Unsupported language for media text.")
            alt_text = str(values.get("alt_text", ""))[:255]
            caption = str(values.get("caption", ""))[:500]
            MediaAssetTranslation.objects.update_or_create(
                asset=asset,
                language_code=language,
                defaults={"alt_text": alt_text, "caption": caption},
            )
        hooks.emit_audit(
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            action="media.asset.text_updated",
            target_type="MediaAsset",
            target_public_id=str(asset.public_id),
            module="media",
            metadata={"languages": sorted(texts.keys())},
        )
