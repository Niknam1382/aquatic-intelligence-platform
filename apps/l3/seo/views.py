"""Staff SEO growth dashboard: suggestions, approvals, GSC status, learning assistant."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods

from apps.l0.core import i18n
from apps.l0.core.errors import AppError, PermissionDeniedError
from apps.l1.identity.capabilities import can, require_capability
from apps.l3.seo import services
from apps.l3.seo.models import SeoSuggestion


def _language(request: HttpRequest, language: str) -> str:
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        return i18n.default_language()
    request.shell_language = language  # type: ignore[attr-defined]
    return language


def _seo(request: HttpRequest, language: str, title: str, path: str) -> dict[str, object]:
    return {
        "title": title,
        "description": "",
        "canonical": request.build_absolute_uri(path),
        "robots": "noindex, nofollow",
        "og_type": "website",
        "alternate_links": [],
    }


def _explanation(suggestion: SeoSuggestion, language: str) -> dict[str, str]:
    change = suggestion.proposed_change or {}
    where = (suggestion.evidence or {}).get("page_url") or "/"
    action = (
        change.get("summary") or f"Set {change.get('field')} to the proposed value."
        if language == "en"
        else change.get("summary") or f"مقدار {change.get('field')} را به مقدار پیشنهادی تغییر دهید."
    )
    try:
        return services.explanation_five_parts(
            problem=suggestion.issue,
            why_it_matters=suggestion.why_it_matters,
            recommended_action=str(action),
            where=str(where),
            how_to_verify=(
                "After the owning module updates the entity, check the public page."
                if language == "en"
                else "پس از اعمال در ماژول مالک، صفحه عمومی را بررسی کنید."
            ),
        )
    except AppError:
        return {
            "problem": suggestion.issue,
            "why_it_matters": suggestion.why_it_matters,
            "recommended_action": str(action),
            "where": str(where),
            "how_to_verify": "-",
        }


@require_http_methods(["GET", "POST"])
def growth_dashboard(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    try:
        require_capability(user, "seo.view")
    except PermissionDeniedError:
        with translation.override(language):
            return render(request, "404.html", {"language": language}, status=404)
    error = ""
    message = ""
    status = 200
    pending_state = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "rebuild_audit":
                require_capability(user, "seo.manage")
                result = services.rebuild_audit_suggestions(
                    actor_id=getattr(user, "public_id", None)
                )
                message = f"Audit rebuilt: {result['created']} created, {result['skipped']} skipped."
            elif action == "approve" or action == "reject":
                services.approve_suggestion(
                    actor=user,
                    suggestion=request.POST.get("suggestion_id", ""),
                    approve=action == "approve",
                    note=request.POST.get("note", ""),
                )
                message = translation.gettext("Suggestion decision saved.")
            elif action == "apply":
                services.apply_suggestion(actor=user, suggestion=request.POST.get("suggestion_id", ""))
                message = translation.gettext("Suggestion applied through the owning module.")
            elif action == "create_oauth_state":
                require_capability(user, "seo.gsc.manage")
                pending_state = services.create_oauth_state()
                message = translation.gettext("OAuth state created. It is valid once for 10 minutes.")
            elif action == "connect_gsc":
                require_capability(user, "seo.gsc.manage")
                connected = services.connect_gsc(
                    actor=user,
                    site_url=request.POST.get("site_url", ""),
                    access_token=request.POST.get("access_token", ""),
                    refresh_token=request.POST.get("refresh_token", ""),
                    oauth_state=request.POST.get("oauth_state", ""),
                )
                message = f"Connected {connected.site_url}."
            elif action == "sync_gsc":
                require_capability(user, "seo.gsc.manage")
                connection_id = request.POST.get("connection_id", "")
                today = (
                    services.timezone.now().date()
                    if hasattr(services, "timezone")
                    else __import__("datetime").date.today()
                )
                result = services.sync_gsc(
                    connection_public_id=connection_id,
                    start_date=today - timedelta(days=2),
                    end_date=today,
                    idempotency_key=f"manual-{connection_id}-{today.isoformat()}",
                    actor=user,
                )
                message = f"GSC sync {result['status']}: {result['rows_fetched']} rows."
            elif action == "revoke_gsc":
                require_capability(user, "seo.gsc.manage")
                services.revoke_gsc_connection(
                    actor=user, connection_public_id=request.POST.get("connection_id", "")
                )
                message = translation.gettext("GSC connection revoked.")
        except AppError as exc:
            error = exc.message
            status = exc.http_status
    suggestions = list(SeoSuggestion.objects.order_by("-created_at", "-id")[:50])
    topic = request.GET.get("learn") or "titles"
    with translation.override(language):
        return render(
            request,
            "seo/growth.html",
            {
                "language": language,
                "is_home": False,
                "suggestions": [
                    {
                        "model": row,
                        "explanation": _explanation(row, language),
                    }
                    for row in suggestions
                ],
                "connections": services.public_gsc_connections(),
                "sync_runs": services.latest_sync_runs(),
                "learning": services.learning_answer(topic, language),
                "learning_topic": topic,
                "can_manage": can(user, "seo.manage"),
                "can_approve": can(user, "seo.approve"),
                "can_gsc": can(user, "seo.gsc.manage"),
                "pending_state": pending_state,
                "error": error,
                "message": message,
                "seo": _seo(request, language, translation.gettext("Growth"), f"/{language}/growth/"),
            },
            status=status,
        )
