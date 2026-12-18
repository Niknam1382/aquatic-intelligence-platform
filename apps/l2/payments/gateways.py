"""Provider-neutral payment gateway boundary (ADR-011).

Real provider calls never run inside a database transaction or row lock.
No live provider adapter is enabled in Mission A4: the deterministic test
adapter is available only in tests or an explicitly enabled local development
run, and production settings force it off.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from django.conf import settings

from apps.l0.core.errors import ConfigurationError, UnavailableError


class GatewayError(RuntimeError):
    """Base gateway failure."""


class GatewayTimeout(GatewayError):
    """Provider call timed out or connection was lost; outcome is unknown."""


class GatewayUnreadable(GatewayError):
    """Provider response could not be parsed; outcome is unknown."""


@dataclass(frozen=True)
class GatewayCapabilities:
    supports_inquiry: bool = False
    supports_refund: bool = False
    supports_irt: bool = False
    documented: bool = False
    environment: str = "sandbox"


@dataclass(frozen=True)
class PaymentInitiation:
    outcome: str  # accepted | rejected | unknown
    provider_reference: str | None = None
    redirect_url: str = ""
    error_code: str = ""


@dataclass(frozen=True)
class VerificationResult:
    outcome: str
    # verified | already_verified | not_paid | amount_mismatch |
    # invalid_authority | failed | timeout | unreadable
    provider_reference: str | None = None
    amount_rial: int | None = None
    currency_code: str | None = None
    ref_id: str = ""
    fee_rial: int | None = None
    code: int | None = None
    message: str = ""


class PaymentGateway(Protocol):
    code: str

    def capabilities(self) -> GatewayCapabilities: ...

    def create_payment(self, intent: Any, attempt: Any) -> PaymentInitiation: ...

    def verify_payment(
        self,
        intent: Any,
        attempt: Any,
        provider_reference: str,
        expected_amount_rial: int,
        expected_currency: str,
        payload: dict[str, Any],
    ) -> VerificationResult: ...

    def query_payment(
        self, intent: Any, attempt: Any, provider_reference: str
    ) -> VerificationResult: ...


# ---------------------------------------------------------------------------
# Deterministic test adapter (never registered in production runtime)
# ---------------------------------------------------------------------------

_CREATE_SCENARIOS: dict[str, str] = {}
_VERIFY_SCENARIOS: dict[str, str] = {}
_QUERY_SCENARIOS: dict[str, str] = {}


def reset_test_scenarios() -> None:
    _CREATE_SCENARIOS.clear()
    _VERIFY_SCENARIOS.clear()
    _QUERY_SCENARIOS.clear()


def set_create_scenario(order_ref: Any, scenario: str) -> None:
    _CREATE_SCENARIOS[str(order_ref)] = scenario


def set_verify_scenario(provider_reference: str, scenario: str) -> None:
    _VERIFY_SCENARIOS[provider_reference] = scenario


def set_query_scenario(provider_reference: str, scenario: str) -> None:
    _QUERY_SCENARIOS[provider_reference] = scenario


class TestGateway:
    """Deterministic local adapter. It moves no money and is not a live gateway."""

    code = "test"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    def capabilities(self) -> GatewayCapabilities:
        return GatewayCapabilities(
            supports_inquiry=True,
            supports_refund=False,
            supports_irt=False,
            documented=False,
            environment="test",
        )

    def create_payment(self, intent: Any, attempt: Any) -> PaymentInitiation:
        scenario = _CREATE_SCENARIOS.get(
            str(intent.order_ref), str(self.config.get("create_scenario", "accept"))
        )
        if scenario == "timeout":
            raise GatewayTimeout("test adapter: simulated initiation timeout")
        if scenario == "unreadable":
            raise GatewayUnreadable("test adapter: simulated unreadable response")
        if scenario == "reject":
            return PaymentInitiation(outcome="rejected", error_code="test_rejected")
        authority = f"TEST-{attempt.provider_order_id}"
        return PaymentInitiation(
            outcome="accepted",
            provider_reference=authority,
            redirect_url=f"/payments/test-gateway/{authority}/",
        )

    def verify_payment(
        self,
        intent: Any,
        attempt: Any,
        provider_reference: str,
        expected_amount_rial: int,
        expected_currency: str,
        payload: dict[str, Any],
    ) -> VerificationResult:
        scenario = _VERIFY_SCENARIOS.get(
            provider_reference, str(self.config.get("verify_scenario", "success"))
        )
        if scenario == "timeout":
            raise GatewayTimeout("test adapter: simulated verify timeout")
        if scenario == "unreadable":
            return VerificationResult(outcome="unreadable", code=None)
        if scenario == "amount_mismatch":
            return VerificationResult(
                outcome="amount_mismatch",
                provider_reference=provider_reference,
                amount_rial=expected_amount_rial,
                currency_code=expected_currency,
                code=-50,
                message="test adapter: provider reports amount mismatch",
            )
        if scenario == "not_paid":
            return VerificationResult(
                outcome="not_paid",
                provider_reference=provider_reference,
                code=-51,
                message="test adapter: not paid",
            )
        if scenario == "invalid_authority":
            return VerificationResult(
                outcome="invalid_authority",
                provider_reference=provider_reference,
                code=-54,
                message="test adapter: invalid authority",
            )
        if scenario == "wrong_amount_verified":
            return VerificationResult(
                outcome="verified",
                provider_reference=provider_reference,
                amount_rial=expected_amount_rial + 10,
                currency_code=expected_currency,
                ref_id=f"TESTREF-{intent.public_id}",
                fee_rial=0,
                code=100,
            )
        if scenario == "wrong_reference":
            return VerificationResult(
                outcome="verified",
                provider_reference="TEST-OTHER-REFERENCE",
                amount_rial=expected_amount_rial,
                currency_code=expected_currency,
                ref_id=f"TESTREF-{intent.public_id}",
                fee_rial=0,
                code=100,
            )
        if scenario == "already_verified":
            return VerificationResult(
                outcome="already_verified",
                provider_reference=provider_reference,
                amount_rial=expected_amount_rial,
                currency_code=expected_currency,
                ref_id=f"TESTREF-{intent.public_id}",
                fee_rial=0,
                code=101,
            )
        # Default: verified success correlated with the expected values.
        return VerificationResult(
            outcome="verified",
            provider_reference=provider_reference,
            amount_rial=expected_amount_rial,
            currency_code=expected_currency,
            ref_id=f"TESTREF-{intent.public_id}",
            fee_rial=0,
            code=100,
        )

    def query_payment(
        self, intent: Any, attempt: Any, provider_reference: str
    ) -> VerificationResult:
        scenario = _QUERY_SCENARIOS.get(
            provider_reference, str(self.config.get("query_scenario", "verified"))
        )
        if scenario == "timeout":
            raise GatewayTimeout("test adapter: simulated inquiry timeout")
        if scenario == "failed":
            return VerificationResult(
                outcome="not_paid",
                provider_reference=provider_reference,
                code=-51,
                message="test adapter: inquiry FAILED",
            )
        if scenario == "unknown":
            return VerificationResult(
                outcome="unreadable",
                provider_reference=provider_reference,
                code=None,
            )
        return VerificationResult(
            outcome="verified",
            provider_reference=provider_reference,
            amount_rial=attempt.provider_amount,
            currency_code=attempt.provider_currency,
            ref_id=f"TESTREF-{intent.public_id}",
            fee_rial=0,
            code=100,
        )


def test_adapter_available() -> bool:
    if not bool(getattr(settings, "AIP_PAYMENT_TEST_ADAPTER_ENABLED", False)):
        return False
    if bool(getattr(settings, "TESTING", False)):
        return True
    return bool(getattr(settings, "DEBUG", False))


def get_gateway(provider_code: str, provider: Any = None) -> PaymentGateway:
    """Return the adapter for a provider code, enforcing production isolation."""
    if provider_code == "test":
        if not test_adapter_available():
            raise ConfigurationError("The test payment adapter is not available in this runtime.")
        config = getattr(provider, "config", None) or {}
        return TestGateway(config)
    if provider_code == "zarinpal":
        # The Rial-only adapter boundary is designed in ADR-011, but live
        # provider calls require provider/capability verification (ODD-28, ODD-15)
        # and are intentionally disabled in Mission A4.
        raise UnavailableError(
            "The Zarinpal adapter is not enabled. Live payment requires provider "
            "contract verification and configuration."
        )
    raise ConfigurationError(f"Unknown payment provider: {provider_code}")
