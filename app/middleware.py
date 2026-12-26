"""ASGI middleware for request IDs, structured request logging and origin checks."""

from __future__ import annotations

import re
import time
import uuid
from urllib.parse import urlsplit

import structlog
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings
from app.errors import error_response

logger = structlog.get_logger(__name__)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_ALLOWED_DEV_ORIGINS = frozenset({"localhost", "127.0.0.1", "testserver"})


class RequestContextMiddleware:
    """Attach a request ID, log each request and add the X-Request-ID header.

    Query strings, headers and bodies are not logged because they can carry
    tokens or personal data.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_request_id = headers.get("x-request-id", "")
        if _REQUEST_ID_PATTERN.fullmatch(incoming_request_id):
            request_id = incoming_request_id
        else:
            request_id = uuid.uuid4().hex

        structlog.contextvars.bind_contextvars(request_id=request_id)
        start = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                response_headers = MutableHeaders(scope=message)
                response_headers.setdefault("x-request-id", request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.info(
                "http_request",
                method=str(scope.get("method", "")),
                path=str(scope.get("path", "")),
                status_code=status_code,
                duration_ms=duration_ms,
            )
            structlog.contextvars.clear_contextvars()


def _origin_allowed(origin: str, settings: Settings) -> bool:
    try:
        parsed = urlsplit(origin)
        port = parsed.port
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    scheme = parsed.scheme.lower()
    if not scheme or not parsed.netloc:
        return False
    normalized = f"{scheme}://{host}" + (f":{port}" if port is not None else "")
    if normalized in settings.cors_origin_list:
        return True
    if settings.domain is not None and host == settings.domain:
        if scheme == "https":
            return True
        if not settings.is_prod and scheme == "http":
            return True
    if not settings.is_prod:
        return scheme in {"http", "https"} and host in _ALLOWED_DEV_ORIGINS
    return False


class OriginCheckMiddleware:
    """Reject cross-origin state-changing requests from unknown origins."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") == "http" and str(scope.get("method", "")).upper() not in {
            "GET",
            "HEAD",
            "OPTIONS",
        }:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin and not _origin_allowed(origin, self._settings):
                response = JSONResponse(
                    status_code=403,
                    content=error_response("FORBIDDEN", "Origin not allowed"),
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
