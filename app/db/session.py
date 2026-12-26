"""Async SQLAlchemy engine and session foundation."""

from __future__ import annotations

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.url import normalize_asyncpg_url

# Small pool for Render Free with Neon PostgreSQL. Neon closes idle
# connections and can scale compute to zero; pre-ping and recycling recover
# stale connections without a restart.
POOL_SIZE = 3
MAX_OVERFLOW = 2
POOL_RECYCLE_SECONDS = 300
POOL_TIMEOUT_SECONDS = 10


class Database:
    """Owns the async engine and session factory for one application instance."""

    def __init__(self, url: str, *, pool_pre_ping: bool = True) -> None:
        self._engine: AsyncEngine = create_async_engine(
            normalize_asyncpg_url(url),
            pool_pre_ping=pool_pre_ping,
            pool_size=POOL_SIZE,
            max_overflow=MAX_OVERFLOW,
            pool_recycle=POOL_RECYCLE_SECONDS,
            pool_timeout=POOL_TIMEOUT_SECONDS,
        )
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self._engine,
            expire_on_commit=False,
            autoflush=False,
        )

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory

    async def ping(self, timeout_seconds: float) -> None:
        """Check the database connection within a timeout. Raises on failure."""
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

        async def _check() -> None:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))

        async with asyncio.timeout(timeout_seconds):
            await _check()

    async def dispose(self) -> None:
        """Close pooled connections during application shutdown."""
        await self._engine.dispose()
