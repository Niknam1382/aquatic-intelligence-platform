"""Customer checkout, payment initiation, and order history views."""

from __future__ import annotations

import uuid
from urllib.parse import quote

from django.contrib import messages
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.l0.core import page
from apps.l0.core.errors import AppError, ValidationError
from apps.l2.orders import queries as order_queries
from apps.l2.payments import queries as payment_queries
from apps.l2.payments import services as payment_services
from apps.l3.cart import queries as cart_queries
from apps.l3.checkout import services as checkout_services


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    if page.set_language(request, language) is None:
        request.shell_language = "fa"  # type: ignore[attr-defined]
        with translation.override("fa"):
            return render(
                request,
                "404.html",
                {
                    "language": "fa",
                    "is_home": False,
                    "seo": page.seo_context(request, "fa", page.translate_label("Page not found")),
                },
                status=404,
            )
    return None


def _login_redirect(request: HttpRequest, language: str) -> HttpResponse:
    return HttpResponse(
        status=302,
        headers={"Location": f"/{language}/account/login/?next={quote(request.get_full_path())}"},
    )


def _money_row(view: dict, language: str) -> dict:
    for row in view["lines"]:
        row["unit_price_display"] = page.money(row["unit_price_rial"], language)
        row["line_total_display"] = page.money(row["line_total_rial"], language)
    return view


@require_http_methods(["GET", "POST"])
def checkout_page(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    error = ""
    submission_key = request.POST.get("submission_key") or str(uuid.uuid4())
    if request.method == "POST":
        try:
            key = uuid.UUID(str(submission_key))
        except (ValueError, TypeError):
            error = "Invalid checkout submission."
            key = uuid.uuid4()
        else:
            try:
                result = checkout_services.submit(request.user, key, language=language)
            except AppError as exc:
                with translation.override(language):
                    error = str(translation.gettext(exc.message))
            else:
                return HttpResponseRedirect(f"/{language}/orders/{result.order.public_id}/")
    cart_view = _money_row(cart_queries.cart_view(request.user.public_id, language=language), language)
    cart_view["language"] = language
    cart_view["subtotal_display"] = (
        page.money(cart_view["subtotal_rial"], language) if cart_view["show_totals"] else ""
    )
    context = {
        **cart_view,
        "submission_key": str(submission_key),
        "error": error,
        "language": language,
        "is_home": False,
        "seo": page.seo_context(request, language, page.translate_label("Checkout")),
    }
    with translation.override(language):
        return render(request, "checkout/checkout.html", context, status=400 if error else 200)


@require_safe
def order_list(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    orders = order_queries.list_orders_for_customer(request.user.public_id)
    rows = [
        {
            "order": order,
            "total_display": page.money(order.total_rial, language),
            "is_cancelled": order.cancelled_at is not None,
        }
        for order in orders
    ]
    context = {
        "rows": rows,
        "language": language,
        "is_home": False,
        "seo": page.seo_context(request, language, page.translate_label("Orders")),
    }
    with translation.override(language):
        return render(request, "orders/order_list.html", context)


def _order_context(
    request: HttpRequest, language: str, order: object, *, payment_return: bool = False
) -> dict:
    lines = []
    for line in order.lines.all():  # type: ignore[attr-defined]
        lines.append(
            {
                "line": line,
                "unit_price_display": page.money(line.unit_price_rial, language),
                "line_total_display": page.money(line.line_total_rial, language),
            }
        )
    status = payment_queries.status_for_order(order.public_id)  # type: ignore[attr-defined]
    payment_status = {
        "intent": status["intent"],
        "attempts": status["attempts"],
        "unresolved": status["unresolved"],
        "can_initiate": status["can_initiate"],
        "resume_url": status["resume_url"],
        "latest_attempt": status["attempts"][-1] if status["attempts"] else None,
    }
    return {
        "order": order,
        "lines": lines,
        "subtotal_display": page.money(order.subtotal_rial, language),  # type: ignore[attr-defined]
        "total_display": page.money(order.total_rial, language),  # type: ignore[attr-defined]
        "payment_status": payment_status,
        "checkout_enabled": checkout_services.checkout_enabled(),
        "payment_return": payment_return,
        "language": language,
        "is_home": False,
        "seo": page.seo_context(request, language, page.translate_label("Order details")),
    }


@require_safe
def order_detail(request: HttpRequest, language: str, order_ref: uuid.UUID) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    order = order_queries.order_for_customer(order_ref, request.user.public_id)
    if order is None:
        with translation.override(language):
            return render(
                request,
                "404.html",
                {
                    "language": "fa",
                    "is_home": False,
                    "seo": page.seo_context(request, "fa", page.translate_label("Page not found")),
                },
                status=404,
            )
    context = _order_context(
        request, language, order, payment_return=request.GET.get("payment") == "return"
    )
    with translation.override(language):
        return render(request, "orders/order_detail.html", context)


@require_POST
def order_pay(request: HttpRequest, language: str, order_ref: uuid.UUID) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    order = order_queries.order_for_customer(order_ref, request.user.public_id)
    if order is None:
        with translation.override(language):
            return render(
                request,
                "404.html",
                {
                    "language": "fa",
                    "is_home": False,
                    "seo": page.seo_context(request, "fa", page.translate_label("Page not found")),
                },
                status=404,
            )
    request_id = request.POST.get("request_id") or str(uuid.uuid4())
    intent = payment_services.intent_for_order(order.public_id)
    if intent is None:
        with translation.override(language):
            messages.error(request, translation.gettext("No payment obligation exists for this order."))
        return HttpResponseRedirect(f"/{language}/orders/{order.public_id}/")
    try:
        result = payment_services.initiate(intent.public_id, request_id)
    except AppError as exc:
        with translation.override(language):
            messages.error(request, str(translation.gettext(exc.message)))
        return HttpResponseRedirect(f"/{language}/orders/{order.public_id}/")
    if result.redirect_url:
        return HttpResponseRedirect(result.redirect_url)
    with translation.override(language):
        if result.blocked:
            messages.info(
                request,
                translation.gettext("Payment status is being confirmed. Retry is disabled."),
            )
        else:
            messages.info(request, translation.gettext("Payment initiation did not return a redirect."))
    return HttpResponseRedirect(f"/{language}/orders/{order.public_id}/")


@require_POST
def order_cancel(request: HttpRequest, language: str, order_ref: uuid.UUID) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    order = order_queries.order_for_customer(order_ref, request.user.public_id)
    if order is None:
        with translation.override(language):
            return render(
                request,
                "404.html",
                {
                    "language": "fa",
                    "is_home": False,
                    "seo": page.seo_context(request, "fa", page.translate_label("Page not found")),
                },
                status=404,
            )
    reason = (request.POST.get("reason") or "").strip() or "customer cancelled unpaid order"
    try:
        checkout_services.cancel_unpaid_order(order.public_id, actor=request.user, reason=reason)
    except ValidationError as exc:
        with translation.override(language):
            messages.error(request, str(translation.gettext(exc.message)))
    except AppError as exc:
        with translation.override(language):
            messages.error(request, str(translation.gettext(exc.message)))
    else:
        with translation.override(language):
            messages.success(request, translation.gettext("Order cancelled."))
    return HttpResponseRedirect(f"/{language}/orders/{order.public_id}/")
