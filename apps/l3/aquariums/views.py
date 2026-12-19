"""Customer aquarium profile and planner views (owner-scoped, authentication required)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_safe

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l2.species import queries as species_queries
from apps.l3.aquariums import queries, services
from apps.l3.aquariums.models import AquariumEquipmentItem, AquariumPlanSnapshot


def _language(request: HttpRequest, language: str) -> str:
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        return i18n.default_language()
    request.shell_language = language  # type: ignore[attr-defined]
    return language


def _login_redirect(request: HttpRequest, language: str) -> HttpResponse:
    return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")


def _seo(request: HttpRequest, language: str, title: str, path: str) -> dict[str, object]:
    return {
        "title": title,
        "description": "",
        "canonical": request.build_absolute_uri(path),
        "robots": "noindex, nofollow",
        "og_type": "website",
        "alternate_links": [],
    }


@require_safe
def aquarium_list(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    with translation.override(language):
        profiles = queries.list_profiles(user)
        return render(
            request,
            "aquariums/list.html",
            {
                "language": language,
                "is_home": False,
                "profiles": profiles,
                "seo": _seo(
                    request, language, translation.gettext("My aquariums"), f"/{language}/aquariums/"
                ),
            },
        )


def _species_options(language: str) -> list[dict[str, object]]:
    return species_queries.list_published_profiles(language=language)


@require_http_methods(["GET", "POST"])
def aquarium_create(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    error = ""
    values: dict[str, Any] = {}
    if request.method == "POST":
        values = request.POST.dict()
        try:
            profile = services.create_profile(
                owner=user,
                name=request.POST.get("name", ""),
                length_cm=request.POST.get("length_cm"),
                width_cm=request.POST.get("width_cm"),
                height_cm=request.POST.get("height_cm"),
                volume_liters=request.POST.get("volume_liters"),
                substrate=request.POST.get("substrate", ""),
                plants=request.POST.get("plants", ""),
                equipment_notes=request.POST.get("equipment_notes", ""),
                temperature_c=request.POST.get("temperature_c"),
                ph=request.POST.get("ph"),
                gh=request.POST.get("gh"),
                kh=request.POST.get("kh"),
                tds=request.POST.get("tds"),
                notes=request.POST.get("notes", ""),
            )
            return redirect(f"/{language}/aquariums/{profile.public_id}/")
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        return render(
            request,
            "aquariums/form.html",
            {
                "language": language,
                "is_home": False,
                "profile": None,
                "values": values,
                "error": error,
                "seo": _seo(
                    request, language, translation.gettext("New aquarium"), f"/{language}/aquariums/new/"
                ),
            },
            status=400 if error else 200,
        )


@require_http_methods(["GET", "POST"])
def aquarium_detail(request: HttpRequest, language: str, profile_id) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    profile = queries.get_profile_for_owner(user, profile_id)
    if profile is None:
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    evaluation = None
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "add_species":
                services.add_species(
                    owner=user,
                    profile_public_id=profile_id,
                    species_id=request.POST.get("species_id", ""),
                    count=int(request.POST.get("count") or 1),
                )
                message = translation.gettext("Species added.")
            elif action == "remove_species":
                services.remove_species(
                    owner=user, profile_public_id=profile_id, species_id=request.POST.get("species_id", "")
                )
                message = translation.gettext("Species removed.")
            elif action == "add_equipment":
                services.add_equipment(
                    owner=user,
                    profile_public_id=profile_id,
                    name=request.POST.get("name", ""),
                    equipment_type=request.POST.get("equipment_type", "other"),
                    notes=request.POST.get("notes", ""),
                )
                message = translation.gettext("Equipment added.")
            elif action == "add_parameter":
                services.add_parameter_log(
                    owner=user,
                    profile_public_id=profile_id,
                    temperature_c=request.POST.get("temperature_c"),
                    ph=request.POST.get("ph"),
                    gh=request.POST.get("gh"),
                    kh=request.POST.get("kh"),
                    tds=request.POST.get("tds"),
                    note=request.POST.get("note", ""),
                )
                message = translation.gettext("Parameter log added.")
            elif action == "evaluate":
                evaluation = services.evaluate_profile(
                    owner=user, profile_public_id=profile_id, language=language
                )
            elif action == "save_plan":
                services.save_plan(owner=user, profile_public_id=profile_id, language=language)
                message = translation.gettext("Plan saved.")
            elif action == "delete":
                services.delete_profile(owner=user, profile_public_id=profile_id)
                return redirect(f"/{language}/aquariums/")
        except AppError as exc:
            error = exc.message
        except ValueError, TypeError:
            error = translation.gettext("Invalid input.")
    profile = queries.get_profile_for_owner(user, profile_id)
    if profile is None:
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    latest_plan = AquariumPlanSnapshot.objects.filter(profile=profile).order_by("-created_at", "-id").first()
    with translation.override(language):
        return render(
            request,
            "aquariums/detail.html",
            {
                "language": language,
                "is_home": False,
                "detail": queries.profile_detail(user, profile, language=language),
                "profile_model": profile,
                "evaluation": evaluation,
                "latest_plan": latest_plan,
                "species_options": _species_options(language),
                "equipment_types": AquariumEquipmentItem.TYPE_CHOICES,
                "message": message,
                "error": error,
                "seo": _seo(request, language, profile.name, f"/{language}/aquariums/{profile.public_id}/"),
            },
            status=400 if error else 200,
        )


@require_http_methods(["GET", "POST"])
def aquarium_edit(request: HttpRequest, language: str, profile_id) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    profile = queries.get_profile_for_owner(user, profile_id)
    if profile is None:
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    error = ""
    values: dict[str, Any] = {
        "name": profile.name,
        "length_cm": profile.length_cm or "",
        "width_cm": profile.width_cm or "",
        "height_cm": profile.height_cm or "",
        "volume_liters": profile.volume_liters or "",
        "substrate": profile.substrate,
        "plants": profile.plants,
        "equipment_notes": profile.equipment_notes,
        "temperature_c": profile.temperature_c or "",
        "ph": profile.ph or "",
        "gh": profile.gh or "",
        "kh": profile.kh or "",
        "tds": profile.tds or "",
        "notes": profile.notes,
    }
    if request.method == "POST":
        values = request.POST.dict()
        try:
            services.update_profile(
                owner=user,
                profile_public_id=profile_id,
                name=request.POST.get("name", ""),
                length_cm=request.POST.get("length_cm"),
                width_cm=request.POST.get("width_cm"),
                height_cm=request.POST.get("height_cm"),
                volume_liters=request.POST.get("volume_liters"),
                substrate=request.POST.get("substrate", ""),
                plants=request.POST.get("plants", ""),
                equipment_notes=request.POST.get("equipment_notes", ""),
                temperature_c=request.POST.get("temperature_c"),
                ph=request.POST.get("ph"),
                gh=request.POST.get("gh"),
                kh=request.POST.get("kh"),
                tds=request.POST.get("tds"),
                notes=request.POST.get("notes", ""),
            )
            return redirect(f"/{language}/aquariums/{profile_id}/")
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        return render(
            request,
            "aquariums/form.html",
            {
                "language": language,
                "is_home": False,
                "profile": profile,
                "values": values,
                "error": error,
                "seo": _seo(
                    request,
                    language,
                    translation.gettext("Edit aquarium"),
                    f"/{language}/aquariums/{profile.public_id}/edit/",
                ),
            },
            status=400 if error else 200,
        )
