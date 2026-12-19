from __future__ import annotations

from apps.l0.core.errors import AppError


class GuestLimitReachedError(AppError):
    code = "guest_limit_reached"
    http_status = 401


class RateLimitError(AppError):
    code = "rate_limit_exceeded"
    http_status = 429


class QuotaExceededError(AppError):
    code = "quota_exceeded"
    http_status = 429


class ProviderUnavailableError(AppError):
    code = "provider_unavailable"
    http_status = 503


class ClaimRejectedError(AppError):
    code = "claim_rejected"
    http_status = 409
