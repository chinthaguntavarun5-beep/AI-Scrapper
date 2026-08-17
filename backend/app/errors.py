"""
B-40: uniform error envelope. Every error response, whatever raised it, ends
up as `{"error": {code, message, details}}` -- see `app.main`'s exception
handlers for `AppError` and `RequestValidationError`.
"""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None,
                 code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code

    def to_body(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class UnavailableError(AppError):
    """A dependency the caller asked for is honestly unavailable (e.g. Sheets
    export with no service-account credentials) -- not a generic 500."""
    status_code = 503
    code = "unavailable"
