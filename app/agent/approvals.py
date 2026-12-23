"""Durable, server-controlled approval state for the Genie Agent.

Approvals bind the authenticated user, conversation, exact confirmation ID,
expiry, and high-value acknowledgement state. Only trusted backend code may
create, grant, acknowledge, invalidate or consume an approval.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentApproval, ChatSession


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def record_pending_approval(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    expires_at: datetime,
    requires_high_value_ack: bool,
) -> AgentApproval:
    """Store a new pending approval after preview_order created a confirmation."""
    await session.execute(
        delete(AgentApproval).where(
            AgentApproval.user_id == user_id,
            AgentApproval.session_id == session_id,
            AgentApproval.consumed_at.is_(None),
        )
    )
    approval = AgentApproval(
        id=uuid.uuid4(),
        user_id=user_id,
        session_id=session_id,
        confirmation_id=confirmation_id,
        expires_at=_utc(expires_at),
        requires_high_value_ack=requires_high_value_ack,
    )
    session.add(approval)
    await session.execute(
        update(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        .values(pending_confirmation_id=confirmation_id)
    )
    await session.flush()
    await session.commit()
    return approval


async def get_latest_unconsumed_approval(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> AgentApproval | None:
    return await session.scalar(
        select(AgentApproval)
        .where(
            AgentApproval.user_id == user_id,
            AgentApproval.session_id == session_id,
            AgentApproval.consumed_at.is_(None),
        )
        .order_by(AgentApproval.created_at.desc(), AgentApproval.id.desc())
        .limit(1)
    )


async def get_latest_approval(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> AgentApproval | None:
    """Return the newest approval for this user and conversation, consumed or not."""
    return await session.scalar(
        select(AgentApproval)
        .where(
            AgentApproval.user_id == user_id,
            AgentApproval.session_id == session_id,
        )
        .order_by(AgentApproval.created_at.desc(), AgentApproval.id.desc())
        .limit(1)
    )


async def record_order_approval(
    session: AsyncSession,
    *,
    approval_id: uuid.UUID,
    now: datetime | None = None,
) -> bool:
    """Grant order approval once. Never grants high-value acknowledgement."""
    current = _utc(now or datetime.now(UTC))
    result = await session.execute(
        update(AgentApproval)
        .where(
            AgentApproval.id == approval_id,
            AgentApproval.approved_at.is_(None),
            AgentApproval.consumed_at.is_(None),
        )
        .values(approved_at=current)
    )
    await session.commit()
    return bool(cast(Any, result).rowcount)


async def record_high_value_acknowledgement(
    session: AsyncSession,
    *,
    approval_id: uuid.UUID,
    now: datetime | None = None,
) -> bool:
    """Record the separate high-value acknowledgement for an approved order."""
    current = _utc(now or datetime.now(UTC))
    result = await session.execute(
        update(AgentApproval)
        .where(
            AgentApproval.id == approval_id,
            AgentApproval.requires_high_value_ack.is_(True),
            AgentApproval.approved_at.is_not(None),
            AgentApproval.high_value_acked_at.is_(None),
            AgentApproval.consumed_at.is_(None),
        )
        .values(high_value_acked_at=current)
    )
    await session.commit()
    return bool(cast(Any, result).rowcount)


async def consume_approval(
    session: AsyncSession,
    *,
    approval_id: uuid.UUID,
    now: datetime | None = None,
) -> bool:
    """Atomically consume an approval. Only one caller can succeed."""
    current = _utc(now or datetime.now(UTC))
    result = await session.execute(
        update(AgentApproval)
        .where(
            AgentApproval.id == approval_id,
            AgentApproval.consumed_at.is_(None),
        )
        .values(consumed_at=current)
        .returning(AgentApproval.id)
    )
    consumed = result.scalar_one_or_none()
    await session.commit()
    return consumed is not None


async def invalidate_pending_approvals(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID | None = None,
) -> None:
    """Delete unconsumed approvals after a cart change."""
    statement = delete(AgentApproval).where(
        AgentApproval.user_id == user_id,
        AgentApproval.consumed_at.is_(None),
    )
    if session_id is not None:
        statement = statement.where(AgentApproval.session_id == session_id)
    await session.execute(statement)
    await session.execute(
        update(ChatSession)
        .where(ChatSession.user_id == user_id)
        .values(pending_confirmation_id=None)
    )
    await session.commit()
