"""Django system checks for the foundation security baseline."""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Warning, register
from django.utils.csp import CSP


@register()
def check_csp_baseline(app_configs: object = None, **kwargs: object) -> list[Error | Warning]:
    issues: list[Error | Warning] = []
    csp = getattr(settings, "SECURE_CSP", {}) or {}
    script_values = csp.get("script-src", []) if isinstance(csp, dict) else []
    if isinstance(script_values, str):
        script_values = [script_values]
    if CSP.UNSAFE_INLINE in script_values or CSP.UNSAFE_EVAL in script_values:
        issues.append(
            Error(
                "SECURE_CSP must not allow unsafe-inline or unsafe-eval scripts.",
                id="observability.E001",
            )
        )
    middleware = getattr(settings, "MIDDLEWARE", [])
    if not csp or "django.middleware.csp.ContentSecurityPolicyMiddleware" not in middleware:
        issues.append(
            Error(
                "CSP middleware and SECURE_CSP must be configured.",
                id="observability.E002",
            )
        )
    return issues


@register()
def check_mfa_admin_boundary(app_configs: object = None, **kwargs: object) -> list[Error | Warning]:
    """Production must not expose /admin/ while the approved MFA gate is absent."""
    issues: list[Error | Warning] = []
    if (
        not settings.DEBUG
        and not getattr(settings, "TESTING", False)
        and not getattr(settings, "AIP_MFA_ENFORCED", False)
    ):
        issues.append(
            Error(
                "MFA enforcement is disabled outside development/testing. "
                "Production administrative access requires AIP_MFA_ENFORCED=True.",
                id="observability.E003",
            )
        )
    return issues


@register()
def check_production_secret(app_configs: object = None, **kwargs: object) -> list[Error | Warning]:
    issues: list[Error | Warning] = []
    if not settings.DEBUG and not getattr(settings, "TESTING", False):
        secret = getattr(settings, "SECRET_KEY", "")
        if len(secret) < 50:
            issues.append(
                Warning(
                    "SECRET_KEY is shorter than 50 characters.",
                    id="observability.W001",
                )
            )
        if getattr(settings, "SECURE_SSL_REDIRECT", False) is False:
            issues.append(
                Warning(
                    "SECURE_SSL_REDIRECT is disabled outside development.",
                    id="observability.W002",
                )
            )
    return issues
