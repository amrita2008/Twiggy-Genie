"""Shared pytest fixtures for database-backed integration tests."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Iterator

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from testcontainers.postgres import PostgresContainer

from app.config import AppEnv, Settings, get_settings
from app.main import create_app

VALID_URL = "postgresql+asyncpg://twiggy:test-password@127.0.0.1:5432/twiggy_test"

_MIGRATED_DATABASES: set[str] = set()


def _run_migrations(postgres_url: str) -> None:
    os.environ["DATABASE_URL"] = postgres_url
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    override = os.getenv("TEST_DATABASE_URL")
    if override:
        _run_migrations(override)
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()
        yield override
        return
    with PostgresContainer("postgres:16-alpine") as container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(5432)
        url = (
            f"postgresql+asyncpg://{container.username}:{container.password}"
            f"@{host}:{port}/{container.dbname}"
        )
        _run_migrations(url)
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()
        yield url


@pytest_asyncio.fixture
async def db_engine(postgres_url: str) -> AsyncIterator[AsyncEngine]:
    os.environ["DATABASE_URL"] = postgres_url
    get_settings.cache_clear()
    engine = create_async_engine(postgres_url, pool_pre_ping=True)
    yield engine
    await engine.dispose()
    os.environ.pop("DATABASE_URL", None)
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(bind=connection, expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest_asyncio.fixture
async def app_client(postgres_url: str) -> AsyncIterator[AsyncClient]:
    os.environ["DATABASE_URL"] = postgres_url
    get_settings.cache_clear()
    application = create_app()
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    get_settings.cache_clear()
    os.environ.pop("DATABASE_URL", None)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    get_settings.cache_clear()
    application = create_app()
    yield application
    get_settings.cache_clear()


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_settings.cache_clear()
    # Use _env_file=None to avoid loading .env (environment isolation)
    isolated = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env=AppEnv.dev,
        database_url=SecretStr(VALID_URL),
    )
    yield isolated
    get_settings.cache_clear()


@pytest.fixture
def settings_factory(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Settings]:
    def factory(**overrides: object) -> Settings:
        monkeypatch.setenv("APP_ENV", "dev")
        monkeypatch.setenv("DATABASE_URL", VALID_URL)
        get_settings.cache_clear()
        return Settings(_env_file=None, **overrides)  # type: ignore

    return factory
