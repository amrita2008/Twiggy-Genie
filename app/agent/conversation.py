"""Conversation persistence, ownership checks and concurrency locking."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChatMessage, ChatSession
from app.db.session import Database


async def create_session(session: AsyncSession, user_id: uuid.UUID) -> ChatSession:
    """Create a new conversation session for the given user."""
    chat_session = ChatSession(user_id=user_id)
    session.add(chat_session)
    await session.flush()
    await session.commit()
    return chat_session


async def get_session(
    session: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID
) -> ChatSession | None:
    """Retrieve a session only if it belongs to the user."""
    result = await session.execute(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def list_sessions(session: AsyncSession, user_id: uuid.UUID) -> list[ChatSession]:
    """List all sessions for the user."""
    result = await session.execute(
        select(ChatSession)
        .where(ChatSession.user_id == user_id)
        .order_by(ChatSession.created_at.desc())
    )
    return list(result.scalars().all())


async def add_message(
    session: AsyncSession,
    session_id: uuid.UUID,
    role: str,
    content: dict[str, Any],
) -> ChatMessage:
    """Append a message to a conversation."""
    msg = ChatMessage(session_id=session_id, role=role, content=content)
    session.add(msg)
    await session.flush()
    await session.commit()
    return msg


async def get_messages(session: AsyncSession, session_id: uuid.UUID) -> list[ChatMessage]:
    """Retrieve all messages for a session in chronological order."""
    result = await session.execute(
        select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.id)
    )
    return list(result.scalars().all())


async def find_user_message_by_client_id(
    session: AsyncSession,
    session_id: uuid.UUID,
    client_message_id: str,
) -> ChatMessage | None:
    return await session.scalar(
        select(ChatMessage)
        .where(
            ChatMessage.session_id == session_id,
            ChatMessage.role == "user",
            ChatMessage.content["client_message_id"].astext == client_message_id,
        )
        .limit(1)
    )


async def find_assistant_reply(
    session: AsyncSession,
    session_id: uuid.UUID,
    client_message_id: str,
) -> ChatMessage | None:
    return await session.scalar(
        select(ChatMessage)
        .where(
            ChatMessage.session_id == session_id,
            ChatMessage.role == "assistant",
            ChatMessage.content["in_reply_to"].astext == client_message_id,
        )
        .order_by(ChatMessage.id.desc())
        .limit(1)
    )


async def set_pending_confirmation(
    session: AsyncSession, session_id: uuid.UUID, confirmation_id: uuid.UUID | None
) -> None:
    """Update the pending confirmation for a session."""
    await session.execute(
        update(ChatSession)
        .where(ChatSession.id == session_id)
        .values(pending_confirmation_id=confirmation_id)
    )
    await session.commit()


@asynccontextmanager
async def conversation_lock(database: Database, session_id: uuid.UUID) -> AsyncIterator[None]:
    """Serialize message processing per conversation using a PostgreSQL lock."""
    digest = hashlib.sha256(str(session_id).encode()).digest()
    key = int.from_bytes(digest[:8], "big", signed=True)
    async with database.session_factory() as lock_session, lock_session.begin():
        await lock_session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        yield
