"""Trusted request context for MCP tool calls.

The authenticated identity is set by the HTTP boundary middleware from the
validated bearer token. Tool functions read it from this context variable and
never accept a user id from tool arguments.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass

from app.errors import AppError


@dataclass(frozen=True, slots=True)
class McpIdentity:
    """Authenticated caller resolved from a bearer token."""

    user_id: uuid.UUID
    token_id: uuid.UUID
    kind: str


_identity_var: ContextVar[McpIdentity | None] = ContextVar("mcp_identity", default=None)


def set_identity(identity: McpIdentity) -> Token[McpIdentity | None]:
    return _identity_var.set(identity)


def reset_identity(token: Token[McpIdentity | None]) -> None:
    _identity_var.reset(token)


def current_identity() -> McpIdentity | None:
    return _identity_var.get()


def require_identity() -> McpIdentity:
    identity = _identity_var.get()
    if identity is None:
        raise AppError(
            "UNAUTHENTICATED",
            "Authentication required",
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return identity
