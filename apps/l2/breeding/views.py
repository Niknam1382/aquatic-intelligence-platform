"""Breeding management views."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l1.identity.capabilities import can
from apps.l2.breeding import queries, services


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES:
        with translation.override("fa"):
            return render(request, "404.html", {}, status=404)
    if not i18n.language_enabled(language):
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    return None


def _staff_allowed(request: HttpRequest) -> bool:
    user = getattr(request, "user", None)
    if not (user is not None and user.is_authenticated and user.is_active and user.is_staff):
        return False
    return can(user, "breeding.view") or can(user, "breeding.manage")


def _seo(request: HttpRequest, title: str, path: str) -> dict[str, Any]:
    return {
        "title": title,
        "description": "",
        "canonical": request.build_absolute_uri(path),
        "robots": "noindex, nofollow",
        "og_type": "website",
        "alternate_links": [],
    }


@require_http_methods(["GET", "POST"])
def manage_list(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not _staff_allowed(request):
        return HttpResponseForbidden("Breeding management access is required.")
    error = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "create_colony":
                colony = services.create_colony(
                    actor=user,
                    name=request.POST.get("name", ""),
                    species_ref=request.POST.get("species_ref") or None,
                    start_date=request.POST.get("start_date", ""),
                    source_text=request.POST.get("source_text", ""),
                )
                return redirect(f"/{language}/manage/breeding/?colony={colony.public_id}")
            if action == "create_cycle":
                cycle = services.create_cycle(
                    actor=user,
                    colony_id=request.POST.get("colony_id", ""),
                    name=request.POST.get("name", ""),
                    start_date=request.POST.get("start_date", ""),
                )
                return redirect(f"/{language}/manage/breeding/?cycle={cycle.public_id}")
            if action == "create_batch":
                batch = services.create_batch(
                    actor=user,
                    cycle_id=request.POST.get("cycle_id", ""),
                    entry_date=request.POST.get("entry_date", ""),
                    public_code=request.POST.get("public_code", ""),
                    product_ref=request.POST.get("product_ref") or None,
                    color=request.POST.get("color", ""),
                    grade=request.POST.get("grade", ""),
                )
                return redirect(f"/{language}/manage/breeding/batch/{batch.public_id}/")
            error = "Unknown action."
        except (AppError, ValueError) as exc:
            error = getattr(exc, "message", str(exc))
    with translation.override(language):
        return render(
            request,
            "breeding/manage_list.html",
            {
                "language": language,
                "is_home": False,
                "colonies": queries.list_colonies(),
                "cycles": queries.list_cycles(),
                "batches": queries.list_batches(),
                "error": error,
                "can_manage": can(user, "breeding.manage"),
                "seo": _seo(request, translation.gettext("Manage breeding"), f"/{language}/manage/breeding/"),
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
    if not _staff_allowed(request):
        return HttpResponseForbidden("Breeding management access is required.")
    batch = queries.get_batch(batch_id)
    if batch is None:
        return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    action = request.POST.get("action", "") if request.method == "POST" else ""
    try:
        if action == "link_parent":
            services.link_parent(
                actor=user,
                batch_id=batch.public_id,
                role=request.POST.get("role", "parent"),
                parent_label=request.POST.get("parent_label", ""),
                parent_colony_id=request.POST.get("parent_colony_id") or None,
            )
            message = "Parent link recorded."
        elif action == "record_estimate":
            services.record_estimate(
                actor=user,
                batch_id=batch.public_id,
                estimated_count=request.POST.get("estimated_count", ""),
                note=request.POST.get("note", ""),
            )
            message = "Population estimate recorded."
        elif action == "record_cost":
            services.record_cost(
                actor=user,
                cycle_id=batch.cycle.public_id,
                batch_id=batch.public_id,
                cost_date=request.POST.get("cost_date", ""),
                category=request.POST.get("category", "food"),
                amount_rial=request.POST.get("amount_rial", ""),
                direct_or_shared=request.POST.get("direct_or_shared", "direct"),
                allocation_basis=None,
                supplier_ref=request.POST.get("supplier_ref", ""),
            )
            message = "Cost fact recorded (no allocation applied)."
        elif action == "record_water":
            services.record_water_parameter(
                actor=user,
                batch_id=batch.public_id,
                parameter=request.POST.get("parameter", "temperature"),
                value=request.POST.get("value", ""),
                notes=request.POST.get("notes", ""),
            )
            message = "Water parameter recorded."
        elif action == "record_mortality":
            services.record_mortality(
                actor=user,
                batch_id=batch.public_id,
                quantity=request.POST.get("quantity", ""),
                note=request.POST.get("note", ""),
            )
            message = "Mortality record saved."
        elif action == "mark_sale_ready":
            raw = request.POST.get("readiness_classes", "ready_for_sale")
            qty = int(request.POST.get("quantity") or 0)
            services.mark_sale_ready(
                actor=user,
                batch_id=batch.public_id,
                product_ref=request.POST.get("product_ref") or batch.product_ref,
                quantities_by_readiness_class={raw: qty},
            )
            message = "Batch marked sale ready; inventory pool set created once."
        elif action:
            error = "Unknown action."
    except (AppError, ValueError) as exc:
        error = getattr(exc, "message", str(exc))
    with translation.override(language):
        return render(
            request,
            "breeding/manage_batch.html",
            {
                "language": language,
                "is_home": False,
                "batch": batch,
                "estimates": queries.list_estimates(batch.public_id),
                "costs": queries.list_costs(cycle_id=batch.cycle.public_id),
                "cost_summary": queries.cost_summary(cycle_id=batch.cycle.public_id),
                "water_logs": queries.list_water_logs(batch_id=batch.public_id),
                "mortality": queries.list_mortality(batch_id=batch.public_id),
                "error": error,
                "message": message,
                "can_manage": can(user, "breeding.manage"),
                "seo": _seo(
                    request, batch.public_code, f"/{language}/manage/breeding/batch/{batch.public_id}/"
                ),
            },
            status=400 if error else 200,
        )
