"""Customer cart views (login required; cart never reserves stock)."""

from __future__ import annotations

from urllib.parse import quote

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from apps.l0.core import page
from apps.l0.core.errors import AppError
from apps.l3.cart import queries, services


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


def _render_content(
    request: HttpRequest, language: str, *, status: int = 200, partial: bool = False
) -> HttpResponse:
    owner_ref = request.user.public_id  # type: ignore[union-attr]  # view requires authenticated user
    view = queries.cart_view(owner_ref, language=language)
    for row in view["lines"]:
        row["unit_price_display"] = page.money(row["unit_price_rial"], language)
        row["line_total_display"] = page.money(row["line_total_rial"], language)
    subtotal_display = page.money(view["subtotal_rial"], language) if view["show_totals"] else ""
    context = {
        **view,
        "subtotal_display": subtotal_display,
        "language": language,
        "is_home": False,
        "seo": page.seo_context(request, language, page.translate_label("Cart")),
    }
    with translation.override(language):
        template = "cart/_cart_content.html" if partial else "cart/cart.html"
        return render(request, template, context, status=status)


def _safe_next(request: HttpRequest, value: str, language: str) -> str:
    if value and url_has_allowed_host_and_scheme(
        value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return value
    return f"/{language}/cart/"


@require_http_methods(["GET"])
def cart_detail(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    return _render_content(request, language, partial=request.headers.get("HX-Request") == "true")


@require_POST
def cart_add(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    next_url = _safe_next(request, request.POST.get("next", ""), language)
    try:
        services.add_item(
            request.user.public_id,
            request.POST.get("product_id"),
            request.POST.get("quantity", 1),
            language=language,
        )
    except AppError as exc:
        with translation.override(language):
            messages.error(request, exc.message)
        return HttpResponse(status=302, headers={"Location": next_url})
    with translation.override(language):
        messages.success(request, translation.gettext("Product added to cart."))
    return HttpResponse(status=302, headers={"Location": f"/{language}/cart/"})


@require_POST
def cart_update(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    try:
        services.update_quantity(
            request.user.public_id,
            request.POST.get("product_id"),
            request.POST.get("quantity"),
            language=language,
        )
    except AppError as exc:
        with translation.override(language):
            messages.error(request, exc.message)
    if request.headers.get("HX-Request") == "true":
        return _render_content(request, language, partial=True)
    return HttpResponse(status=302, headers={"Location": f"/{language}/cart/"})


@require_POST
def cart_remove(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    try:
        services.remove_item(request.user.public_id, request.POST.get("product_id"))
    except AppError as exc:
        with translation.override(language):
            messages.error(request, exc.message)
    if request.headers.get("HX-Request") == "true":
        return _render_content(request, language, partial=True)
    return HttpResponse(status=302, headers={"Location": f"/{language}/cart/"})


@require_POST
def cart_clear(request: HttpRequest, language: str) -> HttpResponse:
    guard = _guard(request, language)
    if guard:
        return guard
    if not request.user.is_authenticated:
        return _login_redirect(request, language)
    try:
        services.clear_cart(request.user.public_id)
    except AppError as exc:
        with translation.override(language):
            messages.error(request, exc.message)
    if request.headers.get("HX-Request") == "true":
        return _render_content(request, language, partial=True)
    return HttpResponse(status=302, headers={"Location": f"/{language}/cart/"})
