"""Authentication dependency: resolve a bearer token or session cookie to a user."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.tokens import hash_token
from app.db.models import ApiToken
from app.dependencies import get_db_session
from app.errors import AppError

SESSION_COOKIE_NAME = "twiggy_session"


@dataclass(frozen=True, slots=True)
class AuthContext:
    user_id: uuid.UUID
    token_id: uuid.UUID
    kind: str


def unauthenticated_error() -> AppError:
    return AppError(
        "UNAUTHENTICATED",
        "Authentication required",
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _extract_token(request: Request) -> tuple[str | None, bool]:
    header = request.headers.get("authorization")
    if header is not None:
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer" or not value.strip():
            raise unauthenticated_error()
        return value.strip(), False
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie:
        return cookie, True
    return None, False


def extract_request_token(request: Request) -> str:
    """Return the raw bearer or session-cookie token for internal MCP calls."""
    token, _from_cookie = _extract_token(request)
    if token is None:
        raise unauthenticated_error()
    return token


async def resolve_token(session: AsyncSession, token: str) -> AuthContext:
    """Validate an opaque bearer token and return its authenticated identity.

    Shared by REST bearer authentication and the MCP HTTP boundary. Missing,
    unknown, revoked and expired tokens all produce the same 401 error.
    """
    row = await session.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(token)))
    if row is None:
        raise unauthenticated_error()
    if row.revoked_at is not None or row.expires_at <= datetime.now(UTC):
        raise unauthenticated_error()
    return AuthContext(user_id=row.user_id, token_id=row.id, kind=row.kind)


async def get_current_auth(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthContext:
    token, from_cookie = _extract_token(request)
    if token is None:
        raise unauthenticated_error()

    auth = await resolve_token(session, token)
    if from_cookie and auth.kind != "session":
        raise unauthenticated_error()
    return auth


CurrentAuth = Annotated[AuthContext, Depends(get_current_auth)]
