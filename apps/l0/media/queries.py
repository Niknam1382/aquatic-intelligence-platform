"""Read queries for media assets."""

from __future__ import annotations

import uuid
from typing import Any

from django.urls import reverse

from apps.l0.media.models import MediaAsset, MediaAssetTranslation


def get_asset(public_id: uuid.UUID | str) -> MediaAsset | None:
    try:
        asset_uuid = uuid.UUID(str(public_id))
    except (ValueError, TypeError):
        return None
    return MediaAsset.objects.filter(public_id=asset_uuid).first()


def url(asset: MediaAsset | uuid.UUID | str) -> str:
    asset_id = asset.public_id if isinstance(asset, MediaAsset) else asset
    return reverse("media:asset", kwargs={"public_id": str(asset_id)})


def display_map(
    asset_public_ids: list[uuid.UUID | str],
    language: str,
) -> dict[str, dict[str, Any]]:
    """Bulk-load ready assets with localized alt text; avoids N+1 on listings."""
    ids: list[uuid.UUID] = []
    for raw in asset_public_ids:
        try:
            ids.append(uuid.UUID(str(raw)))
        except (ValueError, TypeError):
            continue
    if not ids:
        return {}
    assets = {
        asset.public_id: asset
        for asset in MediaAsset.objects.filter(
            public_id__in=ids, status=MediaAsset.STATUS_READY
        )
    }
    translations = {
        translation.asset_id: translation
        for translation in MediaAssetTranslation.objects.filter(
            asset__public_id__in=list(assets.keys()), language_code=language
        )
    }
    result: dict[str, dict[str, Any]] = {}
    for public_id, asset in assets.items():
        translation = translations.get(asset.id)
        result[str(public_id)] = {
            "public_id": str(public_id),
            "url": url(asset),
            "width": asset.width,
            "height": asset.height,
            "mime_type": asset.mime_type,
            "alt_text": translation.alt_text if translation else "",
            "caption": translation.caption if translation else "",
        }
    return result


def alt_text(asset: MediaAsset, language: str) -> str:
    translation = MediaAssetTranslation.objects.filter(
        asset=asset, language_code=language
    ).first()
    return translation.alt_text if translation else ""


def translations_for(asset: MediaAsset) -> dict[str, MediaAssetTranslation]:
    return {
        translation.language_code: translation
        for translation in MediaAssetTranslation.objects.filter(asset=asset)
    }
