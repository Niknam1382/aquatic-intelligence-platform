"""Cart services. Adding to a cart never reserves inventory or promises stock."""

from __future__ import annotations

import uuid
from typing import Any

from django.db import IntegrityError, transaction

from apps.l0.core.errors import ConflictError, NotFoundError, ValidationError
from apps.l0.core.money import parse_integer
from apps.l0.jobs import outbox
from apps.l2.catalog import queries as catalog_queries
from apps.l3.cart.models import CART_ACTIVE, CART_CONVERTED, Cart, CartLine

MAX_QUANTITY = 99


def _uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID.") from exc


def _quantity(value: Any) -> int:
    try:
        quantity = parse_integer(value, "quantity", minimum=1)
    except ValueError as exc:
        raise ValidationError("Quantity must be a whole number between 1 and 99.") from exc
    if quantity > MAX_QUANTITY:
        raise ValidationError("Quantity must be a whole number between 1 and 99.")
    return quantity


def _event(cart: Cart) -> None:
    outbox.publish(
        "cart.updated",
        aggregate_type="Cart",
        aggregate_id=cart.public_id,
        payload={"cart_id": str(cart.public_id)},
    )


def get_or_create_cart(owner_ref: Any) -> Cart:
    owner_uuid = _uuid(owner_ref, "owner_ref")
    cart = Cart.objects.filter(owner_ref=owner_uuid, status=CART_ACTIVE).first()
    if cart is not None:
        return cart
    try:
        with transaction.atomic():
            return Cart.objects.create(owner_ref=owner_uuid, status=CART_ACTIVE)
    except IntegrityError:
        existing = Cart.objects.filter(owner_ref=owner_uuid, status=CART_ACTIVE).first()
        if existing is None:
            raise ConflictError("Could not open an active cart for this account.") from None
        return existing


def _require_purchasable(product_id: uuid.UUID, language: str) -> dict[str, Any]:
    snapshot = catalog_queries.purchasable_product(product_id, language=language)
    if snapshot is None:
        raise ValidationError("Product is not available for purchase.", code="product_unavailable")
    if not snapshot["price_configured"]:
        raise ValidationError(
            "Product price is not configured; it cannot be added to a cart.",
            code="price_unavailable",
        )
    return snapshot


def add_item(
    owner_ref: Any, product_public_id: Any, quantity: Any = 1, *, language: str = "fa"
) -> CartLine:
    owner_uuid = _uuid(owner_ref, "owner_ref")
    product_uuid = _uuid(product_public_id, "product_id")
    qty = _quantity(quantity)
    _require_purchasable(product_uuid, language)
    with transaction.atomic():
        cart = get_or_create_cart(owner_uuid)
        cart = Cart.objects.select_for_update().get(pk=cart.pk)
        if cart.status != CART_ACTIVE:
            cart = get_or_create_cart(owner_uuid)
        line = CartLine.objects.filter(cart=cart, product_id=product_uuid).first()
        if line is None:
            line = CartLine.objects.create(cart=cart, product_id=product_uuid, quantity=qty)
        else:
            new_quantity = line.quantity + qty
            if new_quantity > MAX_QUANTITY:
                raise ValidationError(
                    f"Cart line quantity cannot exceed {MAX_QUANTITY}.",
                    code="quantity_limit",
                )
            line.quantity = new_quantity
            line.save(update_fields=["quantity", "updated_at"])
        cart.save(update_fields=["updated_at"])
        _event(cart)
    return line


def update_quantity(
    owner_ref: Any, product_public_id: Any, quantity: Any, *, language: str = "fa"
) -> Cart | None:
    """Set line quantity. Quantity 0 removes the line."""
    owner_uuid = _uuid(owner_ref, "owner_ref")
    product_uuid = _uuid(product_public_id, "product_id")
    try:
        qty = parse_integer(quantity, "quantity", minimum=0)
    except ValueError as exc:
        raise ValidationError("Quantity must be a whole number between 0 and 99.") from exc
    if qty > MAX_QUANTITY:
        raise ValidationError("Quantity must be a whole number between 0 and 99.")
    with transaction.atomic():
        cart = Cart.objects.select_for_update().filter(owner_ref=owner_uuid, status=CART_ACTIVE).first()
        if cart is None:
            raise NotFoundError("Cart not found.")
        line = CartLine.objects.filter(cart=cart, product_id=product_uuid).first()
        if line is None:
            raise NotFoundError("Product is not in the cart.")
        if qty == 0:
            line.delete()
        else:
            _require_purchasable(product_uuid, language)
            line.quantity = qty
            line.save(update_fields=["quantity", "updated_at"])
        cart.save(update_fields=["updated_at"])
        _event(cart)
    return cart


def remove_item(owner_ref: Any, product_public_id: Any) -> Cart:
    owner_uuid = _uuid(owner_ref, "owner_ref")
    product_uuid = _uuid(product_public_id, "product_id")
    with transaction.atomic():
        cart = Cart.objects.select_for_update().filter(owner_ref=owner_uuid, status=CART_ACTIVE).first()
        if cart is None:
            raise NotFoundError("Cart not found.")
        CartLine.objects.filter(cart=cart, product_id=product_uuid).delete()
        cart.save(update_fields=["updated_at"])
        _event(cart)
    return cart


def clear_cart(owner_ref: Any) -> Cart:
    owner_uuid = _uuid(owner_ref, "owner_ref")
    with transaction.atomic():
        cart = Cart.objects.select_for_update().filter(owner_ref=owner_uuid, status=CART_ACTIVE).first()
        if cart is None:
            raise NotFoundError("Cart not found.")
        CartLine.objects.filter(cart=cart).delete()
        cart.save(update_fields=["updated_at"])
        _event(cart)
    return cart


def convert_cart(owner_ref: Any, order_ref: Any) -> Cart | None:
    """Mark the active cart converted and clear its lines (called by checkout)."""
    owner_uuid = _uuid(owner_ref, "owner_ref")
    order_uuid = _uuid(order_ref, "order_ref")
    with transaction.atomic():
        cart = Cart.objects.select_for_update().filter(owner_ref=owner_uuid, status=CART_ACTIVE).first()
        if cart is None:
            return None
        CartLine.objects.filter(cart=cart).delete()
        cart.status = CART_CONVERTED
        cart.converted_order_ref = order_uuid
        cart.save(update_fields=["status", "converted_order_ref", "updated_at"])
        _event(cart)
    return cart
