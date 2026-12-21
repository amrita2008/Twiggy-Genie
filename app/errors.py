"""Standard API error envelope and exception handlers."""

from __future__ import annotations

from typing import Any, cast

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ExceptionHandler

logger = structlog.get_logger(__name__)

_STATUS_TO_CODE: dict[int, str] = {
    400: "INVALID_INPUT",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    429: "RATE_LIMITED",
    503: "NOT_READY",
}
_DEFAULT_MESSAGES: dict[int, str] = {
    400: "Invalid input",
    401: "Authentication required",
    403: "Forbidden",
    404: "Not found",
    405: "Method not allowed",
    409: "Conflict",
    413: "Payload too large",
    429: "Too many requests",
    503: "Service unavailable",
}


class AppError(Exception):
    """Application error that maps to the standard error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details: dict[str, Any] = details or {}
        self.headers: dict[str, str] = headers or {}


def error_response(
    code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        }
    }


async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    if exc.status_code >= 500:
        logger.error("app_error", code=exc.code, status_code=exc.status_code)
    else:
        logger.info("app_error", code=exc.code, status_code=exc.status_code)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(exc.code, exc.message, exc.details),
        headers=exc.headers or None,
    )


async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never include raw input values in the response or logs.
    errors = [
        {
            "loc": [str(part) for part in error.get("loc", ())],
            "msg": str(error.get("msg", "")),
            "type": str(error.get("type", "")),
        }
        for error in exc.errors()
    ]
    logger.info("request_validation_failed", error_count=len(errors))
    return JSONResponse(
        status_code=400,
        content=error_response("INVALID_INPUT", "Request validation failed", {"errors": errors}),
    )


async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    status_code = exc.status_code
    if status_code >= 500:
        code = "INTERNAL"
        message = "Internal server error"
        logger.error("http_error", status_code=status_code)
    else:
        code = _STATUS_TO_CODE.get(status_code, "HTTP_ERROR")
        message = (
            exc.detail
            if isinstance(exc.detail, str) and exc.detail
            else _DEFAULT_MESSAGES.get(status_code, "Request failed")
        )
        logger.info("http_error", status_code=status_code, code=code)
    return JSONResponse(
        status_code=status_code,
        content=error_response(code, message),
        headers=exc.headers,
    )


async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled_exception", error_type=type(exc).__name__, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content=error_response("INTERNAL", "Internal server error"),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, cast(ExceptionHandler, app_error_handler))
    app.add_exception_handler(
        RequestValidationError, cast(ExceptionHandler, validation_error_handler)
    )
    app.add_exception_handler(
        StarletteHTTPException, cast(ExceptionHandler, http_exception_handler)
    )
    app.add_exception_handler(Exception, cast(ExceptionHandler, unhandled_exception_handler))
