"""Public species profile views."""

from __future__ import annotations

from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_safe

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l1.identity.capabilities import can
from apps.l2.species import queries, services
from apps.l2.species.models import SpeciesProfile


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES:
        with translation.override("fa"):
            return render(request, "404.html", {}, status=404)
    if not i18n.language_enabled(language):
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    return None


@require_safe
def species_list(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    query = (request.GET.get("q") or "").strip()[:100]
    with translation.override(language):
        items = queries.list_published_profiles(language=language, query=query)
        return render(
            request,
            "species/list.html",
            {
                "language": language,
                "is_home": False,
                "items": items,
                "query": query,
                "seo": {
                    "title": translation.gettext("Species profiles"),
                    "description": translation.gettext(
                        "Care facts and water parameters for aquatic species."
                    ),
                    "canonical": request.build_absolute_uri(f"/{language}/species/"),
                    "robots": "index, follow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
        )


@require_safe
def species_detail(request: HttpRequest, language: str, slug: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    with translation.override(language):
        profile = queries.get_profile_by_slug(language, slug)
        if profile is None:
            return render(request, "404.html", {}, status=404)
        return render(
            request,
            "species/detail.html",
            {
                "language": language,
                "is_home": False,
                "profile": profile,
                "seo": {
                    "title": profile["translation"]["common_name"],
                    "description": profile["translation"].get("description", "")[:320],
                    "canonical": request.build_absolute_uri(f"/{language}/species/{slug}/"),
                    "robots": "index, follow",
                    "og_type": "article",
                    "alternate_links": [],
                },
            },
        )


def _staff_allowed(request: HttpRequest, *capabilities: str) -> bool:
    user = getattr(request, "user", None)
    if not (user is not None and user.is_authenticated and user.is_active and user.is_staff):
        return False
    return any(can(user, capability) for capability in capabilities)


@require_http_methods(["GET", "POST"])
def manage_list(request: HttpRequest, language: str) -> HttpResponse:
    if language not in i18n.SUPPORTED_LANGUAGES:
        return render(request, "404.html", {}, status=404)
    request.shell_language = language  # type: ignore[attr-defined]
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not _staff_allowed(request, "species.create", "species.edit", "species.review", "species.publish"):
        return HttpResponseForbidden("Species management access is required.")
    error = ""
    if request.method == "POST":
        try:
            profile = services.create_profile(
                actor=user,
                scientific_name=request.POST.get("scientific_name", ""),
                genus=request.POST.get("genus", ""),
                family=request.POST.get("family", ""),
            )
            return redirect(f"/{language}/manage/species/{profile.public_id}/")
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        return render(
            request,
            "species/manage_list.html",
            {
                "language": language,
                "is_home": False,
                "profiles": queries.list_all_profiles(),
                "error": error,
                "can_create": _staff_allowed(request, "species.create"),
                "seo": {
                    "title": translation.gettext("Manage species"),
                    "description": "",
                    "canonical": request.build_absolute_uri(f"/{language}/manage/species/"),
                    "robots": "noindex, nofollow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
            status=400 if error else 200,
        )


@require_http_methods(["GET", "POST"])
def manage_detail(request: HttpRequest, language: str, profile_id: str) -> HttpResponse:
    if language not in i18n.SUPPORTED_LANGUAGES:
        return render(request, "404.html", {}, status=404)
    request.shell_language = language  # type: ignore[attr-defined]
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not _staff_allowed(request, "species.create", "species.edit", "species.review", "species.publish"):
        return HttpResponseForbidden("Species management access is required.")
    profile = queries.get_profile_model(profile_id)
    if profile is None:
        return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "update":
                services.update_profile(
                    actor=user,
                    profile=profile.public_id,
                    scientific_name=request.POST.get("scientific_name", profile.scientific_name),
                    genus=request.POST.get("genus", ""),
                    family=request.POST.get("family", ""),
                    order_name=request.POST.get("order_name", ""),
                    class_name=request.POST.get("class_name", ""),
                    phylum=request.POST.get("phylum", ""),
                    kingdom=request.POST.get("kingdom", profile.kingdom),
                    care_level=request.POST.get("care_level", ""),
                    temperament=request.POST.get("temperament", ""),
                    predation_risk=request.POST.get("predation_risk", ""),
                    diet=request.POST.get("diet", ""),
                    behavior=request.POST.get("behavior", ""),
                    care_requirements=request.POST.get("care_requirements", ""),
                    breeding_requirements=request.POST.get("breeding_requirements", ""),
                    compatibility_notes=request.POST.get("compatibility_notes", ""),
                )
                message = translation.gettext("Profile updated.")
            elif action == "translation":
                services.upsert_translation(
                    actor=user,
                    profile=profile.public_id,
                    language=request.POST.get("language", "fa"),
                    common_name=request.POST.get("common_name", ""),
                    slug=request.POST.get("slug", ""),
                    description=request.POST.get("description", ""),
                    care_summary=request.POST.get("care_summary", ""),
                )
                message = translation.gettext("Translation saved.")
            elif action == "range":
                services.set_parameter_range(
                    actor=user,
                    profile=profile.public_id,
                    parameter=request.POST.get("parameter", ""),
                    min_value=request.POST.get("min_value", ""),
                    max_value=request.POST.get("max_value", ""),
                    notes=request.POST.get("notes", ""),
                )
                message = translation.gettext("Parameter range saved.")
            elif action == "reference":
                services.add_reference(
                    actor=user,
                    profile=profile.public_id,
                    title=request.POST.get("title", ""),
                    citation=request.POST.get("citation", ""),
                    url=request.POST.get("url", ""),
                    reliability_note=request.POST.get("reliability_note", ""),
                    is_primary=request.POST.get("is_primary") == "1",
                )
                message = translation.gettext("Reference added.")
            elif action == "warning":
                services.add_warning(
                    actor=user,
                    profile=profile.public_id,
                    language=request.POST.get("language", "fa"),
                    message=request.POST.get("message", ""),
                    severity=request.POST.get("severity", "caution"),
                )
                message = translation.gettext("Warning added.")
            elif action == "submit":
                services.submit_for_review(actor=user, profile=profile.public_id)
                message = translation.gettext("Profile submitted for review.")
            elif action == "review":
                services.review_approve(
                    actor=user,
                    profile=profile.public_id,
                    approve=request.POST.get("decision") == "approve",
                    notes=request.POST.get("notes", ""),
                )
                message = translation.gettext("Review saved.")
            elif action == "publish":
                services.publish_profile(actor=user, profile=profile.public_id)
                message = translation.gettext("Profile published.")
            elif action == "unpublish":
                services.unpublish_profile(actor=user, profile=profile.public_id)
                message = translation.gettext("Profile unpublished.")
        except AppError as exc:
            error = exc.message
    profile = queries.get_profile_model(profile_id)
    if profile is None:
        return render(request, "404.html", {}, status=404)
    with translation.override(language):
        return render(
            request,
            "species/manage_detail.html",
            {
                "language": language,
                "is_home": False,
                "profile_model": profile,
                "profile": queries.get_profile(profile.public_id),
                "status_choices": SpeciesProfile.STATUS_CHOICES,
                "message": message,
                "error": error,
                "can_edit": can(user, "species.edit"),
                "can_review": can(user, "species.review"),
                "can_publish": can(user, "species.publish"),
                "seo": {
                    "title": translation.gettext("Manage species"),
                    "description": "",
                    "canonical": request.build_absolute_uri(
                        f"/{language}/manage/species/{profile.public_id}/"
                    ),
                    "robots": "noindex, nofollow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
            status=400 if error else 200,
        )
