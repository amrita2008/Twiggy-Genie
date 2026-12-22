"""Audit-log helper for blocked security-sensitive actions."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


async def record_blocked(
    session: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    tool: str,
    code: str,
    args: dict[str, Any] | None = None,
) -> None:
    """Persist a blocked outcome in its own transaction.

    Call this after the main transaction has rolled back so the audit row is
    not lost with the failed business operation.
    """
    try:
        session.add(
            AuditLog(
                user_id=user_id,
                tool=tool,
                outcome=f"blocked:{code}",
                args=args,
            )
        )
        await session.commit()
    except Exception:
        await session.rollback()
