"""Bearer-token authentication at the MCP HTTP boundary."""

from __future__ import annotations

from starlette.datastructures import Headers

from app.auth.dependencies import AuthContext, resolve_token
from app.db.session import Database
from app.errors import AppError
from app.mcp.context import McpIdentity


def extract_bearer_token(headers: Headers) -> str:
    """Return the bearer token from a single Authorization header, or raise 401."""
    values = headers.getlist("authorization")
    if len(values) != 1:
        raise _unauthenticated()
    scheme, separator, value = values[0].partition(" ")
    if not separator or scheme.lower() != "bearer" or not value.strip():
        raise _unauthenticated()
    return value.strip()


async def authenticate_bearer(database: Database, token: str) -> McpIdentity:
    """Validate a bearer token through the existing Phase 1 token service."""
    try:
        async with database.session_factory() as session:
            auth: AuthContext = await resolve_token(session, token)
    except AppError as exc:
        raise _unauthenticated() from exc
    return McpIdentity(user_id=auth.user_id, token_id=auth.token_id, kind=auth.kind)


def _unauthenticated() -> AppError:
    return AppError(
        "UNAUTHENTICATED",
        "Authentication required",
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )
