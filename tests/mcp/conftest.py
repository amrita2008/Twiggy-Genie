"""Fixtures for MCP integration tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest_asyncio

from app.config import Settings
from app.main import create_app
from tests.integration.commerce_support import cleanup_phase2_data
from tests.mcp.support import McpEnv, cleanup_eval_users


@pytest_asyncio.fixture(autouse=True)
async def mcp_cleanup(postgres_url: str) -> AsyncIterator[None]:
    yield
    await cleanup_phase2_data(postgres_url)
    await cleanup_eval_users(postgres_url)


@pytest_asyncio.fixture
async def mcp_factory(
    postgres_url: str,
    settings_factory: Callable[..., Settings],
) -> AsyncIterator[Callable[..., Any]]:
    """Yield an async context manager factory that starts an app with lifespan."""

    @asynccontextmanager
    async def start(**overrides: Any) -> AsyncIterator[McpEnv]:
        overrides.setdefault("database_url", postgres_url)
        overrides.setdefault("eval_token_enabled", True)
        settings: Settings = settings_factory(**overrides)
        application = create_app(settings)
        async with application.router.lifespan_context(application):
            transport = httpx.ASGITransport(app=application, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as rest:
                yield McpEnv(application=application, rest=rest, postgres_url=postgres_url)

    yield start
