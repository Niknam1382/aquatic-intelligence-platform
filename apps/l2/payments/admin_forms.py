"""Staff admin forms for payment reconciliation and settlement facts."""

from __future__ import annotations

from django import forms

from apps.l2.payments.models import PaymentSettlement


class ResolveAttemptForm(forms.Form):
    resolution = forms.ChoiceField(
        choices=[
            ("resolved_not_paid", "Resolved not paid (provider evidence shows no capture)"),
            ("resolved_captured", "Resolved captured (provider evidence shows capture)"),
        ]
    )
    reason = forms.CharField(label="Reason (required)", widget=forms.Textarea(attrs={"rows": 2}))
    evidence_ref = forms.CharField(label="Provider evidence reference", required=False)


class RecordSettlementForm(forms.ModelForm):
    class Meta:
        model = PaymentSettlement
        fields = (
            "provider_code",
            "settlement_reference",
            "settlement_date",
            "gross_amount_rial",
            "fee_amount_rial",
            "net_amount_rial",
            "evidence_ref",
        )
