"""Integration tests for REST per-user rate limiting."""

from __future__ import annotations

import io
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.logging import configure_logging
from app.main import create_app
from tests.integration.commerce_support import phase2_cleanup, signup_user  # noqa: F401

pytestmark = pytest.mark.asyncio


@asynccontextmanager
async def _client(
    settings_factory: Callable[..., Settings], postgres_url: str, **overrides: object
) -> AsyncIterator[AsyncClient]:
    settings = settings_factory(database_url=postgres_url, **overrides)
    application = create_app(settings)
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        await application.state.database.dispose()


async def test_default_rest_limit_allows_120_requests_then_returns_429(
    app_client: AsyncClient,
) -> None:
    await signup_user(app_client, diet="veg")
    for _ in range(120):
        response = await app_client.get("/api/cart")
        assert response.status_code == 200, response.text

    rejected = await app_client.get("/api/cart")
    assert rejected.status_code == 429
    body = rejected.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["message"] == "Too many requests"
    retry_after = rejected.headers.get("retry-after")
    assert retry_after is not None
    assert 1 <= int(retry_after) <= 60
    assert body["error"]["details"]["retry_after_seconds"] == int(retry_after)

    # A different authenticated user has an independent bucket.
    await signup_user(app_client, diet="veg")
    other = await app_client.get("/api/cart")
    assert other.status_code == 200


async def test_rest_limit_override_and_logs_do_not_leak_tokens(
    settings_factory: Callable[..., Settings], postgres_url: str
) -> None:
    async with _client(settings_factory, postgres_url, rate_limit_rest_per_min=2) as client:
        await signup_user(client, diet="veg")
        token = client.cookies.get("twiggy_session")
        assert token
        stream = io.StringIO()
        configure_logging("INFO", stream=stream)

        assert (await client.get("/api/cart")).status_code == 200
        assert (await client.get("/api/profile")).status_code == 200
        rejected = await client.get("/api/cart")
        assert rejected.status_code == 429
        assert rejected.json()["error"]["code"] == "RATE_LIMITED"
        assert int(rejected.headers["retry-after"]) >= 1
        assert token not in rejected.text
        assert token not in stream.getvalue()


async def test_spoofed_user_identifier_cannot_change_rate_limit_identity(
    settings_factory: Callable[..., Settings], postgres_url: str
) -> None:
    async with _client(settings_factory, postgres_url, rate_limit_rest_per_min=1) as client:
        await signup_user(client, diet="veg")
        first = await client.get(
            "/api/cart", headers={"X-User-Id": str(uuid.uuid4())}, params={"user_id": "spoof-1"}
        )
        assert first.status_code == 200
        second = await client.get(
            "/api/cart", headers={"X-User-Id": str(uuid.uuid4())}, params={"user_id": "spoof-2"}
        )
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "RATE_LIMITED"


async def test_unauthenticated_requests_stay_on_ip_limits_not_user_limits(
    settings_factory: Callable[..., Settings], postgres_url: str
) -> None:
    async with _client(
        settings_factory,
        postgres_url,
        rate_limit_login_per_min=2,
        rate_limit_rest_per_min=120,
    ) as client:
        for _ in range(2):
            response = await client.post(
                "/api/auth/login",
                json={"email": "nobody@example.com", "password": "wrong-password-1"},
            )
            assert response.status_code == 401
        blocked = await client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "wrong-password-1"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) >= 1

        for _ in range(3):
            unauth = await client.get("/api/cart")
            assert unauth.status_code == 401
            assert unauth.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_health_and_readiness_are_not_counted_by_rest_limit(
    settings_factory: Callable[..., Settings], postgres_url: str
) -> None:
    async with _client(settings_factory, postgres_url, rate_limit_rest_per_min=1) as client:
        await signup_user(client, diet="veg")
        assert (await client.get("/api/cart")).status_code == 200
        assert (await client.get("/api/cart")).status_code == 429

        for _ in range(5):
            health = await client.get("/healthz")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}
        ready = await client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"


async def test_concurrent_requests_cannot_exceed_rest_limit(
    settings_factory: Callable[..., Settings], postgres_url: str
) -> None:
    import asyncio

    async with _client(settings_factory, postgres_url, rate_limit_rest_per_min=5) as client:
        await signup_user(client, diet="veg")
        responses = await asyncio.gather(*(client.get("/api/cart") for _ in range(10)))
        successes = [response for response in responses if response.status_code == 200]
        limited = [response for response in responses if response.status_code == 429]
        assert len(successes) == 5
        assert len(limited) == 5
        assert all(response.json()["error"]["code"] == "RATE_LIMITED" for response in limited)


async def test_rest_mcp_and_chat_limiters_are_distinct(
    settings_factory: Callable[..., Settings], postgres_url: str
) -> None:
    settings = settings_factory(database_url=postgres_url)
    application = create_app(settings)
    try:
        assert application.state.rest_rate_limiter is not application.state.mcp_rate_limiter
        assert application.state.rest_rate_limiter is not application.state.agent_rate_limiter
    finally:
        await application.state.database.dispose()
