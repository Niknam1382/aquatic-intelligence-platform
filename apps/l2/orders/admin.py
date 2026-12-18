"""Read-only staff Django Admin for orders.

Orders are created and changed only through domain services. Admin exposes no
add/change/delete controls and no direct status editing.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.contrib import admin
from django.http import HttpRequest

from apps.l1.identity.capabilities import can as user_can
from apps.l2.orders.models import Order, OrderLine, OrderNote, OrderStatusHistory


def _cap(user: Any, capability: str) -> bool:
    return bool(
        getattr(user, "is_active", False)
        and getattr(user, "is_staff", False)
        and user_can(user, capability)
    )


class OrdersReadOnlyAdmin(admin.ModelAdmin):
    view_capability = "orders.view"

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, self.view_capability)

    def has_view_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, self.view_capability)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Order)
class OrderAdmin(OrdersReadOnlyAdmin):
    list_display = (
        "public_id",
        "customer_ref",
        "total_rial",
        "currency_code",
        "financial_status",
        "fulfilment_status",
        "stock_status",
        "created_at",
    )
    list_filter = ("financial_status", "fulfilment_status", "stock_status", "currency_code")
    search_fields = ("public_id", "customer_ref", "checkout_submission_key")
    ordering = ("-created_at", "-id")
    readonly_fields: ClassVar[Any] = [field.name for field in Order._meta.fields]
    fields = readonly_fields

    def get_queryset(self, request: HttpRequest):
        return super().get_queryset(request).prefetch_related("lines", "status_history")


@admin.register(OrderLine)
class OrderLineAdmin(OrdersReadOnlyAdmin):
    list_display = (
        "public_id",
        "order",
        "sku",
        "product_name",
        "quantity",
        "unit_price_rial",
        "line_total_rial",
    )
    search_fields = ("public_id", "order__public_id", "sku", "product_name")
    ordering = ("-id",)
    readonly_fields: ClassVar[Any] = [field.name for field in OrderLine._meta.fields]
    fields = readonly_fields


@admin.register(OrderStatusHistory)
class OrderStatusHistoryAdmin(OrdersReadOnlyAdmin):
    list_display = ("order", "field_name", "from_value", "to_value", "reason", "created_at")
    search_fields = ("order__public_id",)
    ordering = ("-id",)
    readonly_fields: ClassVar[Any] = [field.name for field in OrderStatusHistory._meta.fields]
    fields = readonly_fields


@admin.register(OrderNote)
class OrderNoteAdmin(OrdersReadOnlyAdmin):
    list_display = ("order", "author_id", "created_at")
    ordering = ("-id",)
    readonly_fields: ClassVar[Any] = [field.name for field in OrderNote._meta.fields]
    fields = readonly_fields
