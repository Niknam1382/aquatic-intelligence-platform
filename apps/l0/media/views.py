"""Public media delivery endpoint with publication access check."""

from __future__ import annotations

import uuid

from django.http import HttpRequest, HttpResponse, HttpResponseNotFound
from django.views.decorators.http import require_safe

from apps.l0.core import hooks
from apps.l0.media.models import MediaAsset
from apps.l0.media.storage import get_storage


@require_safe
def serve_asset(request: HttpRequest, public_id: uuid.UUID) -> HttpResponse:
    asset = MediaAsset.objects.filter(public_id=public_id).first()
    if asset is None or asset.status != MediaAsset.STATUS_READY:
        return HttpResponseNotFound("Media not found.")
    # Draft and archived product media must never be publicly reachable.
    if not hooks.is_media_public(str(asset.public_id)):
        return HttpResponseNotFound("Media not found.")
    try:
        content = get_storage().open(asset.storage_key)
    except Exception:
        return HttpResponseNotFound("Media not found.")
    response = HttpResponse(content, content_type=asset.mime_type)
    response["Content-Disposition"] = 'inline; filename="asset"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=3600"
    return response
