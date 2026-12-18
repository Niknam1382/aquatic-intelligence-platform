"""Standard application errors shared by foundation modules."""

from __future__ import annotations


class AppError(Exception):
    """Base class for expected application errors."""

    code = "app_error"
    http_status = 400

    def __init__(self, message: str = "", *, code: str | None = None) -> None:
        if code:
            self.code = code
        self.message = message or self.__class__.__name__
        super().__init__(self.message)


class ValidationError(AppError):
    code = "validation_error"
    http_status = 400


class PermissionDeniedError(AppError):
    code = "permission_denied"
    http_status = 403


class NotFoundError(AppError):
    code = "not_found"
    http_status = 404


class ConflictError(AppError):
    code = "conflict"
    http_status = 409


class UnavailableError(AppError):
    code = "unavailable"
    http_status = 503


class ConfigurationError(AppError):
    code = "configuration_error"
    http_status = 500
