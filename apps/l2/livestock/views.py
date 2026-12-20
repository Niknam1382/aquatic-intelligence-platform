"""Livestock management views and public passport projection views."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, HttpResponseNotFound
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_safe

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l0.media.models import MediaAsset
from apps.l0.media.storage import get_storage
from apps.l1.identity.capabilities import can
from apps.l2.inventory import queries as inventory_queries
from apps.l2.livestock import queries, services


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES:
        with translation.override("fa"):
            return render(request, "404.html", {}, status=404)
    if not i18n.language_enabled(language):
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    return None


def _staff_allowed(request: HttpRequest, *capabilities: str) -> bool:
    user = getattr(request, "user", None)
    if not (user is not None and user.is_authenticated and user.is_active and user.is_staff):
        return False
    return any(can(user, capability) for capability in capabilities)


def _optional_int(value: str | None) -> int | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise AppError("Enter a whole number.") from exc


def _seo(request: HttpRequest, title: str, path: str, robots: str = "noindex, nofollow") -> dict[str, Any]:
    return {
        "title": title,
        "description": "",
        "canonical": request.build_absolute_uri(path),
        "robots": robots,
        "og_type": "website",
        "alternate_links": [],
    }


@require_safe
def passport_public(request: HttpRequest, language: str, publication_id: uuid.UUID) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    with translation.override(language):
        data = queries.public_passport(publication_id, language=language)
        if data is None:
            return render(request, "404.html", {}, status=404)
        return render(
            request,
            "livestock/passport.html",
            {
                "language": language,
                "is_home": False,
                "passport": data,
                "seo": _seo(
                    request,
                    f"{translation.gettext('Product passport')} {data['public_code']}",
                    f"/{language}/passport/{publication_id}/",
                    "index, follow",
                ),
            },
        )


@require_safe
def passport_media(
    request: HttpRequest, language: str, publication_id: uuid.UUID, asset_id: uuid.UUID
) -> HttpResponse:
    publication = queries.public_passport(publication_id, language=language)
    if publication is None:
        return HttpResponseNotFound("Media not found.")
    allowed = any(str(asset_id) in entry for entry in publication.get("media", []))
    if not allowed:
        return HttpResponseNotFound("Media not found.")
    asset = MediaAsset.objects.filter(public_id=asset_id, status=MediaAsset.STATUS_READY).first()
    if asset is None:
        return HttpResponseNotFound("Media not found.")
    try:
        content = get_storage().open(asset.storage_key)
    except Exception:
        return HttpResponseNotFound("Media not found.")
    response = HttpResponse(content, content_type=asset.mime_type)
    response["Content-Disposition"] = 'inline; filename="passport-asset"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=300"
    return response


@require_http_methods(["GET", "POST"])
def manage_list(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not _staff_allowed(request, "livestock.view", "livestock.manage", "livestock.publish"):
        return HttpResponseForbidden("Livestock management access is required.")
    error = ""
    if request.method == "POST":
        try:
            batch = services.create_batch(
                actor=user,
                entry_date=request.POST.get("entry_date", ""),
                public_code=request.POST.get("public_code", ""),
                species_ref=request.POST.get("species_ref") or None,
                product_ref=request.POST.get("product_ref") or None,
                variety=request.POST.get("variety", ""),
                color=request.POST.get("color", ""),
                grade=request.POST.get("grade", ""),
                origin_text=request.POST.get("origin_text", ""),
                supplier_ref=request.POST.get("supplier_ref", ""),
                supplier_price_rial=_optional_int(request.POST.get("supplier_price_rial")),
                internal_notes=request.POST.get("internal_notes", ""),
            )
            return redirect(f"/{language}/manage/livestock/{batch.public_id}/")
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        batches = queries.list_batches()
        return render(
            request,
            "livestock/manage_list.html",
            {
                "language": language,
                "is_home": False,
                "batches": batches,
                "error": error,
                "can_manage": can(user, "livestock.manage"),
                "seo": _seo(
                    request, translation.gettext("Manage livestock"), f"/{language}/manage/livestock/"
                ),
            },
            status=400 if error else 200,
        )


@require_http_methods(["GET", "POST"])
def manage_batch_detail(request: HttpRequest, language: str, batch_id: uuid.UUID) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not _staff_allowed(request, "livestock.view", "livestock.manage", "livestock.publish"):
        return HttpResponseForbidden("Livestock management access is required.")
    batch = queries.get_batch(batch_id)
    if batch is None:
        return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    action = request.POST.get("action", "") if request.method == "POST" else ""
    try:
        if action == "register_animal":
            animal = services.register_animal(
                actor=user,
                product_ref=request.POST.get("product_ref", ""),
                batch=batch.public_id,
                public_code=request.POST.get("public_code", ""),
                species_ref=batch.species_ref,
                variety=batch.variety,
                color=request.POST.get("color", batch.color),
                grade=request.POST.get("grade", batch.grade),
                initial_state=request.POST.get("initial_state", "quarantined"),
                unit_cost_rial=_optional_int(request.POST.get("unit_cost_rial")),
            )
            message = f"Animal {animal.public_code} registered."
        elif action == "add_health":
            services.add_health_observation(
                actor=user,
                batch=batch.public_id,
                observation_date=request.POST.get("observation_date", ""),
                observation_type=request.POST.get("observation_type", "observation"),
                description=request.POST.get("description", ""),
                visibility=request.POST.get("visibility", "internal"),
            )
            message = "Health observation recorded."
        elif action == "add_parameter":
            services.add_holding_parameter(
                actor=user,
                batch=batch.public_id,
                parameter=request.POST.get("parameter", "temperature"),
                value=request.POST.get("value", ""),
                recorded_at=request.POST.get("recorded_at", ""),
                visibility=request.POST.get("visibility", "internal"),
                notes=request.POST.get("notes", ""),
            )
            message = "Holding parameter recorded."
        elif action == "request_readiness":
            services.request_readiness(
                actor=user,
                batch=batch.public_id,
                state=request.POST.get("state", "ready_for_sale"),
                reason=request.POST.get("reason", "Readiness request"),
                quantity=int(request.POST.get("quantity") or 0) or None,
            )
            message = "Readiness request applied through inventory."
        elif action == "publish_passport":
            pub = services.publish_passport(
                actor=user,
                batch=batch.public_id,
                public_origin_text=request.POST.get("public_origin_text", ""),
                approved_media=[
                    item.strip() for item in request.POST.get("approved_media", "").split(",") if item.strip()
                ],
            )
            message = f"Passport published: {pub.public_id}"
        elif action:
            error = "Unknown action."
    except (AppError, ValueError) as exc:
        error = getattr(exc, "message", str(exc))
    with translation.override(language):
        animals = queries.list_animals(batch.public_id)
        observations = queries.list_health_observations(batch_id=batch.public_id)
        parameters = queries.list_parameter_logs(batch_id=batch.public_id)
        publications = [p for p in queries.list_publications() if p.batch_id == batch.pk]
        inventory_status = inventory_queries.batch_public_status(batch.public_id)
        return render(
            request,
            "livestock/manage_detail.html",
            {
                "language": language,
                "is_home": False,
                "batch": batch,
                "animals": animals,
                "observations": observations,
                "parameters": parameters,
                "publications": publications,
                "inventory_status": inventory_status,
                "error": error,
                "message": message,
                "can_manage": can(user, "livestock.manage"),
                "can_publish": can(user, "livestock.publish"),
                "seo": _seo(request, batch.public_code, f"/{language}/manage/livestock/{batch.public_id}/"),
            },
            status=400 if error else 200,
        )
