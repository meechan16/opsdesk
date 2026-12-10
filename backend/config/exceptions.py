"""Consistent error envelope; never leaks stack traces to clients."""
import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("opsdesk.errors")


class BusinessRuleError(Exception):
    """Raised by service layer when a domain rule is violated (e.g. invalid transition)."""

    def __init__(self, message: str, code: str = "business_rule", http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def api_exception_handler(exc, context):
    if isinstance(exc, BusinessRuleError):
        return Response({"error": {"code": exc.code, "message": exc.message}}, status=exc.http_status)
    if isinstance(exc, DjangoValidationError):
        return Response(
            {"error": {"code": "validation_error", "message": "; ".join(exc.messages)}},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(exc, DjangoPermissionDenied):
        exc_resp = Response({"error": {"code": "forbidden", "message": "Permission denied."}}, status=403)
        return exc_resp
    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled API error")
        return Response(
            {"error": {"code": "server_error", "message": "An unexpected error occurred."}},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    detail = response.data
    if isinstance(exc, Http404):
        message = "Not found."
    elif isinstance(detail, dict) and "detail" in detail:
        message = str(detail["detail"])
    else:
        message = "Request validation failed."
    response.data = {"error": {"code": getattr(exc, "default_code", "error"), "message": message, "fields": detail if isinstance(detail, dict) and "detail" not in detail else None}}
    return response
