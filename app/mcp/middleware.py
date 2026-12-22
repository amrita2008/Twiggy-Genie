"""HTTP boundary protection for the remote MCP endpoint."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings
from app.db.session import Database
from app.errors import AppError, error_response
from app.mcp.auth import authenticate_bearer, extract_bearer_token
from app.mcp.context import reset_identity, set_identity

logger = logging.getLogger(__name__)

MAX_MCP_BODY_BYTES = 64 * 1024
_DEV_ORIGIN_HOSTS = frozenset({"localhost", "127.0.0.1", "testserver"})
_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def origin_allowed(origin: str | None, settings: Settings) -> bool:
    """Validate an Origin header for MCP.

    An absent Origin is allowed for non-browser clients. When present, only
    the configured ``DOMAIN`` is accepted in production. In development
    without ``DOMAIN``, only loopback clients are accepted. Never use a
    wildcard.
    """
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not scheme or not parsed.netloc or not host:
        return False
    if settings.domain is not None:
        if host != settings.domain:
            return False
        if settings.is_prod:
            return scheme == "https"
        return scheme in {"http", "https"}
    if settings.is_prod:
        return False
    return scheme in {"http", "https"} and host in _DEV_ORIGIN_HOSTS


def _payload_too_large() -> JSONResponse:
    return JSONResponse(
        status_code=413,
        content=error_response("PAYLOAD_TOO_LARGE", "Request body too large"),
    )


def _unauthenticated() -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content=error_response("UNAUTHENTICATED", "Authentication required"),
        headers=_UNAUTHORIZED_HEADERS,
    )


class MCPGuardMiddleware:
    """Protect ``/mcp`` with Origin checks, bearer auth and a 64 KB body cap."""

    def __init__(self, app: ASGIApp, *, settings: Settings, database: Database) -> None:
        self.app = app
        self._settings = settings
        self._database = database

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or scope.get("path") != "/mcp":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        origins = headers.getlist("origin")
        if len(origins) > 1:
            await self._forbidden(scope, receive, send)
            return
        origin = origins[0] if origins else None
        if not origin_allowed(origin, self._settings):
            await self._forbidden(scope, receive, send)
            return

        try:
            token = extract_bearer_token(headers)
            identity = await authenticate_bearer(self._database, token)
        except AppError as exc:
            logger.info("mcp_auth_rejected code=%s", exc.code)
            response = _unauthenticated()
            await response(scope, receive, send)
            return
        except Exception as exc:  # pragma: no cover - defensive boundary
            logger.error("mcp_auth_failed error_type=%s", type(exc).__name__)
            response = JSONResponse(
                status_code=500,
                content=error_response("INTERNAL", "Internal server error"),
            )
            await response(scope, receive, send)
            return

        limited_receive = await _read_limited_body(scope, receive, headers)
        if limited_receive is None:
            response = _payload_too_large()
            await response(scope, receive, send)
            return

        token_ctx = set_identity(identity)
        try:
            await self.app(scope, limited_receive, send)
        finally:
            reset_identity(token_ctx)

    async def _forbidden(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=403,
            content=error_response("FORBIDDEN", "Origin not allowed"),
        )
        await response(scope, receive, send)


async def _read_limited_body(
    scope: Scope,
    receive: Receive,
    headers: Headers,
) -> Receive | None:
    """Read and cache a bounded body, or return None when it exceeds the cap.

    The loop keeps at most ``MAX_MCP_BODY_BYTES`` bytes in memory and rejects
    streamed bodies as soon as the cap is crossed.
    """
    content_length = headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError:
            declared = 0
        if declared > MAX_MCP_BODY_BYTES:
            return None

    cached: list[Message] = []
    received_request = False
    body_complete = False
    trailing: Message | None = None
    chunks = bytearray()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            trailing = message
            break
        received_request = True
        chunk: bytes = message.get("body", b"")
        if len(chunks) + len(chunk) > MAX_MCP_BODY_BYTES:
            return None
        chunks.extend(chunk)
        if not message.get("more_body", False):
            body_complete = True
            break

    if received_request:
        cached.append(
            {
                "type": "http.request",
                "body": bytes(chunks),
                "more_body": not body_complete,
            }
        )
    if trailing is not None:
        cached.append(trailing)

    async def replay() -> Message:
        if cached:
            return cached.pop(0)
        return await receive()

    return replay
