"""Cart models. A cart is a shopping session; it never reserves stock."""

from __future__ import annotations

import uuid

from django.db import models

CART_ACTIVE = "active"
CART_CONVERTED = "converted"
CART_STATUS_CHOICES = [(CART_ACTIVE, "Active"), (CART_CONVERTED, "Converted")]


class Cart(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    owner_ref = models.UUIDField(help_text="Opaque identity.User.public_id.", db_index=True)
    status = models.CharField(max_length=16, choices=CART_STATUS_CHOICES, default=CART_ACTIVE)
    converted_order_ref = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cart_cart"
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["owner_ref", "status"], name="cart_cart_owner_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "converted"]), name="cart_cart_status_valid"
            ),
            models.UniqueConstraint(
                fields=["owner_ref"],
                condition=models.Q(status="active"),
                name="cart_cart_one_active_per_owner",
            ),
        ]

    def __str__(self) -> str:
        return f"Cart {self.public_id} ({self.status})"


class CartLine(models.Model):
    id = models.BigAutoField(primary_key=True)
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="lines")
    product_id = models.UUIDField(help_text="Opaque catalog Product.public_id.", db_index=True)
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cart_cartline"
        ordering = ["added_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["cart", "product_id"], name="cart_line_cart_product_unique"),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1) & models.Q(quantity__lte=99),
                name="cart_line_quantity_bounded",
            ),
        ]

    def __str__(self) -> str:
        return f"CartLine {self.product_id} x{self.quantity}"
