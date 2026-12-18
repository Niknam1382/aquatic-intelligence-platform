"""Order aggregate with separate financial, fulfilment, and stock statuses.

Orders own order identity, immutable order-line snapshots, and order lifecycle
history. Product, payment, and inventory references are opaque UUIDs. Orders
never own payment facts or stock quantities.
"""

from __future__ import annotations

import uuid

from django.db import models

FINANCIAL_UNPAID = "unpaid"
FINANCIAL_PAID = "paid"
FINANCIAL_PARTIALLY_REFUNDED = "partially_refunded"
FINANCIAL_REFUNDED = "refunded"
FINANCIAL_STATUS_CHOICES = [
    (FINANCIAL_UNPAID, "Unpaid"),
    (FINANCIAL_PAID, "Paid"),
    (FINANCIAL_PARTIALLY_REFUNDED, "Partially refunded"),
    (FINANCIAL_REFUNDED, "Refunded"),
]
FINANCIAL_STATUS_VALUES = [value for value, _label in FINANCIAL_STATUS_CHOICES]

FULFILMENT_UNFULFILLED = "unfulfilled"
FULFILMENT_PROCESSING = "processing"
FULFILMENT_PARTIALLY_SHIPPED = "partially_shipped"
FULFILMENT_SHIPPED = "shipped"
FULFILMENT_DELIVERED = "delivered"
FULFILMENT_COMPLETED = "completed"
FULFILMENT_STATUS_CHOICES = [
    (FULFILMENT_UNFULFILLED, "Unfulfilled"),
    (FULFILMENT_PROCESSING, "Processing"),
    (FULFILMENT_PARTIALLY_SHIPPED, "Partially shipped"),
    (FULFILMENT_SHIPPED, "Shipped"),
    (FULFILMENT_DELIVERED, "Delivered"),
    (FULFILMENT_COMPLETED, "Completed"),
]
FULFILMENT_STATUS_VALUES = [value for value, _label in FULFILMENT_STATUS_CHOICES]

STOCK_RESERVED = "reserved"
STOCK_COMMITTED = "committed"
STOCK_PACKED = "packed"
STOCK_PARTIALLY_DISPATCHED = "partially_dispatched"
STOCK_DISPATCHED = "dispatched"
STOCK_NEEDS_STOCK_RESOLUTION = "needs_stock_resolution"
STOCK_SHORTFALL_RESOLVED = "shortfall_resolved"
STOCK_RELEASED = "released"
STOCK_STATUS_CHOICES = [
    (STOCK_RESERVED, "Reserved"),
    (STOCK_COMMITTED, "Committed"),
    (STOCK_PACKED, "Packed"),
    (STOCK_PARTIALLY_DISPATCHED, "Partially dispatched"),
    (STOCK_DISPATCHED, "Dispatched"),
    (STOCK_NEEDS_STOCK_RESOLUTION, "Needs stock resolution"),
    (STOCK_SHORTFALL_RESOLVED, "Shortfall resolved"),
    (STOCK_RELEASED, "Released"),
]
STOCK_STATUS_VALUES = [value for value, _label in STOCK_STATUS_CHOICES]


