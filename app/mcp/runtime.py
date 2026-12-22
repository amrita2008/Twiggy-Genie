"""Shared MCP tool runtime: identity, rate limit, database session and errors."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from mcp.types import CallToolResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.session import Database
from app.errors import AppError
from app.mcp.context import McpIdentity, require_identity
from app.mcp.errors import app_error_result, error_payload, error_result
from app.rate_limit import SlidingWindowLimiter
from app.services import audit

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass(slots=True)
class McpRuntime:
    """Dependencies shared by all MCP tool handlers for one application."""

    settings: Settings
    database: Database
    rate_limiter: SlidingWindowLimiter

    async def execute(
        self,
        tool_name: str,
        operation: Callable[[AsyncSession, McpIdentity], Awaitable[T]],
        *,
        audit_errors: bool = False,
        audit_args: dict[str, Any] | None = None,
    ) -> T | CallToolResult:
        """Run one tool with identity, per-user rate limit and structured errors."""
        try:
            identity = require_identity()
        except AppError as exc:
            return app_error_result(exc)

        allowed, retry_after = self.rate_limiter.allow(
            str(identity.user_id),
            limit=self.settings.rate_limit_mcp_per_min,
        )
        if not allowed:
            await self.record_blocked(identity.user_id, tool_name, "RATE_LIMITED", audit_args or {})
            return error_result(
                error_payload(
                    "RATE_LIMITED",
                    details={"retry_after_seconds": retry_after},
                    retryable=True,
                )
            )

        try:
            async with self.database.session_factory() as session:
                return await operation(session, identity)
        except AppError as exc:
            if audit_errors:
                await self.record_blocked(identity.user_id, tool_name, exc.code, audit_args or {})
            return app_error_result(exc)
        except Exception:
            logger.exception("mcp_tool_failed", extra={"tool": tool_name})
            return error_result(error_payload("INTERNAL", retryable=True))

    async def record_blocked(
        self,
        user_id: uuid.UUID,
        tool_name: str,
        code: str,
        args: dict[str, Any],
    ) -> None:
        try:
            async with self.database.session_factory() as session:
                await audit.record_blocked(
                    session,
                    user_id=user_id,
                    tool=tool_name,
                    code=code,
                    args=args,
                )
        except Exception:  # pragma: no cover - audit must not mask tool errors
            logger.warning("mcp_audit_failed", extra={"tool": tool_name, "code": code})
