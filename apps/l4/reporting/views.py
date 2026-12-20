"""Reporting management views: role-filtered dashboards, report builder,
saved reports, deterministic exports, and linear scenarios.
"""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_safe

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l1.identity.capabilities import can
from apps.l1.identity.models import Role
from apps.l4.reporting import queries, services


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


def _base_context(request: HttpRequest, language: str, user: Any, title: str, path: str) -> dict[str, Any]:
    return {
        "language": language,
        "is_home": False,
        "seo": {
            "title": title,
            "description": "",
            "canonical": request.build_absolute_uri(path),
            "robots": "noindex, nofollow",
            "og_type": "website",
            "alternate_links": [],
        },
        "can_export": can(user, "reporting.export"),
        "can_manage": can(user, "reporting.manage"),
        "report_types": [
            (code, services.REPORT_LABELS[code]) for code in services.accessible_report_types(user)
        ],
        "all_report_labels": services.REPORT_LABELS,
    }


@require_safe
def dashboard(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view"):
        return HttpResponseForbidden("Reporting access is required.")
    error = ""
    try:
        filters = services.validate_filters(
            {
                "date_from": request.GET.get("date_from") or None,
                "date_to": request.GET.get("date_to") or None,
            }
        )
        data = services.dashboard(user, filters)
    except AppError as exc:
        error = exc.message
        data = {"widgets": [], "role_codes": [], "available_report_types": []}
        filters = {"date_from": None, "date_to": None}
    with translation.override(language):
        context = _base_context(request, language, user, "Reports dashboard", f"/{language}/manage/reports/")
        context.update(
            {
                "data": data,
                "error": error,
                "filters": filters,
                "widgets": [
                    {"widget": widget, "rows": services.report_rows(widget["report"])[:25]}
                    for widget in data["widgets"]
                ],
            }
        )
        return render(request, "reporting/dashboard.html", context, status=400 if error else 200)


@require_http_methods(["GET", "POST"])
def build(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view"):
        return HttpResponseForbidden("Reporting access is required.")
    error = ""
    message = ""
    report = None
    rows: list[tuple[str, Any]] = []
    report_type = request.POST.get("report_type") or request.GET.get("report_type") or ""
    filters: dict[str, Any] = {
        "date_from": request.POST.get("date_from") or request.GET.get("date_from") or None,
        "date_to": request.POST.get("date_to") or request.GET.get("date_to") or None,
    }
    action = request.POST.get("action", "build") if request.method == "POST" else "build"

    if request.method == "POST" and action == "save":
        try:
            saved = services.create_saved_report(
                user,
                name=request.POST.get("name", ""),
                report_type=report_type or "sales_summary",
                filters=filters,
                is_shared=request.POST.get("is_shared") == "on",
            )
            message = f"Saved report created: {saved.name}"
        except AppError as exc:
            error = exc.message

    if report_type or action == "build":
        if not report_type:
            error = error or "Select a report type."
        else:
            try:
                cleaned = services.validate_filters(filters)
                if action == "snapshot":
                    snapshot = services.snapshot_report(user, report_type, cleaned)
                    message = f"Snapshot created: {snapshot.public_id}"
                    report = snapshot.result
                else:
                    report = services.build_report(user, report_type, cleaned)
                filters = cleaned
                rows = services.report_rows(report)
            except AppError as exc:
                error = exc.message

    with translation.override(language):
        context = _base_context(request, language, user, "Build report", f"/{language}/manage/reports/build/")
        context.update(
            {
                "error": error,
                "message": message,
                "report": report,
                "rows": rows,
                "report_type": report_type,
                "filters": {
                    "date_from": filters.get("date_from") or "",
                    "date_to": filters.get("date_to") or "",
                },
                "export_formats": services.EXPORT_FORMATS,
            }
        )
        return render(request, "reporting/build.html", context, status=400 if error else 200)


@require_safe
def export(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view", "reporting.export"):
        return HttpResponseForbidden("Reporting export access is required.")
    report_type = request.GET.get("report_type", "")
    fmt = request.GET.get("format", "csv")
    filters = {
        "date_from": request.GET.get("date_from") or None,
        "date_to": request.GET.get("date_to") or None,
    }
    try:
        result = services.export_report(user, report_type, filters, fmt)
    except AppError as exc:
        with translation.override(language):
            context = _base_context(
                request, language, user, "Export error", f"/{language}/manage/reports/export/"
            )
            context.update({"error": exc.message})
            return render(request, "reporting/build.html", context, status=exc.http_status)
    http_response = HttpResponse(result["content"], content_type=result["content_type"])
    http_response["Content-Disposition"] = f'attachment; filename="{result["filename"]}"'
    http_response["X-Content-Type-Options"] = "nosniff"
    return http_response


@require_http_methods(["GET", "POST"])
def saved(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view"):
        return HttpResponseForbidden("Reporting access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        try:
            result = services.create_saved_report(
                user,
                name=request.POST.get("name", ""),
                report_type=request.POST.get("report_type", "sales_summary"),
                filters={
                    "date_from": request.POST.get("date_from") or None,
                    "date_to": request.POST.get("date_to") or None,
                },
                is_shared=request.POST.get("is_shared") == "on",
            )
            message = f"Saved report created: {result.name}"
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request, language, user, "Saved reports", f"/{language}/manage/reports/saved/"
        )
        context.update(
            {
                "saved_reports": services.list_visible_saved_reports(user),
                "error": error,
                "message": message,
            }
        )
        return render(request, "reporting/saved.html", context, status=400 if error else 200)


@require_http_methods(["GET", "POST"])
def saved_detail(request: HttpRequest, language: str, saved_id: uuid.UUID) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view"):
        return HttpResponseForbidden("Reporting access is required.")
    error = ""
    message = ""
    result: dict[str, Any] | None = None
    try:
        save_snapshot = request.method == "POST" and request.POST.get("action") == "snapshot"
        result = services.run_saved_report(user, saved_id, save_snapshot=save_snapshot)
        if save_snapshot and result["snapshot"] is not None:
            message = f"Snapshot created: {result['snapshot'].public_id}"
    except AppError as exc:
        error = exc.message
    rows = services.report_rows(result["report"]) if result else []
    with translation.override(language):
        context = _base_context(
            request, language, user, "Saved report", f"/{language}/manage/reports/saved/{saved_id}/"
        )
        context.update(
            {
                "result": result,
                "saved": result["saved"] if result else None,
                "report": result["report"] if result else None,
                "rows": rows,
                "error": error,
                "message": message,
                "export_formats": services.EXPORT_FORMATS,
            }
        )
        status = 400 if error else (200 if result else 404)
        return render(request, "reporting/saved_detail.html", context, status=status)


@require_http_methods(["GET", "POST"])
def scenario(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view"):
        return HttpResponseForbidden("Reporting access is required.")
    error = ""
    result = None
    base_type = (
        request.POST.get("base_report_type") or request.GET.get("base_report_type") or "operating_expenses"
    )
    change_percent = request.POST.get("change_percent") or request.GET.get("change_percent") or "0"
    filters = {
        "date_from": request.POST.get("date_from") or request.GET.get("date_from") or None,
        "date_to": request.POST.get("date_to") or request.GET.get("date_to") or None,
    }
    if request.method == "POST" or request.GET.get("change_percent"):
        try:
            result = services.scenario(
                user, base_report_type=base_type, change_percent=change_percent, filters=filters
            )
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(request, language, user, "Scenario", f"/{language}/manage/reports/scenario/")
        context.update(
            {
                "error": error,
                "result": result,
                "base_report_type": base_type,
                "change_percent": change_percent,
                "filters": {
                    "date_from": filters.get("date_from") or "",
                    "date_to": filters.get("date_to") or "",
                },
                "scenario_bases": [
                    ("operating_expenses", services.REPORT_LABELS["operating_expenses"]),
                    ("sales_summary", services.REPORT_LABELS["sales_summary"]),
                ],
            }
        )
        return render(request, "reporting/scenario.html", context, status=400 if error else 200)


@require_safe
def snapshots(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.view"):
        return HttpResponseForbidden("Reporting access is required.")
    visible = []
    for snapshot in services.list_snapshots(user):
        if services.can_access_report(user, snapshot.report_type):
            visible.append(snapshot)
    with translation.override(language):
        context = _base_context(
            request, language, user, "Report snapshots", f"/{language}/manage/reports/snapshots/"
        )
        context.update({"snapshots": visible})
        return render(request, "reporting/snapshots.html", context)


@require_http_methods(["GET", "POST"])
def widgets(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "reporting.manage", "reporting.view"):
        return HttpResponseForbidden("Reporting widget management access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        try:
            if not can(user, "reporting.manage"):
                from apps.l0.core.errors import PermissionDeniedError

                raise PermissionDeniedError("Missing capability: reporting.manage")
            position_raw = (request.POST.get("position") or "0").strip()
            if not position_raw.isdigit():
                raise AppError("position must be a non-negative integer.")
            services.set_widget_config(
                user,
                role_code=request.POST.get("role_code", ""),
                widget_code=request.POST.get("widget_code", ""),
                enabled=request.POST.get("enabled") == "on",
                position=int(position_raw),
            )
            message = "Widget configuration updated."
        except AppError as exc:
            error = exc.message
    configs = queries.list_widget_configs()
    with translation.override(language):
        context = _base_context(
            request, language, user, "Dashboard widgets", f"/{language}/manage/reports/widgets/"
        )
        context.update(
            {
                "configs": configs,
                "widget_options": [(code, services.REPORT_LABELS[code]) for code in services.WIDGET_CODES],
                "roles": list(Role.objects.all().order_by("code")),
                "error": error,
                "message": message,
            }
        )
        return render(request, "reporting/widgets.html", context, status=400 if error else 200)