class Order(models.Model):
    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    customer_ref = models.UUIDField(db_index=True, help_text="Opaque identity.User.public_id.")
    customer_email = models.EmailField(blank=True)
    checkout_submission_key = models.UUIDField(unique=True)
    request_fingerprint = models.CharField(max_length=64)
    currency_code = models.CharField(max_length=3, default="IRR")
    subtotal_rial = models.PositiveBigIntegerField()
    discount_rial = models.PositiveBigIntegerField(default=0)
    tax_rial = models.PositiveBigIntegerField(default=0)
    shipping_rial = models.PositiveBigIntegerField(default=0)
    total_rial = models.PositiveBigIntegerField()
    financial_status = models.CharField(
        max_length=24, choices=FINANCIAL_STATUS_CHOICES, default=FINANCIAL_UNPAID, db_index=True
    )
    fulfilment_status = models.CharField(
        max_length=24, choices=FULFILMENT_STATUS_CHOICES, default=FULFILMENT_UNFULFILLED
    )
    stock_status = models.CharField(
        max_length=24, choices=STOCK_STATUS_CHOICES, default=STOCK_RESERVED, db_index=True
    )
    payment_ref = models.UUIDField(null=True, blank=True)
    captured_amount_rial = models.PositiveBigIntegerField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    stock_shortfall_ref = models.CharField(max_length=64, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "orders_order"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer_ref", "created_at"], name="orders_order_customer_idx"),
            models.Index(
                fields=["financial_status", "stock_status"], name="orders_order_status_idx"
            ),
            models.Index(fields=["created_at"], name="orders_order_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="orders_order_currency_irr"
            ),
            models.CheckConstraint(
                condition=models.Q(financial_status__in=FINANCIAL_STATUS_VALUES),
                name="orders_order_financial_status_",
            ),
            models.CheckConstraint(
                condition=models.Q(fulfilment_status__in=FULFILMENT_STATUS_VALUES),
                name="orders_order_fulfilment_status",
            ),
            models.CheckConstraint(
                condition=models.Q(stock_status__in=STOCK_STATUS_VALUES),
                name="orders_order_stock_status_vali",
            ),
            models.CheckConstraint(
                condition=models.Q(discount_rial__lte=models.F("subtotal_rial")),
                name="orders_order_discount_within_s",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    total_rial=models.F("subtotal_rial")
                    - models.F("discount_rial")
                    + models.F("tax_rial")
                    + models.F("shipping_rial")
                ),
                name="orders_order_total_formula",
            ),
            models.CheckConstraint(
                condition=~models.Q(request_fingerprint=""),
                name="orders_order_fingerprint_nonem",
            ),
        ]

    def __str__(self) -> str:
        return f"Order {self.public_id} ({self.financial_status}/{self.stock_status})"


class OrderLine(models.Model):
    id = models.BigAutoField(primary_key=True)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="lines")
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    product_id = models.UUIDField(db_index=True, help_text="Opaque catalog Product.public_id.")
    sku = models.CharField(max_length=64)
    product_name = models.CharField(max_length=200)
    product_slug = models.CharField(max_length=200, blank=True)
    description_snapshot = models.TextField(blank=True)
    attributes_snapshot = models.JSONField(default=dict, blank=True)
    quantity = models.PositiveIntegerField()
    unit_price_rial = models.PositiveBigIntegerField()
    currency_code = models.CharField(max_length=3, default="IRR")
    discount_rial = models.PositiveBigIntegerField(default=0)
    tax_rial = models.PositiveBigIntegerField(default=0)
    line_total_rial = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "orders_orderline"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["order", "id"], name="orders_line_order_idx"),
            models.Index(fields=["product_id"], name="orders_line_product_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1), name="orders_line_quantity_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price_rial__gte=1),
                name="orders_line_unit_price_positiv",
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="orders_line_currency_irr"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    discount_rial__lte=models.F("unit_price_rial") * models.F("quantity")
                ),
                name="orders_line_discount_within_gr",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    line_total_rial=models.F("unit_price_rial") * models.F("quantity")
                    - models.F("discount_rial")
                    + models.F("tax_rial")
                ),
                name="orders_line_total_formula",
            ),
        ]

    def __str__(self) -> str:
        return f"Line {self.public_id} x{self.quantity}"


class OrderStatusHistory(models.Model):
    id = models.BigAutoField(primary_key=True)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="status_history")
    field_name = models.CharField(max_length=32)
    from_value = models.CharField(max_length=32, blank=True)
    to_value = models.CharField(max_length=32, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "orders_orderstatushistory"
        ordering = ["id"]
        indexes = [models.Index(fields=["order", "id"], name="orders_history_order_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    field_name__in=[
                        "financial_status",
                        "fulfilment_status",
                        "stock_status",
                        "cancelled",
                    ]
                ),
                name="orders_history_field_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.field_name}: {self.from_value} -> {self.to_value}"


class OrderNote(models.Model):
    id = models.BigAutoField(primary_key=True)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="notes")
    author_id = models.UUIDField(null=True, blank=True)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "orders_ordernote"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(body=""), name="orders_note_body_required"),
        ]

    def __str__(self) -> str:
        return f"Note {self.pk}"
