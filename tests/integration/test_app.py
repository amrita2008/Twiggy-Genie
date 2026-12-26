from __future__ import annotations

import io
import json
import re
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.responses import Response

from app.api.auth import set_session_cookie
from app.config import Settings
from app.db.session import Database
from app.logging import configure_logging
from app.main import create_app, get_database

TEST_URL = "postgresql+asyncpg://twiggy:test-password@127.0.0.1:5432/twiggy_test"


class StubDatabase:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.timeouts: list[float] = []
        self.ping_calls = 0

    async def ping(self, timeout_seconds: float) -> None:
        self.ping_calls += 1
        self.timeouts.append(timeout_seconds)
        if self.error is not None:
            raise self.error


def _override_database(app: FastAPI, stub: StubDatabase) -> None:
    app.dependency_overrides[get_database] = lambda: stub


async def test_create_app_stores_settings_and_database(settings: Settings) -> None:
    application = create_app(settings)
    assert application.state.settings is settings
    assert isinstance(application.state.database, Database)
    await application.state.database.dispose()


async def test_create_app_uses_configured_gemini_model(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(
        gemini_api_key="test-key-not-real",
        gemini_model="gemini-3.5-flash-lite",
    )
    application = create_app(settings)
    try:
        provider = application.state.llm_provider
        assert provider is not None
        assert provider.model == "gemini-3.5-flash-lite"
    finally:
        database: Database = application.state.database
        await database.dispose()


async def test_healthz_is_liveness_only(client: AsyncClient, app: FastAPI) -> None:
    stub = StubDatabase(error=RuntimeError("database should not be touched"))
    _override_database(app, stub)

    response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert stub.ping_calls == 0


async def test_readyz_returns_200_when_database_responds(
    client: AsyncClient, app: FastAPI, settings: Settings
) -> None:
    stub = StubDatabase()
    _override_database(app, stub)

    response = await client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
    assert stub.timeouts == [settings.db_connect_timeout_seconds]


async def test_readyz_returns_503_with_error_envelope_when_database_fails(
    client: AsyncClient, app: FastAPI
) -> None:
    stub = StubDatabase(error=RuntimeError("password=s3cr3t connection refused"))
    _override_database(app, stub)

    response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "NOT_READY",
            "message": "Service is not ready",
            "details": {"database": "unavailable"},
        }
    }
    assert "s3cr3t" not in response.text


async def test_readyz_returns_503_on_database_timeout(client: AsyncClient, app: FastAPI) -> None:
    stub = StubDatabase(error=TimeoutError())
    _override_database(app, stub)

    response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "NOT_READY"


async def test_readiness_with_unreachable_database_returns_503(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(
        database_url="postgresql+asyncpg://twiggy:test-password@127.0.0.1:1/twiggy",
        db_connect_timeout_seconds=1.0,
    )
    application = create_app(settings)
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            response = await async_client.get("/readyz")
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "NOT_READY"
    finally:
        database: Database = application.state.database
        await database.dispose()


async def test_unknown_route_returns_standard_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "NOT_FOUND", "message": "Not Found", "details": {}}
    }


async def test_method_not_allowed_returns_standard_error_envelope(
    client: AsyncClient,
) -> None:
    response = await client.post("/healthz")

    assert response.status_code == 405
    body = response.json()
    assert body["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert body["error"]["message"] == "Method Not Allowed"
    assert body["error"]["details"] == {}


async def test_unhandled_exception_returns_generic_500(client: AsyncClient, app: FastAPI) -> None:
    @app.get("/_test_boom")
    async def _test_boom() -> dict[str, str]:
        raise RuntimeError("internal-secret-detail")

    response = await client.get("/_test_boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL", "message": "Internal server error", "details": {}}
    }
    assert "internal-secret-detail" not in response.text


async def test_request_id_header_is_generated_and_echoed(client: AsyncClient) -> None:
    response = await client.get("/healthz")
    generated = response.headers.get("x-request-id")
    assert generated is not None
    assert re.fullmatch(r"[0-9a-f]{32}", generated)

    echoed = await client.get("/healthz", headers={"X-Request-ID": "client.req-123"})
    assert echoed.headers.get("x-request-id") == "client.req-123"

    replaced = await client.get("/healthz", headers={"X-Request-ID": "bad id with spaces!"})
    replaced_id = replaced.headers.get("x-request-id")
    assert replaced_id is not None
    assert replaced_id != "bad id with spaces!"
    assert re.fullmatch(r"[0-9a-f]{32}", replaced_id)


async def test_request_logging_uses_request_id_and_omits_query_string(
    client: AsyncClient,
) -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)

    response = await client.get(
        "/healthz?token=query-secret-value", headers={"X-Request-ID": "req-log-check"}
    )

    assert response.status_code == 200
    output = stream.getvalue()
    assert "query-secret-value" not in output

    request_logs: list[dict[str, Any]] = []
    for line in output.strip().splitlines():
        entry: dict[str, Any] = json.loads(line)
        if entry.get("event") == "http_request":
            request_logs.append(entry)

    assert len(request_logs) == 1
    log_entry = request_logs[0]
    assert log_entry["request_id"] == "req-log-check"
    assert log_entry["method"] == "GET"
    assert log_entry["path"] == "/healthz"
    assert log_entry["status_code"] == 200
    assert isinstance(log_entry["duration_ms"], float | int)


async def test_configured_frontend_origin_cors_and_origin_check(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(cors_origins="http://localhost:5173")
    application = create_app(settings)
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            preflight = await client.options(
                "/api/auth/login",
                headers={
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            assert preflight.status_code == 200
            assert preflight.headers.get("access-control-allow-origin") == ("http://localhost:5173")
            assert preflight.headers.get("access-control-allow-credentials") == "true"

            blocked = await client.post(
                "/api/auth/login",
                headers={"Origin": "https://evil.example"},
                json={},
            )
            assert blocked.status_code == 403
            assert blocked.headers.get("access-control-allow-origin") is None

            allowed = await client.post(
                "/api/auth/login",
                headers={"Origin": "http://localhost:5173"},
                json={},
            )
            assert allowed.status_code != 403
            assert allowed.headers.get("access-control-allow-origin") == ("http://localhost:5173")
    finally:
        database: Database = application.state.database
        await database.dispose()


def test_cross_site_cookie_flags_when_configured(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(
        app_env="prod",
        domain="api.example.com",
        gemini_api_key="prod-key",
        database_url="postgresql+asyncpg://twiggy:strong-password@db:5432/twiggy",
        cors_origins="https://app.example.com",
        cookie_samesite="none",
    )
    response = Response()
    set_session_cookie(response, "session-token-value", settings)
    cookie = response.headers["set-cookie"]
    assert "SameSite=none" in cookie
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "Path=/" in cookie
    assert "Partitioned" in cookie

    dev_settings = settings_factory(
        app_env="dev",
        database_url="postgresql+asyncpg://twiggy:local@localhost:5432/twiggy",
        cookie_samesite="lax",
    )
    dev_response = Response()
    set_session_cookie(dev_response, "session-token-value", dev_settings)
    dev_cookie = dev_response.headers["set-cookie"]
    assert "Partitioned" not in dev_cookie
    assert "Secure" not in dev_cookie


async def test_lifespan_disposes_database(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    disposed = False
    database: Database = app.state.database
    original_dispose = database.dispose

    async def tracking_dispose() -> None:
        nonlocal disposed
        disposed = True
        await original_dispose()

    monkeypatch.setattr(database, "dispose", tracking_dispose)

    async with app.router.lifespan_context(app):
        pass

    assert disposed is True
