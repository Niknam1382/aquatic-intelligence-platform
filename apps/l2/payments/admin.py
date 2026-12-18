"""Staff Django Admin for payments.

Read-only inspection of intents, attempts, callback receipts, and issues.
Approved staff POST actions: verify/inquiry, operator resolution with recorded
evidence, settlement recording, and provider enable/disable. No admin action
can mark an order paid directly; only verified capture changes financial state.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse

from apps.l0.core.errors import AppError, PermissionDeniedError
from apps.l1.identity.capabilities import can as user_can
from apps.l2.payments import services
from apps.l2.payments.admin_forms import (
    RecordSettlementForm,
    ResolveAttemptForm,
)
from apps.l2.payments.models import (
    PaymentAttempt,
    PaymentIntent,
    PaymentProvider,
    PaymentReconciliationIssue,
    PaymentSettlement,
    ProviderCallbackLog,
)


def _cap(user: Any, capability: str) -> bool:
    return bool(
        getattr(user, "is_active", False)
        and getattr(user, "is_staff", False)
        and user_can(user, capability)
    )


class PaymentsReadOnlyAdmin(admin.ModelAdmin):
    view_capability = "payments.view"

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


class PaymentActionMixin:
    def _require(self, request: HttpRequest, capability: str) -> None:
        if not getattr(request.user, "is_staff", False) or not user_can(request.user, capability):
            raise DjangoPermissionDenied("Missing required payment capability.")

    def _service(self, request: HttpRequest, callback: Any, success: str) -> Any:
        try:
            result = callback()
        except PermissionDeniedError as exc:
            raise DjangoPermissionDenied(str(exc)) from exc
        except AppError as exc:
            messages.error(request, f"{exc.code}: {exc.message}")
            return None
        messages.success(request, success)
        return result


@admin.register(PaymentProvider)
class PaymentProviderAdmin(PaymentActionMixin, PaymentsReadOnlyAdmin):
    change_form_template = "admin/payments/paymentprovider/change_form.html"
    list_display = ("code", "display_name", "enabled", "environment", "priority", "currency_code")
    ordering = ("priority", "code")
    readonly_fields: ClassVar[Any] = [field.name for field in PaymentProvider._meta.fields]
    fields = readonly_fields

    def get_urls(self):
        custom = [
            path(
                "<path:object_id>/toggle/",
                self.admin_site.admin_view(self.toggle_view),
                name="payments_paymentprovider_toggle",
            )
        ]
        return custom + super().get_urls()

    def change_view(
        self, request: HttpRequest, object_id: str, form_url: str = "", extra_context: Any = None
    ):
        provider = get_object_or_404(PaymentProvider, pk=object_id)
        extra = dict(extra_context or {})
        extra["can_toggle"] = _cap(request.user, "payments.provider.manage")
        extra["toggle_url"] = reverse("admin:payments_paymentprovider_toggle", args=[provider.pk])
        extra["provider_obj"] = provider
        return super().change_view(request, object_id, form_url, extra_context=extra)

    def toggle_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        self._require(request, "payments.provider.manage")
        provider = get_object_or_404(PaymentProvider, pk=object_id)
        if request.method != "POST":
            return HttpResponse("Method not allowed", status=405)
        target = not provider.enabled
        self._service(
            request,
            lambda: services.toggle_provider(
                provider.code,
                enabled=target,
                actor=request.user,
                reason=(request.POST.get("reason") or "admin toggle")[:500],
            ),
            f"Provider {provider.code} enabled={target}.",
        )
        from django.shortcuts import redirect

        return redirect(
            reverse("admin:payments_paymentprovider_change", args=[provider.pk])
        )


@admin.register(PaymentIntent)
class PaymentIntentAdmin(PaymentsReadOnlyAdmin):
    list_display = (
        "public_id",
        "order_ref",
        "amount_rial",
        "currency_code",
        "status",
        "provider_code",
        "created_at",
    )
    list_filter = ("status", "provider_code", "currency_code")
    search_fields = ("public_id", "order_ref", "idempotency_key")
    ordering = ("-created_at", "-id")
    readonly_fields: ClassVar[Any] = [field.name for field in PaymentIntent._meta.fields]
    fields = readonly_fields


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(PaymentActionMixin, PaymentsReadOnlyAdmin):
    change_form_template = "admin/payments/paymentattempt/change_form.html"
    list_display = (
        "public_id",
        "intent",
        "attempt_no",
        "provider_code",
        "status",
        "amount_rial",
        "ref_id",
        "created_at",
    )
    list_filter = ("status", "provider_code")
    search_fields = ("public_id", "provider_reference", "intent__public_id")
    ordering = ("-created_at", "-id")
    readonly_fields: ClassVar[Any] = [field.name for field in PaymentAttempt._meta.fields]
    fields = readonly_fields

    def get_urls(self):
        custom = [
            path(
                "<path:object_id>/verify/",
                self.admin_site.admin_view(self.verify_view),
                name="payments_paymentattempt_verify",
            )
        ]
        return custom + super().get_urls()

    def change_view(
        self, request: HttpRequest, object_id: str, form_url: str = "", extra_context: Any = None
    ):
        attempt = get_object_or_404(PaymentAttempt, pk=object_id)
        extra = dict(extra_context or {})
        extra["can_reconcile"] = _cap(request.user, "payments.reconcile")
        extra["verify_url"] = reverse("admin:payments_paymentattempt_verify", args=[attempt.pk])
        return super().change_view(request, object_id, form_url, extra_context=extra)

    def verify_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        self._require(request, "payments.reconcile")
        attempt = get_object_or_404(PaymentAttempt, pk=object_id)
        if request.method != "POST":
            return HttpResponse("Method not allowed", status=405)
        self._service(
            request,
            lambda: services.verify_attempt(attempt.public_id, actor=request.user),
            "Server-side verification/inquiry executed.",
        )
        from django.shortcuts import redirect

        return redirect(reverse("admin:payments_paymentattempt_change", args=[attempt.pk]))


@admin.register(PaymentReconciliationIssue)
class PaymentReconciliationIssueAdmin(PaymentActionMixin, PaymentsReadOnlyAdmin):
    change_form_template = "admin/payments/reconciliationissue/change_form.html"
    list_display = ("public_id", "intent", "attempt", "kind", "priority", "status", "opened_at")
    list_filter = ("status", "priority", "kind")
    search_fields = ("public_id", "intent__public_id", "kind")
    ordering = ("-opened_at", "-id")
    readonly_fields: ClassVar[Any] = [field.name for field in PaymentReconciliationIssue._meta.fields]
    fields = readonly_fields

    def get_urls(self):
        custom = [
            path(
                "<path:object_id>/resolve/",
                self.admin_site.admin_view(self.resolve_view),
                name="payments_reconciliationissue_resolve",
            )
        ]
        return custom + super().get_urls()

    def change_view(
        self, request: HttpRequest, object_id: str, form_url: str = "", extra_context: Any = None
    ):
        issue = get_object_or_404(PaymentReconciliationIssue, pk=object_id)
        extra = dict(extra_context or {})
        extra["can_resolve"] = _cap(request.user, "payments.reconcile") and issue.status == "open"
        extra["resolve_url"] = reverse("admin:payments_reconciliationissue_resolve", args=[issue.pk])
        return super().change_view(request, object_id, form_url, extra_context=extra)

    def resolve_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        self._require(request, "payments.reconcile")
        issue = get_object_or_404(PaymentReconciliationIssue, pk=object_id)
        if issue.attempt_id is None:
            messages.error(request, "This issue has no attempt to resolve through the attempt path.")
            from django.shortcuts import redirect

            return redirect(reverse("admin:payments_reconciliationissue_change", args=[issue.pk]))
        form = ResolveAttemptForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            result = self._service(
                request,
                lambda: services.resolve_attempt(
                    issue.attempt.public_id,  # type: ignore[union-attr]
                    resolution=form.cleaned_data["resolution"],
                    reason=form.cleaned_data["reason"],
                    evidence_ref=form.cleaned_data.get("evidence_ref", ""),
                    actor=request.user,
                ),
                "Attempt resolved with recorded evidence.",
            )
            if result is not None:
                from django.shortcuts import redirect

                return redirect(
                    reverse("admin:payments_reconciliationissue_change", args=[issue.pk])
                )
        context = {
            **self.admin_site.each_context(request),
            "title": "Resolve payment issue",
            "issue": issue,
            "form": form,
            "opts": self.model._meta,
        }
        return TemplateResponse(request, "admin/payments/resolve_issue.html", context)


@admin.register(PaymentSettlement)
class PaymentSettlementAdmin(PaymentActionMixin, PaymentsReadOnlyAdmin):
    list_display = (
        "public_id",
        "provider_code",
        "settlement_reference",
        "settlement_date",
        "gross_amount_rial",
        "fee_amount_rial",
        "net_amount_rial",
        "status",
    )
    search_fields = ("public_id", "provider_code", "settlement_reference")
    ordering = ("-settlement_date", "-id")
    readonly_fields: ClassVar[Any] = [field.name for field in PaymentSettlement._meta.fields]
    fields = readonly_fields

    def get_urls(self):
        custom = [
            path(
                "record/",
                self.admin_site.admin_view(self.record_view),
                name="payments_paymentsettlement_record",
            )
        ]
        return custom + super().get_urls()

    def changelist_view(self, request: HttpRequest, extra_context: Any = None):
        extra = dict(extra_context or {})
        extra["can_record_settlement"] = _cap(request.user, "payments.settlement.manage")
        extra["record_url"] = reverse("admin:payments_paymentsettlement_record")
        return super().changelist_view(request, extra_context=extra)

    def record_view(self, request: HttpRequest) -> HttpResponse:
        self._require(request, "payments.settlement.manage")
        form = RecordSettlementForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            result = self._service(
                request,
                lambda: services.record_settlement(
                    provider_code=str(data["provider_code"]),
                    settlement_reference=str(data["settlement_reference"]),
                    settlement_date=data["settlement_date"],
                    gross_amount_rial=data["gross_amount_rial"],
                    fee_amount_rial=data["fee_amount_rial"] or 0,
                    net_amount_rial=data.get("net_amount_rial"),
                    evidence_ref=str(data.get("evidence_ref") or ""),
                    actor=request.user,
                ),
                "Settlement fact recorded.",
            )
            if result is not None:
                from django.shortcuts import redirect

                return redirect(reverse("admin:payments_paymentsettlement_changelist"))
        context = {
            **self.admin_site.each_context(request),
            "title": "Record provider settlement fact",
            "form": form,
            "opts": self.model._meta,
        }
        return TemplateResponse(request, "admin/payments/record_settlement.html", context)


@admin.register(ProviderCallbackLog)
class ProviderCallbackLogAdmin(PaymentsReadOnlyAdmin):
    list_display = ("provider_code", "outcome", "correlated_attempt", "received_at")
    list_filter = ("provider_code", "outcome")
    ordering = ("-received_at", "-id")
    readonly_fields: ClassVar[Any] = [field.name for field in ProviderCallbackLog._meta.fields]
    fields = readonly_fields
