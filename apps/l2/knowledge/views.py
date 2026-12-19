"""Public Knowledge Center views."""

from __future__ import annotations

from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_safe

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l1.identity.capabilities import can
from apps.l2.knowledge import queries, services
from apps.l2.knowledge.models import KnowledgeArticle, KnowledgeDomain


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        with translation.override(language if language in i18n.SUPPORTED_LANGUAGES else "fa"):
            return render(request, "404.html", {}, status=404)
    return None


@require_safe
def knowledge_index(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    query = (request.GET.get("q") or "").strip()[:100]
    domain_code = (request.GET.get("domain") or "").strip()[:64]
    with translation.override(language):
        result = queries.list_public_articles(language=language, query=query, domain_code=domain_code)
        domains = queries.list_public_domains(language)
        return render(
            request,
            "knowledge/list.html",
            {
                "language": language,
                "is_home": False,
                **result,
                "domains": [
                    {
                        "code": domain.code,
                        "name": queries.domain_name(domain, language),
                    }
                    for domain in domains
                ],
                "seo": {
                    "title": translation.gettext("Knowledge Center"),
                    "description": translation.gettext(
                        "Reviewed guides for shrimp, betta, water parameters, and aquatic care."
                    ),
                    "canonical": request.build_absolute_uri(f"/{language}/knowledge/"),
                    "robots": "index, follow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
        )


@require_safe
def knowledge_detail(request: HttpRequest, language: str, slug: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    with translation.override(language):
        article = queries.get_public_article_by_slug(language, slug)
        if article is None:
            return render(request, "404.html", {}, status=404)
        return render(
            request,
            "knowledge/detail.html",
            {
                "language": language,
                "is_home": False,
                "article": article,
                "seo": {
                    "title": article["seo_title"] or article["title"],
                    "description": article["seo_description"] or article["summary"][:320],
                    "canonical": request.build_absolute_uri(f"/{language}/knowledge/{slug}/"),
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
    if not _staff_allowed(
        request, "knowledge.create", "knowledge.edit", "knowledge.review", "knowledge.publish"
    ):
        return HttpResponseForbidden("Knowledge management access is required.")
    error = ""
    if request.method == "POST":
        try:
            translations = {
                "fa": {
                    "title": request.POST.get("fa_title", ""),
                    "slug": request.POST.get("fa_slug", ""),
                    "summary": request.POST.get("fa_summary", ""),
                    "body": request.POST.get("fa_body", ""),
                    "seo_title": request.POST.get("fa_seo_title", ""),
                    "seo_description": request.POST.get("fa_seo_description", ""),
                }
            }
            if request.POST.get("en_title"):
                translations["en"] = {
                    "title": request.POST.get("en_title", ""),
                    "slug": request.POST.get("en_slug", ""),
                    "summary": request.POST.get("en_summary", ""),
                    "body": request.POST.get("en_body", ""),
                    "seo_title": request.POST.get("en_seo_title", ""),
                    "seo_description": request.POST.get("en_seo_description", ""),
                }
            article = services.create_article(
                actor=user,
                domain_code=request.POST.get("domain_code", ""),
                translations=translations,
            )
            return redirect(f"/{language}/manage/knowledge/{article.public_id}/")
        except AppError as exc:
            error = exc.message
    services.ensure_domains()
    with translation.override(language):
        return render(
            request,
            "knowledge/manage_list.html",
            {
                "language": language,
                "is_home": False,
                "articles": KnowledgeArticle.objects.select_related("domain")
                .prefetch_related("translations")
                .order_by("-updated_at", "-id"),
                "domains": KnowledgeDomain.objects.filter(is_active=True).order_by("sort_order", "code"),
                "error": error,
                "can_create": _staff_allowed(request, "knowledge.create"),
                "seo": {
                    "title": translation.gettext("Manage knowledge"),
                    "description": "",
                    "canonical": request.build_absolute_uri(f"/{language}/manage/knowledge/"),
                    "robots": "noindex, nofollow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
            status=400 if error else 200,
        )


@require_http_methods(["GET", "POST"])
def manage_detail(request: HttpRequest, language: str, article_id: str) -> HttpResponse:
    if language not in i18n.SUPPORTED_LANGUAGES:
        return render(request, "404.html", {}, status=404)
    request.shell_language = language  # type: ignore[attr-defined]
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not _staff_allowed(
        request, "knowledge.create", "knowledge.edit", "knowledge.review", "knowledge.publish"
    ):
        return HttpResponseForbidden("Knowledge management access is required.")
    article = (
        KnowledgeArticle.objects.select_related("domain")
        .prefetch_related("translations", "sources", "reviews")
        .filter(public_id=article_id)
        .first()
    )
    if article is None:
        return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "adopt":
                services.adopt_ai_suggestion(actor=user, article=article.public_id)
                message = translation.gettext("Suggestion adopted as draft.")
            elif action == "update_translation":
                services.update_article_translation(
                    actor=user,
                    article=article.public_id,
                    language=request.POST.get("language", "fa"),
                    title=request.POST.get("title", ""),
                    slug=request.POST.get("slug", ""),
                    summary=request.POST.get("summary", ""),
                    body=request.POST.get("body", ""),
                    seo_title=request.POST.get("seo_title", ""),
                    seo_description=request.POST.get("seo_description", ""),
                    reason=request.POST.get("reason", ""),
                )
                message = translation.gettext("Translation saved.")
            elif action == "add_source":
                services.add_source(
                    actor=user,
                    article=article.public_id,
                    title=request.POST.get("title", ""),
                    citation=request.POST.get("citation", ""),
                    url=request.POST.get("url", ""),
                    reliability_note=request.POST.get("reliability_note", ""),
                )
                message = translation.gettext("Source added.")
            elif action == "revoke_source":
                services.revoke_source(actor=user, source_id=int(request.POST.get("source_id") or 0))
                message = translation.gettext("Source revoked.")
            elif action == "submit":
                services.submit_for_review(actor=user, article=article.public_id)
                message = translation.gettext("Article submitted for review.")
            elif action == "review":
                services.record_review(
                    actor=user,
                    article=article.public_id,
                    decision=request.POST.get("decision", "approved"),
                    reviewer_name=request.POST.get("reviewer_name", ""),
                    notes=request.POST.get("notes", ""),
                    review_type=request.POST.get("review_type", "editorial"),
                )
                message = translation.gettext("Review recorded.")
            elif action == "publish":
                services.publish_article(
                    actor=user, article=article.public_id, reason=request.POST.get("reason", "")
                )
                message = translation.gettext("Article published.")
            elif action == "unpublish":
                services.unpublish_article(
                    actor=user, article=article.public_id, reason=request.POST.get("reason", "")
                )
                message = translation.gettext("Article unpublished.")
        except AppError as exc:
            error = exc.message
        except ValueError, TypeError:
            error = translation.gettext("Invalid input.")
    article = (
        KnowledgeArticle.objects.select_related("domain")
        .prefetch_related("translations", "sources", "reviews")
        .filter(public_id=article_id)
        .first()
    )
    if article is None:
        return render(request, "404.html", {}, status=404)
    with translation.override(language):
        return render(
            request,
            "knowledge/manage_detail.html",
            {
                "language": language,
                "is_home": False,
                "article_model": article,
                "translations": {t.language_code: t for t in article.translations.all()},
                "sources": list(article.sources.all()),
                "reviews": list(article.reviews.order_by("-id")[:10]),
                "message": message,
                "error": error,
                "can_edit": can(user, "knowledge.edit"),
                "can_review": can(user, "knowledge.review"),
                "can_publish": can(user, "knowledge.publish"),
                "seo": {
                    "title": translation.gettext("Manage knowledge"),
                    "description": "",
                    "canonical": request.build_absolute_uri(
                        f"/{language}/manage/knowledge/{article.public_id}/"
                    ),
                    "robots": "noindex, nofollow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
            status=400 if error else 200,
        )
