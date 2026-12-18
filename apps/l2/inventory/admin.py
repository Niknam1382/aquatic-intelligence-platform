"""Django Admin staff workflows for inventory.

All mutations go through capability-checked inventory services. Model tables
are read-only in admin; no raw counter editing or unrestricted bulk changes
are exposed. High-risk reservation actions are explicit POST forms.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.options import ModelAdmin
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.db.models import Count, Sum
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from apps.l0.core.errors import AppError, PermissionDeniedError
from apps.l1.identity.capabilities import can as user_can
from apps.l2.catalog import queries as catalog_queries
from apps.l2.inventory import queries as inventory_queries
from apps.l2.inventory import services
from apps.l2.inventory.admin_forms import (
    AdjustPoolForm,
    ReasonForm,
    ReceivePoolForm,
    ReceiveUnitForm,
    ReclassifyPoolForm,
    ReclassifyUnitForm,
    ReserveStockForm,
    ShipmentActionForm,
)
from apps.l2.inventory.models import (
    InventoryItem,
    InventoryShortfall,
    StockMovement,
    StockPool,
    StockReconciliation,
    StockReservation,
    StockReservationGroup,
    StockUnit,
)


def _cap(user: Any, capability: str) -> bool:
    return bool(
        getattr(user, "is_active", False) and getattr(user, "is_staff", False) and user_can(user, capability)
    )


class InventoryReadOnlyAdmin(admin.ModelAdmin):
    view_capability = "inventory.view"

    class Media:
        css = {"all": ("admin_inventory.css",)}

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


class InventoryOperationsMixin:
    """Custom admin views requiring an explicit capability and safe error handling."""

    def _require_capability(self, request: HttpRequest, capability: str) -> None:
        if not getattr(request.user, "is_staff", False) or not user_can(request.user, capability):
            raise DjangoPermissionDenied("Missing required inventory capability.")

    def _service_call(self, request: HttpRequest, callback: Any, success_message: str):
        try:
            result = callback()
        except PermissionDeniedError as exc:
            raise DjangoPermissionDenied(str(exc)) from exc
        except AppError as exc:
            messages.error(request, f"{exc.code}: {exc.message}")
            return None, False
        messages.success(request, success_message)
        return result, True


@admin.register(InventoryItem)
class InventoryItemAdmin(InventoryReadOnlyAdmin):
    change_list_template = "admin/inventory/inventoryitem/change_list.html"
    list_display = (
        "id",
        "product_label",
        "tracking_mode",
        "physical_display",
        "reserved_display",
        "committed_display",
        "available_display",
        "returned_display",
        "detail_link",
    )
    list_filter = ("tracking_mode",)
    search_fields = ("product_id",)
    ordering = ("id",)

    def changelist_view(self, request: HttpRequest, extra_context: Any = None) -> HttpResponse:
        self._labels = catalog_queries.catalog_product_labels(
            list(InventoryItem.objects.values_list("product_id", flat=True))
        )
        extra_context = dict(extra_context or {})
        extra_context["can_receive"] = _cap(request.user, "inventory.receive")
        extra_context["can_adjust"] = _cap(request.user, "inventory.adjust")
        return super().changelist_view(request, extra_context=extra_context)

    def get_queryset(self, request: HttpRequest):
        queryset = super().get_queryset(request)
        return queryset.prefetch_related("pools", "units")

    def product_label(self, obj: InventoryItem) -> str:
        return getattr(self, "_labels", {}).get(obj.product_id, str(obj.product_id))

    def _pool_sum(self, obj: InventoryItem, field: str) -> int:
        return sum(getattr(pool, field) for pool in obj.pools.all())

    def _unit_count(self, obj: InventoryItem, states: set[str]) -> int:
        return sum(1 for unit in obj.units.all() if unit.state in states)

    def physical_display(self, obj: InventoryItem) -> int:
        definite = {
            "quarantined",
            "acclimating",
            "unavailable",
            "damaged",
            "available",
            "reserved",
            "committed",
            "packed",
        }
        return self._pool_sum(obj, "on_hand") + self._unit_count(obj, definite)

    def reserved_display(self, obj: InventoryItem) -> int:
        return self._pool_sum(obj, "reserved") + self._unit_count(obj, {"reserved"})

    def committed_display(self, obj: InventoryItem) -> int:
        return self._pool_sum(obj, "committed") + self._unit_count(obj, {"committed", "packed"})

    def available_display(self, obj: InventoryItem) -> int:
        available = sum(
            pool.available for pool in obj.pools.all() if pool.readiness_class == "ready_for_sale"
        )
        return available + self._unit_count(obj, {"available"})

    def returned_display(self, obj: InventoryItem) -> str:
        returned = self._unit_count(obj, {"returned"})
        return f"{returned} (ODD-30 pending)" if returned else "0"

    @admin.display(description="Open")
    def detail_link(self, obj: InventoryItem) -> str:
        return format_html('<a href="{}">View stock</a>', reverse("admin:inventory_stockpool_changelist"))


@admin.register(StockPool)
class StockPoolAdmin(InventoryOperationsMixin, InventoryReadOnlyAdmin):
    change_list_template = "admin/inventory/stockpool/change_list.html"
    list_display = (
        "id",
        "inventory_item",
        "readiness_display",
        "on_hand",
        "reserved",
        "committed",
        "available_display",
        "batch_ref",
        "actions_link",
    )
    list_filter = ("readiness_class",)
    search_fields = ("product_id", "batch_ref")
    readonly_fields = (
        "inventory_item",
        "product_id",
        "batch_ref",
        "readiness_class",
        "on_hand",
        "reserved",
        "committed",
        "unit_cost_rial",
        "location",
        "notes",
        "created_at",
        "updated_at",
    )

    def changelist_view(self, request: HttpRequest, extra_context: Any = None) -> HttpResponse:
        extra_context = dict(extra_context or {})
        extra_context["can_receive"] = _cap(request.user, "inventory.receive")
        extra_context["can_reserve"] = _cap(request.user, "inventory.reserve")
        return super().changelist_view(request, extra_context=extra_context)

    @admin.display(description="Readiness")
    def readiness_display(self, obj: StockPool) -> str:
        if obj.readiness_class == "ready_for_shipping":
            return "ready_for_shipping (not saleable)"
        return obj.readiness_class

    @admin.display(description="Available")
    def available_display(self, obj: StockPool) -> int:
        return obj.available

    @admin.display(description="Adjust")
    def actions_link(self, obj: StockPool) -> str:
        return format_html(
            '<a class="button" href="{}">Adjust</a> <a class="button" href="{}">Reclassify</a>',
            reverse("admin:inventory_stockpool_adjust", args=[obj.pk]),
            reverse("admin:inventory_stockpool_reclassify", args=[obj.pk]),
        )

    def get_urls(self):
        custom = [
            path(
                "receive/",
                self.admin_site.admin_view(self.receive_view),
                name="inventory_stockpool_receive",
            ),
            path(
                "<int:pool_id>/adjust/",
                self.admin_site.admin_view(self.adjust_view),
                name="inventory_stockpool_adjust",
            ),
            path(
                "<int:pool_id>/reclassify/",
                self.admin_site.admin_view(self.reclassify_view),
                name="inventory_stockpool_reclassify",
            ),
        ]
        return custom + super().get_urls()

    def _form_context(self, request: HttpRequest, title: str, form: Any, extra: dict | None = None):
        context = {
            **self.admin_site.each_context(request),
            "title": title,
            "opts": self.model._meta,
            "form": form,
            "has_view_permission": True,
        }
        if extra:
            context.update(extra)
        return context

    def receive_view(self, request: HttpRequest) -> HttpResponse:
        self._require_capability(request, "inventory.receive")
        form = ReceivePoolForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            _, ok = self._service_call(
                request,
                lambda: services.receive_pool_stock(
                    actor=request.user,
                    product_public_id=data["product_public_id"],
                    readiness_class=data["readiness_class"],
                    quantity=data["quantity"],
                    batch_ref=data["batch_ref"],
                    location=data["location"],
                    notes=data["notes"],
                    reason=data["reason"],
                    idempotency_key=data.get("idempotency_key") or None,
                ),
                "Stock pool received with a movement record.",
            )
            if ok:
                return HttpResponseRedirect(reverse("admin:inventory_stockpool_changelist"))
            form = ReceivePoolForm(request.POST)
        return TemplateResponse(
            request,
            "admin/inventory/receive_pool.html",
            self._form_context(request, "Receive grouped stock", form),
        )

    def adjust_view(self, request: HttpRequest, pool_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.adjust")
        pool = StockPool.objects.filter(pk=pool_id).first()
        if pool is None:
            raise DjangoPermissionDenied("Stock pool not found.")
        form = AdjustPoolForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            _, ok = self._service_call(
                request,
                lambda: services.adjust_pool_stock(
                    actor=request.user,
                    pool_id=pool.pk,
                    quantity_delta=data["quantity_delta"],
                    reason=data["reason"],
                    reference_type=data.get("reference_type") or "",
                    reference_id=data.get("reference_id") or "",
                    idempotency_key=data.get("idempotency_key") or None,
                ),
                "Stock adjustment recorded.",
            )
            if ok:
                return HttpResponseRedirect(reverse("admin:inventory_stockpool_changelist"))
            form = AdjustPoolForm(request.POST)
        return TemplateResponse(
            request,
            "admin/inventory/adjust_pool.html",
            self._form_context(
                request,
                f"Adjust pool {pool.pk}",
                form,
                {"pool": pool, "history": inventory_queries.movement_history(pool_id=pool.pk)},
            ),
        )

    def reclassify_view(self, request: HttpRequest, pool_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.adjust")
        pool = StockPool.objects.filter(pk=pool_id).first()
        if pool is None:
            raise DjangoPermissionDenied("Stock pool not found.")
        form = ReclassifyPoolForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            _, ok = self._service_call(
                request,
                lambda: services.reclassify_pools(
                    actor=request.user,
                    source_pool_id=pool.pk,
                    target_readiness_class=data["target_readiness_class"],
                    quantity=data["quantity"],
                    reason=data["reason"],
                    target_pool_id=data.get("target_pool_id") or None,
                    idempotency_key=data.get("idempotency_key") or None,
                ),
                "Readiness transfer recorded.",
            )
            if ok:
                return HttpResponseRedirect(reverse("admin:inventory_stockpool_changelist"))
            form = ReclassifyPoolForm(request.POST)
        return TemplateResponse(
            request,
            "admin/inventory/reclassify_pool.html",
            self._form_context(request, f"Reclassify pool {pool.pk}", form, {"pool": pool}),
        )


@admin.register(StockUnit)
class StockUnitAdmin(InventoryOperationsMixin, InventoryReadOnlyAdmin):
    change_list_template = "admin/inventory/stockunit/change_list.html"
    list_display = (
        "id",
        "inventory_item",
        "animal_ref",
        "serial_ref",
        "state",
        "batch_ref",
        "actions_link",
    )
    list_filter = ("state",)
    search_fields = ("animal_ref", "serial_ref", "product_id")
    readonly_fields = (
        "inventory_item",
        "product_id",
        "animal_ref",
        "serial_ref",
        "batch_ref",
        "state",
        "pool_ref",
        "photo_asset_refs",
        "notes",
        "created_at",
        "updated_at",
    )

    def changelist_view(self, request: HttpRequest, extra_context: Any = None) -> HttpResponse:
        extra_context = dict(extra_context or {})
        extra_context["can_receive"] = _cap(request.user, "inventory.receive")
        return super().changelist_view(request, extra_context=extra_context)

    @admin.display(description="Reclassify")
    def actions_link(self, obj: StockUnit) -> str:
        return format_html(
            '<a class="button" href="{}">Reclassify state</a>',
            reverse("admin:inventory_stockunit_reclassify", args=[obj.pk]),
        )

    def get_urls(self):
        custom = [
            path(
                "receive/",
                self.admin_site.admin_view(self.receive_view),
                name="inventory_stockunit_receive",
            ),
            path(
                "<int:unit_id>/reclassify/",
                self.admin_site.admin_view(self.reclassify_view),
                name="inventory_stockunit_reclassify",
            ),
        ]
        return custom + super().get_urls()

    def receive_view(self, request: HttpRequest) -> HttpResponse:
        self._require_capability(request, "inventory.receive")
        form = ReceiveUnitForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            _, ok = self._service_call(
                request,
                lambda: services.intake_unit(
                    actor=request.user,
                    product_public_id=data["product_public_id"],
                    state=data["state"],
                    animal_ref=data.get("animal_ref"),
                    serial_ref=data.get("serial_ref") or "",
                    batch_ref=data.get("batch_ref"),
                    reason=data["reason"],
                    idempotency_key=data.get("idempotency_key") or None,
                    notes=data["notes"],
                ),
                "Individual stock unit received with a movement record.",
            )
            if ok:
                return HttpResponseRedirect(reverse("admin:inventory_stockunit_changelist"))
            form = ReceiveUnitForm(request.POST)
        context = {
            **self.admin_site.each_context(request),
            "title": "Receive individual stock unit",
            "opts": self.model._meta,
            "form": form,
            "has_view_permission": True,
        }
        return TemplateResponse(request, "admin/inventory/receive_unit.html", context)

    def reclassify_view(self, request: HttpRequest, unit_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.adjust")
        unit = StockUnit.objects.filter(pk=unit_id).first()
        if unit is None:
            raise DjangoPermissionDenied("Stock unit not found.")
        form = ReclassifyUnitForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            _, ok = self._service_call(
                request,
                lambda: services.reclassify_unit(
                    actor=request.user,
                    unit_id=unit.pk,
                    target_state=data["target_state"],
                    reason=data["reason"],
                    idempotency_key=data.get("idempotency_key") or None,
                ),
                "Unit readiness state recorded.",
            )
            if ok:
                return HttpResponseRedirect(reverse("admin:inventory_stockunit_changelist"))
            form = ReclassifyUnitForm(request.POST)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Reclassify unit {unit.pk}",
            "opts": self.model._meta,
            "form": form,
            "unit": unit,
            "history": inventory_queries.movement_history(unit_id=unit.pk),
            "has_view_permission": True,
        }
        return TemplateResponse(request, "admin/inventory/reclassify_unit.html", context)


@admin.register(StockReservationGroup)
class StockReservationGroupAdmin(InventoryOperationsMixin, InventoryReadOnlyAdmin):
    change_form_template = "admin/inventory/stockreservationgroup/change_form.html"
    change_list_template = "admin/inventory/stockreservationgroup/change_list.html"
    list_display = (
        "public_id",
        "submission_key",
        "order_ref",
        "status",
        "payment_hold_reason",
        "expires_at",
        "created_at",
    )
    list_filter = ("status", "payment_hold_reason")
    search_fields = ("public_id", "submission_key", "order_ref")
    readonly_fields = (
        "public_id",
        "submission_key",
        "order_ref",
        "request_fingerprint",
        "status",
        "expires_at",
        "expiry_deferred_until",
        "payment_hold_until",
        "payment_hold_reason",
        "created_at",
        "updated_at",
    )

    def changelist_view(self, request: HttpRequest, extra_context: Any = None) -> HttpResponse:
        extra_context = dict(extra_context or {})
        extra_context["can_reserve"] = _cap(request.user, "inventory.reserve")
        return super().changelist_view(request, extra_context=extra_context)

    def reserve_view(self, request: HttpRequest) -> HttpResponse:
        self._require_capability(request, "inventory.reserve")
        form = ReserveStockForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            line = {
                "order_line_ref": data["order_line_ref"],
                "product_id": str(data["product_public_id"]),
                "quantity": data["quantity"],
            }
            if data.get("pool_id") is not None:
                line["pool_id"] = data["pool_id"]
            if data.get("unit_id") is not None:
                line["unit_id"] = data["unit_id"]
            result, ok = self._service_call(
                request,
                lambda: services.reserve_stock(
                    actor=request.user,
                    submission_key=data["submission_key"],
                    lines=[line],
                    order_ref=data.get("order_ref") or None,
                    reason=data.get("reason") or "",
                ),
                "Reservation recorded with a movement and audit record.",
            )
            if ok and result is not None:
                return HttpResponseRedirect(
                    reverse("admin:inventory_stockreservationgroup_change", args=[result.pk])
                )
        context = {
            **self.admin_site.each_context(request),
            "title": "Record stock reservation",
            "opts": self.model._meta,
            "form": form,
            "has_view_permission": True,
        }
        return TemplateResponse(request, "admin/inventory/reserve_stock.html", context)

    def change_view(
        self,
        request: HttpRequest,
        object_id: str,
        form_url: str = "",
        extra_context: Any = None,
    ) -> HttpResponse:
        extra_context = dict(extra_context or {})
        extra_context.update(
            {
                "can_commit": _cap(request.user, "inventory.commit"),
                "can_dispatch": _cap(request.user, "inventory.dispatch"),
                "reservation_rows": list(
                    StockReservation.objects.filter(group_id=int(object_id))
                    .select_related("pool", "unit")
                    .order_by("id")
                ),
            }
        )
        return super().change_view(request, object_id, form_url, extra_context=extra_context)

    def get_urls(self):
        custom = [
            path(
                "reserve/",
                self.admin_site.admin_view(self.reserve_view),
                name="inventory_stockreservationgroup_reserve",
            ),
            path(
                "<int:group_id>/commit/",
                self.admin_site.admin_view(self.commit_view),
                name="inventory_reservationgroup_commit",
            ),
            path(
                "<int:group_id>/release/",
                self.admin_site.admin_view(self.release_view),
                name="inventory_reservationgroup_release",
            ),
            path(
                "<int:group_id>/release-commitment/",
                self.admin_site.admin_view(self.release_commitment_view),
                name="inventory_reservationgroup_release_commitment",
            ),
            path(
                "<int:group_id>/pack/",
                self.admin_site.admin_view(self.pack_view),
                name="inventory_reservationgroup_pack",
            ),
            path(
                "<int:group_id>/dispatch/",
                self.admin_site.admin_view(self.dispatch_view),
                name="inventory_reservationgroup_dispatch",
            ),
            path(
                "<int:group_id>/deliver/",
                self.admin_site.admin_view(self.deliver_view),
                name="inventory_reservationgroup_deliver",
            ),
        ]
        return custom + super().get_urls()

    def _group_or_denied(self, group_id: int) -> StockReservationGroup:
        group = StockReservationGroup.objects.filter(pk=group_id).first()
        if group is None:
            raise DjangoPermissionDenied("Reservation group not found.")
        return group

    def _back(self, group: StockReservationGroup) -> HttpResponseRedirect:
        return HttpResponseRedirect(reverse("admin:inventory_stockreservationgroup_change", args=[group.pk]))

    def _lines_for_group(self, group: StockReservationGroup, *, mode: str) -> list[dict[str, Any]]:
        totals: dict[Any, int] = {}
        reservations = StockReservation.objects.filter(group=group).order_by("id")
        for reservation in reservations:
            if mode == "pack" or mode == "dispatch":
                if reservation.status not in {"committed", "partially_dispatched"}:
                    continue
                qty = max(reservation.committed_quantity - reservation.dispatched_quantity, 0)
            else:
                if reservation.dispatched_quantity <= 0:
                    continue
                qty = reservation.dispatched_quantity
            if qty > 0:
                totals[reservation.order_line_ref] = totals.get(reservation.order_line_ref, 0) + qty
        return [{"order_line_ref": line_ref, "quantity": qty} for line_ref, qty in totals.items()]

    def commit_view(self, request: HttpRequest, group_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.commit")
        if request.method != "POST":
            raise DjangoPermissionDenied("POST is required for reservation commitment.")
        group = self._group_or_denied(group_id)
        form = ReasonForm(request.POST)
        reason = form.cleaned_data.get("reason", "") if form.is_valid() else ""
        self._service_call(
            request,
            lambda: services.commit_reservation(
                actor=request.user, group_public_id=group.public_id, reason=reason
            ),
            "Reservation committed. Physical on-hand stock did not change.",
        )
        return self._back(group)

    def release_view(self, request: HttpRequest, group_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.commit")
        if request.method != "POST":
            raise DjangoPermissionDenied("POST is required for reservation release.")
        group = self._group_or_denied(group_id)
        form = ReasonForm(request.POST)
        if not form.is_valid():
            messages.error(request, "A reason is required to release a reservation.")
            return self._back(group)
        self._service_call(
            request,
            lambda: services.release_reservation(
                actor=request.user,
                group_public_id=group.public_id,
                reason=form.cleaned_data["reason"],
            ),
            "Reservation released.",
        )
        return self._back(group)

    def release_commitment_view(self, request: HttpRequest, group_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.commit")
        if request.method != "POST":
            raise DjangoPermissionDenied("POST is required for commitment release.")
        group = self._group_or_denied(group_id)
        form = ReasonForm(request.POST)
        if not form.is_valid():
            messages.error(request, "A reason is required to release a commitment.")
            return self._back(group)
        self._service_call(
            request,
            lambda: services.release_commitment(
                actor=request.user,
                group_public_id=group.public_id,
                reason=form.cleaned_data["reason"],
            ),
            "Commitment released before packing/dispatch.",
        )
        return self._back(group)

    def pack_view(self, request: HttpRequest, group_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.dispatch")
        if request.method != "POST":
            raise DjangoPermissionDenied("POST is required for packing.")
        group = self._group_or_denied(group_id)
        form = ShipmentActionForm(request.POST)
        if not form.is_valid():
            messages.error(request, "A valid shipment UUID is required.")
            return self._back(group)
        if not group.order_ref:
            messages.error(request, "Reservation group has no order_ref; packing requires an order.")
            return self._back(group)
        lines = self._lines_for_group(group, mode="pack")
        self._service_call(
            request,
            lambda: services.pack_order_lines(
                actor=request.user,
                order_ref=group.order_ref,
                shipment_ref=form.cleaned_data["shipment_ref"],
                lines=lines,
                reason=form.cleaned_data.get("reason") or "",
            ),
            "Shipment lines packed with zero physical stock delta.",
        )
        return self._back(group)

    def dispatch_view(self, request: HttpRequest, group_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.dispatch")
        if request.method != "POST":
            raise DjangoPermissionDenied("POST is required for dispatch.")
        group = self._group_or_denied(group_id)
        form = ShipmentActionForm(request.POST)
        if not form.is_valid():
            messages.error(request, "A valid shipment UUID is required.")
            return self._back(group)
        if not group.order_ref:
            messages.error(request, "Reservation group has no order_ref; dispatch requires an order.")
            return self._back(group)
        lines = self._lines_for_group(group, mode="dispatch")
        self._service_call(
            request,
            lambda: services.dispatch_order_lines(
                actor=request.user,
                order_ref=group.order_ref,
                shipment_ref=form.cleaned_data["shipment_ref"],
                lines=lines,
                reason=form.cleaned_data.get("reason") or "",
            ),
            "Shipment dispatched. Physical on_hand and committed stock decreased once.",
        )
        return self._back(group)

    def deliver_view(self, request: HttpRequest, group_id: int) -> HttpResponse:
        self._require_capability(request, "inventory.dispatch")
        if request.method != "POST":
            raise DjangoPermissionDenied("POST is required for delivery.")
        group = self._group_or_denied(group_id)
        form = ShipmentActionForm(request.POST)
        if not form.is_valid():
            messages.error(request, "A valid shipment UUID is required.")
            return self._back(group)
        if not group.order_ref:
            messages.error(request, "Reservation group has no order_ref.")
            return self._back(group)
        lines = self._lines_for_group(group, mode="delivery")
        self._service_call(
            request,
            lambda: services.record_delivery(
                actor=request.user,
                order_ref=group.order_ref,
                shipment_ref=form.cleaned_data["shipment_ref"],
                lines=lines,
                reason=form.cleaned_data.get("reason") or "",
            ),
            "Delivery recorded with zero physical stock delta.",
        )
        return self._back(group)


@admin.register(StockReservation)
class StockReservationAdmin(InventoryReadOnlyAdmin):
    list_display = (
        "id",
        "group",
        "order_line_ref",
        "pool",
        "unit",
        "quantity",
        "committed_quantity",
        "dispatched_quantity",
        "status",
        "expires_at",
    )
    list_filter = ("status",)
    search_fields = ("order_line_ref",)


@admin.register(StockMovement)
class StockMovementAdmin(InventoryReadOnlyAdmin):
    list_display = (
        "created_at",
        "kind",
        "quantity",
        "on_hand_delta",
        "reserved_delta",
        "committed_delta",
        "pool",
        "unit",
        "order_ref",
        "shipment_ref",
        "actor_id",
        "idempotency_key",
    )
    list_filter = ("kind",)
    search_fields = ("idempotency_key", "order_ref", "shipment_ref", "reference_id")


@admin.register(StockReconciliation)
class StockReconciliationAdmin(InventoryReadOnlyAdmin):
    list_display = (
        "id",
        "inventory_item",
        "pool",
        "unit",
        "recorded_quantity",
        "counted_quantity",
        "difference",
        "created_at",
    )
    search_fields = ("idempotency_key",)


@admin.register(InventoryShortfall)
class InventoryShortfallAdmin(InventoryReadOnlyAdmin):
    list_display = (
        "id",
        "order_ref",
        "group",
        "inventory_item",
        "requested_quantity",
        "reason",
        "resolved_at",
        "created_at",
    )
    search_fields = ("order_ref",)


# Keep ModelAdmin imported for type checkers and extension points.
_ADMIN_BASE = ModelAdmin
_ = Count, Sum
