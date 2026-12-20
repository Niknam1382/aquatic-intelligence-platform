"""Support and DOA claim views (customer-scoped and staff review)."""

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
from apps.l0.media.storage import get_storage
from apps.l1.identity.capabilities import can
from apps.l3.support import queries, services


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES:
        with translation.override("fa"):
            return render(request, "404.html", {}, status=404)
    if not i18n.language_enabled(language):
        with translation.override(language):
            return render(request, "404.html", {}, status=404)
    return None


def _login_redirect(request: HttpRequest, language: str) -> HttpResponse:
    return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")


def _staff_allowed(request: HttpRequest, *capabilities: str) -> bool:
    user = getattr(request, "user", None)
    if not (user is not None and user.is_authenticated and user.is_active and user.is_staff):
        return False
    return any(can(user, capability) for capability in capabilities)


def _seo(request: HttpRequest, title: str, path: str) -> dict[str, Any]:
    return {
        "title": title,
        "description": "",
        "canonical": request.build_absolute_uri(path),
        "robots": "noindex, nofollow",
        "og_type": "website",
        "alternate_links": [],
    }


@require_safe
def support_home(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    assert user is not None
    with translation.override(language):
        return render(
            request,
            "support/home.html",
            {
                "language": language,
                "is_home": False,
                "claims": queries.list_claims_for_customer(user.public_id),
                "tickets": queries.list_tickets_for_customer(user.public_id),
                "seo": _seo(request, translation.gettext("Support"), f"/{language}/support/"),
            },
        )


@require_http_methods(["GET", "POST"])
def claim_new(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    error = ""
    values: dict[str, Any] = {}
    if request.method == "POST":
        values = request.POST.dict()
        try:
            claim = services.open_doa_claim(
                actor=user,
                order_ref=request.POST.get("order_ref") or None,
                order_line_ref=request.POST.get("order_line_ref") or None,
                reported_condition=request.POST.get("reported_condition", ""),
                reported_issue_date=request.POST.get("reported_issue_date", ""),
                description=request.POST.get("description", ""),
                evidence_files=request.FILES.getlist("evidence"),
            )
            return redirect(f"/{language}/support/claims/{claim.public_id}/")
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        return render(
            request,
            "support/claim_new.html",
            {
                "language": language,
                "is_home": False,
                "error": error,
                "values": values,
                "seo": _seo(
                    request, translation.gettext("New DOA claim"), f"/{language}/support/claims/new/"
                ),
            },
            status=400 if error else 200,
        )


def _claim_for_request(
    request: HttpRequest, language: str, claim_id: uuid.UUID
) -> tuple[HttpResponse | None, Any, bool]:
    """Return (error_response, claim, is_staff_view)."""
    response = _guard(request, language)
    if response is not None:
        return response, None, False
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language), None, False
    assert user is not None
    if _staff_allowed(request, "support.view", "support.decide"):
        claim = queries.get_claim_for_staff(claim_id)
        if claim is None:
            return render(request, "404.html", {}, status=404), None, True
        return None, claim, True
    claim = queries.get_claim_for_customer(user.public_id, claim_id)
    if claim is None:
        return render(request, "404.html", {}, status=404), None, False
    return None, claim, False


@require_safe
def claim_detail(request: HttpRequest, language: str, claim_id: uuid.UUID) -> HttpResponse:
    error_response, claim, _is_staff = _claim_for_request(request, language, claim_id)
    if error_response is not None:
        return error_response
    assert claim is not None
    with translation.override(language):
        return render(
            request,
            "support/claim_detail.html",
            {
                "language": language,
                "is_home": False,
                "claim": claim,
                "evidence": queries.list_evidence(claim),
                "decisions": queries.list_decisions(claim),
                "seo": _seo(request, claim.claim_no, f"/{language}/support/claims/{claim.public_id}/"),
            },
        )


@require_safe
def claim_evidence(
    request: HttpRequest,
    language: str,
    claim_id: uuid.UUID,
    evidence_id: uuid.UUID,
) -> HttpResponse:
    error_response, claim, _is_staff = _claim_for_request(request, language, claim_id)
    if error_response is not None:
        return error_response
    assert claim is not None
    evidence = queries.get_evidence(claim, evidence_id)
    if evidence is None:
        return HttpResponseNotFound("Evidence not found.")
    try:
        content = get_storage().open(evidence.media_asset.storage_key)
    except Exception:
        return HttpResponseNotFound("Evidence not found.")
    response = HttpResponse(content, content_type=evidence.media_asset.mime_type)
    response["Content-Disposition"] = f'attachment; filename="{evidence.original_filename[:100]}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@require_safe
def manage_claims(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "support.view", "support.decide"):
        return HttpResponseForbidden("Support management access is required.")
    with translation.override(language):
        return render(
            request,
            "support/manage_claims.html",
            {
                "language": language,
                "is_home": False,
                "claims": queries.list_all_claims(),
                "tickets": queries.list_all_tickets(),
                "seo": _seo(request, translation.gettext("Support claims"), f"/{language}/manage/support/"),
            },
        )


@require_http_methods(["GET", "POST"])
def manage_claim_detail(request: HttpRequest, language: str, claim_id: uuid.UUID) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "support.view", "support.decide"):
        return HttpResponseForbidden("Support management access is required.")
    claim = queries.get_claim_for_staff(claim_id)
    if claim is None:
        return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "decide":
                if not can(user, "support.decide"):
                    raise AppError("Claim decision capability is required.")
                services.decide_claim(
                    actor=user,
                    claim_id=claim.public_id,
                    decision=request.POST.get("decision", "review_noted"),
                    note=request.POST.get("note", ""),
                )
                message = "Review decision recorded (no compensation applied)."
            elif action == "internal_note":
                services.add_internal_note(
                    actor=user,
                    claim_id=claim.public_id,
                    note=request.POST.get("note", ""),
                )
                message = "Internal note added."
            elif action == "request_compensation":
                services.request_compensation(actor=user, claim_id=claim.public_id)
            else:
                error = "Unknown action."
        except AppError as exc:
            error = exc.message
        claim = queries.get_claim_for_staff(claim_id)
        if claim is None:
            return render(request, "404.html", {}, status=404)
    with translation.override(language):
        return render(
            request,
            "support/manage_claim_detail.html",
            {
                "language": language,
                "is_home": False,
                "claim": claim,
                "evidence": queries.list_evidence(claim),
                "decisions": queries.list_decisions(claim),
                "error": error,
                "message": message,
                "can_decide": can(user, "support.decide"),
                "seo": _seo(request, claim.claim_no, f"/{language}/manage/support/claims/{claim.public_id}/"),
            },
            status=400 if error else 200,
        )
