from __future__ import annotations

import asyncio
import time
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db.session import MAX_OVERFLOW, POOL_SIZE, Database
from app.db.url import normalize_asyncpg_url

TEST_URL = "postgresql+asyncpg://twiggy:test-password@127.0.0.1:5432/twiggy_test"


class _SlowConnection:
    async def __aenter__(self) -> _SlowConnection:
        await asyncio.sleep(30)
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def execute(self, statement: object) -> None:
        return None


class _SlowEngine:
    def connect(self) -> _SlowConnection:
        return _SlowConnection()

    async def dispose(self) -> None:
        return None


class _FailingEngine:
    def connect(self) -> _SlowConnection:
        raise RuntimeError("database connection failed")

    async def dispose(self) -> None:
        return None


class _DisposeTrackingEngine:
    def __init__(self) -> None:
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


def test_engine_uses_asyncpg_dialect() -> None:
    database = Database(TEST_URL)
    assert isinstance(database.engine, AsyncEngine)
    assert database.engine.dialect.name == "postgresql"
    assert database.engine.dialect.driver == "asyncpg"
    assert database.engine.url.host == "127.0.0.1"
    assert database.engine.url.port == 5432
    assert database.engine.pool.size() == POOL_SIZE  # type: ignore[attr-defined]
    assert database.engine.pool._max_overflow == MAX_OVERFLOW  # type: ignore[attr-defined]


def test_neon_url_is_normalized_and_preserves_tls() -> None:
    raw = (
        "postgresql+asyncpg://twiggy:pw@ep-demo.neon.tech/neondb"
        "?sslmode=require&channel_binding=require&application_name=twiggy"
    )
    normalized = normalize_asyncpg_url(raw)
    assert "ssl=require" in normalized
    assert "sslmode" not in normalized
    assert "channel_binding" not in normalized
    assert "application_name=twiggy" in normalized
    assert normalize_asyncpg_url(TEST_URL) == TEST_URL
    with pytest.raises(ValueError, match="sslmode"):
        normalize_asyncpg_url(
            "postgresql+asyncpg://twiggy:pw@ep-demo.neon.tech/neondb?sslmode=sideways"
        )


async def test_session_factory_creates_async_sessions() -> None:
    database = Database(TEST_URL)
    try:
        async with database.session_factory() as session:
            assert isinstance(session, AsyncSession)
            assert session.sync_session.bind is database.engine.sync_engine
    finally:
        await database.dispose()


async def test_ping_times_out_for_a_hanging_connection() -> None:
    database = Database(TEST_URL)
    database._engine = cast(AsyncEngine, _SlowEngine())
    start = time.perf_counter()
    with pytest.raises(TimeoutError):
        await database.ping(0.05)
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0


async def test_ping_propagates_connection_errors() -> None:
    database = Database(TEST_URL)
    database._engine = cast(AsyncEngine, _FailingEngine())
    with pytest.raises(RuntimeError, match="database connection failed"):
        await database.ping(1.0)


async def test_ping_rejects_non_positive_timeout() -> None:
    database = Database(TEST_URL)
    with pytest.raises(ValueError, match="timeout_seconds"):
        await database.ping(0)


async def test_dispose_closes_the_engine() -> None:
    database = Database(TEST_URL)
    tracking_engine = _DisposeTrackingEngine()
    database._engine = cast(AsyncEngine, tracking_engine)
    await database.dispose()
    assert tracking_engine.disposed is True
