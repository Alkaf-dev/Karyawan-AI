from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "app_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "permission_denied"


class AuthenticationError(AppError):
    status_code = 401
    code = "authentication_error"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"


class ProviderNotConfiguredError(AppError):
    status_code = 503
    code = "provider_not_configured"


class IntegrationNotConfiguredError(AppError):
    status_code = 503
    code = "integration_not_configured"


class MediaToolNotConfiguredError(AppError):
    status_code = 503
    code = "media_tool_not_configured"


class BudgetExceededError(AppError):
    status_code = 402
    code = "budget_exceeded"


class ApprovalRequiredError(AppError):
    status_code = 409
    code = "approval_required"


class PlatformCapabilityError(AppError):
    status_code = 400
    code = "platform_capability_unavailable"


class ExternalServiceError(AppError):
    status_code = 502
    code = "external_service_error"


class ProviderBusyError(ExternalServiceError):
    """The AI provider is overloaded or its (free) quota is used up; `details` says until when."""

    status_code = 503
    code = "provider_busy"
