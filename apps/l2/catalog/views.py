"""Public storefront catalog views."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import translation
from django.views.decorators.http import require_safe

from apps.l0.core import i18n
from apps.l2.catalog import queries


def _not_found(request: HttpRequest, language: str) -> HttpResponse:
    request.shell_language = language  # type: ignore[attr-defined]
    with translation.override(language):
        return render(request, "404.html", {}, status=404)


def _unavailable_language(request: HttpRequest, language: str) -> HttpResponse:
    request.shell_language = language  # type: ignore[attr-defined]
    with translation.override(language):
        return render(
            request,
            "shell/language_unavailable.html",
            {"unavailable_language": i18n.language_info(language)},
            status=404,
        )


def _guard_language(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES:
        return _not_found(request, "fa")
    if not i18n.language_enabled(language):
        return _unavailable_language(request, language)
    return None


def _language_links(
    language: str, active_languages: list[str], alternates: dict[str, str]
) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for code in active_languages:
        links.append(
            {
                "code": code,
                "name": i18n.language_info(code)["name"],
                "url": alternates.get(code, f"/{code}/"),
                "active": code == language,
            }
        )
    return links


def _seo_context(
    request: HttpRequest,
    *,
    language: str,
    title: str,
    description: str,
    canonical_path: str,
    robots: str,
    alternates: dict[str, str],
    og_type: str,
    og_image: str | None = None,
    active_languages: list[str] | None = None,
) -> dict[str, Any]:
    languages = active_languages or i18n.active_languages()
    canonical = request.build_absolute_uri(canonical_path)
    alternate_links = [
        {
            "code": code,
            "url": request.build_absolute_uri(alternates[code]),
            "label": i18n.language_info(code)["name"],
        }
        for code in languages
        if code in alternates
    ]
    default_url = None
    if "fa" in alternates and "fa" in languages:
        default_url = request.build_absolute_uri(alternates["fa"])
    return {
        "title": title[:200],
        "description": description[:320],
        "canonical": canonical,
        "robots": robots,
        "og_type": og_type,
        "og_title": title[:200],
        "og_description": description[:320],
        "og_url": canonical,
        "og_image": request.build_absolute_uri(og_image) if og_image else "",
        "alternate_links": alternate_links,
        "x_default": default_url or canonical,
        "language_links": _language_links(language, languages, alternates),
    }


def _read_listing_params(request: HttpRequest) -> dict[str, Any]:
    return {
        "query": request.GET.get("q", ""),
        "sort": request.GET.get("sort", queries.DEFAULT_SORT),
        "page": request.GET.get("page", "1"),
        "raw_filters": {
            key: value for key, value in request.GET.items() if key.startswith("attr_")
        },
    }


@require_safe
def catalog_index(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard_language(request, language)
    if response is not None:
        return response
    active_languages = i18n.active_languages()
    params = _read_listing_params(request)
    with translation.override(language):
        listing = queries.list_products(language=language, **params)
        navigation = queries.get_catalog_navigation(language)
        alternates = {code: f"/{code}/catalog/" for code in active_languages}
        robots = (
            "noindex, follow" if listing["has_active_filters"] else "index, follow"
        )
        seo = _seo_context(
            request,
            language=language,
            title=translation.gettext("Catalog"),
            description=translation.gettext(
                "Browse the aquatic catalog: shrimp, betta fish, aquariums, and equipment."
            ),
            canonical_path=f"/{language}/catalog/",
            robots=robots,
            alternates=alternates,
            og_type="website",
            active_languages=active_languages,
        )
        context = {
            **listing,
            "language": language,
            "seo": seo,
            "navigation": navigation,
            "is_home": False,
            "listing_heading": translation.gettext("Catalog"),
            "listing_url": f"/{language}/catalog/",
        }
        template_name = (
            "catalog/_results.html"
            if request.headers.get("HX-Request") == "true"
            else "catalog/catalog_list.html"
        )
        return render(request, template_name, context)


@require_safe
def category_detail(request: HttpRequest, language: str, slug: str) -> HttpResponse:
    response = _guard_language(request, language)
    if response is not None:
        return response
    active_languages = i18n.active_languages()
    params = _read_listing_params(request)
    with translation.override(language):
        category_page = queries.get_category_page(language=language, slug=slug)
        if category_page is None:
            return _not_found(request, language)
        listing = queries.list_products(
            language=language, category=category_page["category"], **params
        )
        navigation = queries.get_catalog_navigation(language)
        alternates = queries.alternate_translations(
            object_type="category",
            object_id=category_page["category"].pk,
            active_languages=active_languages,
        )
        for code in active_languages:
            alternates.setdefault(code, f"/{code}/catalog/")
        item_translation = category_page["translation"]
        description = (
            item_translation.seo_description
            or item_translation.description
            or item_translation.name
        )
        robots = "noindex, follow" if listing["has_active_filters"] else "index, follow"
        seo = _seo_context(
            request,
            language=language,
            title=item_translation.seo_title or item_translation.name,
            description=description,
            canonical_path=category_page["canonical_path"],
            robots=robots,
            alternates=alternates,
            og_type="website",
            active_languages=active_languages,
        )
        context = {
            **listing,
            **category_page,
            "language": language,
            "seo": seo,
            "navigation": navigation,
            "is_home": False,
            "listing_heading": item_translation.name,
            "listing_intro": item_translation.description,
            "listing_url": category_page["canonical_path"],
        }
        template_name = (
            "catalog/_results.html"
            if request.headers.get("HX-Request") == "true"
            else "catalog/category_list.html"
        )
        return render(request, template_name, context)


@require_safe
def product_detail(request: HttpRequest, language: str, slug: str) -> HttpResponse:
    response = _guard_language(request, language)
    if response is not None:
        return response
    active_languages = i18n.active_languages()
    with translation.override(language):
        detail = queries.get_product_detail(language=language, slug=slug)
        if detail is None:
            return _not_found(request, language)
        navigation = queries.get_catalog_navigation(language)
        alternates = queries.alternate_translations(
            object_type="product",
            object_id=detail["product"].pk,
            active_languages=active_languages,
        )
        for code in active_languages:
            alternates.setdefault(code, f"/{code}/catalog/")
        item_translation = detail["translation"]
        description = (
            item_translation.seo_description
            or item_translation.short_description
            or item_translation.description
            or item_translation.name
        )
        primary_image = detail["primary_image"]
        seo = _seo_context(
            request,
            language=language,
            title=item_translation.seo_title or item_translation.name,
            description=description,
            canonical_path=detail["canonical_path"],
            robots="index, follow",
            alternates=alternates,
            og_type="product",
            og_image=primary_image["url"] if primary_image else None,
            active_languages=active_languages,
        )
        context = {
            **detail,
            "language": language,
            "seo": seo,
            "navigation": navigation,
            "is_home": False,
        }
        return render(request, "catalog/product_detail.html", context)
