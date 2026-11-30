"""Application errors. Messages are safe to show to the owner (no secrets, no SQL)."""

from __future__ import annotations


class AppError(Exception):
    code = "app_error"


class NotFoundError(AppError):
    code = "not_found"


class ValidationFailedError(AppError):
    code = "validation_failed"


class ConflictError(AppError):
    code = "conflict"


class RunAlreadyActiveError(ConflictError):
    code = "run_already_active"
