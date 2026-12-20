"""Accounting management views (capability-checked, deterministic data)."""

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
from apps.l4.accounting import queries, services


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


def _base_context(request: HttpRequest, language: str, user: Any, title: str, path: str) -> dict[str, Any]:
    return {
        "language": language,
        "is_home": False,
        "seo": _seo(request, title, path),
        "can_settings": can(user, "accounting.settings"),
        "can_expenses": can(user, "accounting.expenses"),
        "can_post": can(user, "accounting.post"),
        "can_reverse": can(user, "accounting.reverse"),
    }


@require_safe
def dashboard(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view"):
        return HttpResponseForbidden("Accounting access is required.")
    with translation.override(language):
        context = _base_context(
            request, language, user, translation.gettext("Accounting"), f"/{language}/manage/accounting/"
        )
        context.update(
            {
                "summary": queries.dashboard_summary(),
                "recent_issues": queries.list_issues(status="open", limit=10),
                "alerts": queries.list_alerts(limit=10),
            }
        )
        return render(request, "accounting/dashboard.html", context)


@require_http_methods(["GET", "POST"])
def accounts(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view", "accounting.settings"):
        return HttpResponseForbidden("Accounting access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "seed":
                result = services.seed_chart_of_accounts(actor=user)
                message = (
                    f"Chart seeded: {len(result['created'])} created, {len(result['existing'])} existing."
                )
            elif action == "create":
                services.create_account(
                    actor=user,
                    code=request.POST.get("code", ""),
                    name=request.POST.get("name", ""),
                    name_fa=request.POST.get("name_fa", ""),
                    account_type=request.POST.get("account_type", "expense"),
                    parent_code=request.POST.get("parent_code") or None,
                )
                message = "Account created."
            else:
                error = "Unknown action."
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Chart of accounts"),
            f"/{language}/manage/accounting/accounts/",
        )
        context.update(
            {
                "accounts": queries.list_accounts(),
                "error": error,
                "message": message,
                "account_types": ["asset", "liability", "equity", "revenue", "expense"],
            }
        )
        return render(request, "accounting/accounts.html", context, status=400 if error else 200)


@require_http_methods(["GET", "POST"])
def expenses(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view", "accounting.expenses"):
        return HttpResponseForbidden("Accounting access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        try:
            services.record_expense(
                actor=user,
                category=request.POST.get("category", "operating"),
                expense_date=request.POST.get("expense_date", ""),
                amount_rial=request.POST.get("amount_rial", ""),
                description=request.POST.get("description", ""),
                credit_account_code=request.POST.get("credit_account_code", "1000"),
                supplier_ref=request.POST.get("supplier_ref", ""),
                invoice_ref=request.POST.get("invoice_ref", ""),
            )
            message = "Expense recorded and posted to the ledger."
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Expenses"),
            f"/{language}/manage/accounting/expenses/",
        )
        context.update({"expenses": queries.list_expenses(), "error": error, "message": message})
        return render(request, "accounting/expenses.html", context, status=400 if error else 200)


@require_http_methods(["GET", "POST"])
def invoices(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view", "accounting.expenses"):
        return HttpResponseForbidden("Accounting access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "create":
                services.record_supplier_invoice(
                    actor=user,
                    invoice_no=request.POST.get("invoice_no", ""),
                    supplier_ref=request.POST.get("supplier_ref", ""),
                    invoice_date=request.POST.get("invoice_date", ""),
                    amount_rial=request.POST.get("amount_rial", ""),
                    description=request.POST.get("description", ""),
                    due_date=request.POST.get("due_date") or None,
                )
                message = "Supplier invoice recorded (AP posting is gated and disabled by default)."
            elif action == "set_status":
                services.set_supplier_invoice_status(
                    actor=user,
                    invoice_id=request.POST.get("invoice_id", ""),
                    status=request.POST.get("status", "verified"),
                )
                message = "Supplier invoice status updated."
            else:
                error = "Unknown action."
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Supplier invoices"),
            f"/{language}/manage/accounting/invoices/",
        )
        context.update({"invoices": queries.list_invoices(), "error": error, "message": message})
        return render(request, "accounting/invoices.html", context, status=400 if error else 200)


@require_safe
def entries(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view"):
        return HttpResponseForbidden("Accounting access is required.")
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Journal entries"),
            f"/{language}/manage/accounting/entries/",
        )
        context.update({"entries": queries.list_entries()})
        return render(request, "accounting/entries.html", context)


@require_http_methods(["GET", "POST"])
def entry_detail(request: HttpRequest, language: str, entry_id: uuid.UUID) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view", "accounting.reverse"):
        return HttpResponseForbidden("Accounting access is required.")
    entry = queries.get_entry(entry_id)
    if entry is None:
        return render(request, "404.html", {}, status=404)
    error = ""
    message = ""
    if request.method == "POST":
        try:
            reversal = services.reverse_entry(
                actor=user,
                entry_id=entry.public_id,
                reason=request.POST.get("reason", ""),
            )
            message = f"Reversal entry created: {reversal.entry_no}"
            entry = queries.get_entry(entry_id)
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Journal entry"),
            f"/{language}/manage/accounting/entries/{entry_id}/",
        )
        context.update({"entry": entry, "error": error, "message": message})
        return render(request, "accounting/entry_detail.html", context, status=400 if error else 200)


@require_http_methods(["GET", "POST"])
def issues(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view", "accounting.post", "accounting.expenses"):
        return HttpResponseForbidden("Accounting access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "run_reconciliation":
                result = services.run_reconciliation()
                message = (
                    f"Reconciliation checked {result['checked_events']} events; "
                    f"created {result['issues_created']} issues."
                )
            elif action == "resolve":
                services.resolve_issue(
                    actor=user,
                    issue_id=request.POST.get("issue_id", ""),
                    status=request.POST.get("status", "resolved"),
                    note=request.POST.get("note", ""),
                )
                message = "Reconciliation issue updated."
            else:
                error = "Unknown action."
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Reconciliation"),
            f"/{language}/manage/accounting/issues/",
        )
        context.update(
            {
                "issues": queries.list_issues(),
                "reconciliation": queries.reconciliation_summary(),
                "error": error,
                "message": message,
            }
        )
        return render(request, "accounting/issues.html", context, status=400 if error else 200)


@require_http_methods(["GET", "POST"])
def snapshots(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return _login_redirect(request, language)
    if not _staff_allowed(request, "accounting.view", "accounting.post"):
        return HttpResponseForbidden("Accounting access is required.")
    error = ""
    message = ""
    if request.method == "POST":
        try:
            snapshot = services.create_period_snapshot(
                actor=user,
                period_start=request.POST.get("period_start", ""),
                period_end=request.POST.get("period_end", ""),
                label=request.POST.get("label", ""),
            )
            message = f"Period snapshot created: {snapshot.public_id}"
        except AppError as exc:
            error = exc.message
    with translation.override(language):
        context = _base_context(
            request,
            language,
            user,
            translation.gettext("Period snapshots"),
            f"/{language}/manage/accounting/snapshots/",
        )
        context.update({"snapshots": queries.list_snapshots(), "error": error, "message": message})
        return render(request, "accounting/snapshots.html", context, status=400 if error else 200)
