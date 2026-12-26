"""Fixtures for Genie Agent integration tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest_asyncio

from app.config import Settings
from app.llm.fake import FakeLLMProvider
from app.main import create_app
from tests.agent.support import AgentEnv
from tests.integration.commerce_support import cleanup_phase2_data


@pytest_asyncio.fixture(autouse=True)
async def agent_cleanup(postgres_url: str) -> AsyncIterator[None]:
    yield
    await cleanup_phase2_data(postgres_url)


@pytest_asyncio.fixture
async def agent_factory(
    postgres_url: str,
    settings_factory: Callable[..., Settings],
) -> AsyncIterator[Callable[..., Any]]:
    """Yield an async context manager factory that starts a real app with lifespan."""

    @asynccontextmanager
    async def start(**overrides: Any) -> AsyncIterator[AgentEnv]:
        configure_llm = bool(overrides.pop("configure_llm", True))
        llm = overrides.pop("llm", None) or FakeLLMProvider()
        overrides.setdefault("database_url", postgres_url)
        settings: Settings = settings_factory(**overrides)
        application = create_app(settings)
        application.state.llm_provider = llm if configure_llm else None
        async with application.router.lifespan_context(application):
            transport = httpx.ASGITransport(app=application, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as rest:
                env = AgentEnv(
                    application=application,
                    rest=rest,
                    postgres_url=postgres_url,
                    llm=llm,
                )
                try:
                    yield env
                finally:
                    await env.close_clients()

    yield start
