"""Forms for capability-checked inventory administration views."""

from __future__ import annotations

from django import forms

from apps.l2.inventory.models import READINESS_CHOICES, UNIT_INITIAL_STATES, UNIT_STATE_CHOICES


class ReceivePoolForm(forms.Form):
    product_public_id = forms.UUIDField(label="Catalog product UUID")
    readiness_class = forms.ChoiceField(label="Readiness class", choices=READINESS_CHOICES)
    quantity = forms.IntegerField(label="Quantity", min_value=1)
    batch_ref = forms.UUIDField(label="Batch reference UUID", required=False)
    location = forms.CharField(label="Location", max_length=255, required=False)
    notes = forms.CharField(label="Notes", widget=forms.Textarea, required=False)
    reason = forms.CharField(label="Reason", widget=forms.Textarea, required=False)
    idempotency_key = forms.CharField(label="Idempotency key", max_length=120, required=False)


class ReceiveUnitForm(forms.Form):
    product_public_id = forms.UUIDField(label="Catalog product UUID")
    animal_ref = forms.UUIDField(label="Animal reference UUID", required=False)
    serial_ref = forms.CharField(label="Serial reference", max_length=128, required=False)
    batch_ref = forms.UUIDField(label="Batch reference UUID", required=False)
    state = forms.ChoiceField(
        label="Initial state",
        choices=[(s, s.replace("_", " ").title()) for s in UNIT_INITIAL_STATES],
    )
    notes = forms.CharField(label="Notes", widget=forms.Textarea, required=False)
    reason = forms.CharField(label="Reason", widget=forms.Textarea, required=False)
    idempotency_key = forms.CharField(label="Idempotency key", max_length=120, required=False)

    def clean(self):
        cleaned = super().clean() or {}
        if not cleaned.get("animal_ref") and not (cleaned.get("serial_ref") or "").strip():
            raise forms.ValidationError("Provide animal_ref or serial_ref.")
        return cleaned


class AdjustPoolForm(forms.Form):
    quantity_delta = forms.IntegerField(
        label="Quantity delta (positive receipt correction or negative removal)"
    )
    reason = forms.CharField(label="Reason", widget=forms.Textarea)
    reference_type = forms.CharField(label="Reference type", max_length=64, required=False)
    reference_id = forms.CharField(label="Reference ID", max_length=128, required=False)
    idempotency_key = forms.CharField(label="Idempotency key", max_length=120, required=False)

    def clean_quantity_delta(self):
        value = self.cleaned_data["quantity_delta"]
        if value == 0:
            raise forms.ValidationError("Quantity delta cannot be zero.")
        return value


class ReclassifyPoolForm(forms.Form):
    target_readiness_class = forms.ChoiceField(label="Target readiness class", choices=READINESS_CHOICES)
    quantity = forms.IntegerField(label="Quantity", min_value=1)
    reason = forms.CharField(label="Reason", widget=forms.Textarea)
    target_pool_id = forms.IntegerField(label="Existing target pool ID (optional)", required=False)
    idempotency_key = forms.CharField(label="Idempotency key", max_length=120, required=False)


class ReclassifyUnitForm(forms.Form):
    target_state = forms.ChoiceField(label="Target state", choices=UNIT_STATE_CHOICES)
    reason = forms.CharField(label="Reason", widget=forms.Textarea)
    idempotency_key = forms.CharField(label="Idempotency key", max_length=120, required=False)


class ReasonForm(forms.Form):
    reason = forms.CharField(label="Reason", widget=forms.Textarea)


class ShipmentActionForm(forms.Form):
    shipment_ref = forms.UUIDField(label="Shipment reference UUID")
    reason = forms.CharField(label="Reason", widget=forms.Textarea, required=False)


class ReserveStockForm(forms.Form):
    submission_key = forms.UUIDField(label="Submission key (idempotency UUID)")
    order_ref = forms.UUIDField(label="Order reference UUID", required=False)
    order_line_ref = forms.UUIDField(label="Order line reference UUID")
    product_public_id = forms.UUIDField(label="Catalog product UUID")
    quantity = forms.IntegerField(label="Quantity", min_value=1)
    pool_id = forms.IntegerField(label="Explicit stock pool ID (optional for pooled stock)", required=False)
    unit_id = forms.IntegerField(
        label="Explicit stock unit ID (required for individual stock)", required=False
    )
    reason = forms.CharField(label="Reason", widget=forms.Textarea, required=False)

    def clean(self):
        cleaned = super().clean() or {}
        if cleaned.get("pool_id") and cleaned.get("unit_id"):
            raise forms.ValidationError("Choose either a pool or a unit, not both.")
        return cleaned
