"""Cart read views and server-derived quote estimates."""

from __future__ import annotations

from typing import Any

from django.conf import settings

from apps.l2.catalog import queries as catalog_queries
from apps.l3.cart.models import CART_ACTIVE, Cart, CartLine


def _checkout_enabled() -> bool:
    return bool(getattr(settings, "AIP_COMMERCE_CHECKOUT_ENABLED", False))


def cart_view(owner_ref: Any, language: str = "fa") -> dict[str, Any]:
    """Return cart lines with live catalog snapshots, blockers, and derived totals.

    Totals are shown only when checkout is enabled (test/dev configuration);
    amounts are integer Rial with no tax, discount, or shipping policy applied.
    """
    cart = Cart.objects.filter(owner_ref=owner_ref, status=CART_ACTIVE).first()
    checkout_enabled = _checkout_enabled()
    if cart is None:
        return {
            "cart": None,
            "lines": [],
            "total_quantity": 0,
            "subtotal_rial": 0,
            "currency_code": "IRR",
            "blockers": [],
            "checkout_enabled": checkout_enabled,
            "show_totals": False,
            "can_checkout": False,
        }
    lines_out: list[dict[str, Any]] = []
    subtotal = 0
    total_quantity = 0
    blockers: list[str] = []
    for line in CartLine.objects.filter(cart=cart).order_by("added_at", "id"):
        snapshot = catalog_queries.purchasable_product(line.product_id, language=language)
        if snapshot is None or not snapshot["price_configured"]:
            available = False
            price = None
        else:
            available = True
            price = int(snapshot["unit_price_rial"])
        line_total = (price * line.quantity) if price is not None else None
        if available:
            subtotal += int(line_total or 0)
            total_quantity += line.quantity
        else:
            blockers.append(str(line.product_id))
        lines_out.append(
            {
                "line": line,
                "product_id": str(line.product_id),
                "quantity": line.quantity,
                "product": snapshot,
                "available": available,
                "unit_price_rial": price,
                "line_total_rial": line_total,
            }
        )
    checkout_enabled = _checkout_enabled()
    can_checkout = bool(
        checkout_enabled and lines_out and not blockers and subtotal > 0
    )
    return {
        "cart": cart,
        "lines": lines_out,
        "total_quantity": total_quantity,
        "subtotal_rial": subtotal,
        "currency_code": "IRR",
        "blockers": blockers,
        "checkout_enabled": checkout_enabled,
        "show_totals": checkout_enabled,
        "can_checkout": can_checkout,
    }


def active_cart(owner_ref: Any) -> Cart | None:
    return Cart.objects.filter(owner_ref=owner_ref, status=CART_ACTIVE).first()
