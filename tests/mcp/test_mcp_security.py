"""MCP authentication, origin, body-limit, rate-limit and isolation tests."""

from __future__ import annotations

import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import update

from app.auth.tokens import hash_token
from app.db.models import ApiToken
from app.logging import configure_logging
from tests.integration.commerce_support import (
    execute_update,
    fetch_audit_rows,
    insert_rows,
    make_dish,
    make_restaurant,
    unique_prefix,
)
from tests.mcp.support import (
    call_error,
    call_ok,
    create_token_user,
    eval_token,
    mcp_client,
)

pytestmark = pytest.mark.asyncio

INIT_REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "0.1.0"},
    },
}


def _jsonrpc_bytes(size: int | None = None) -> bytes:
    raw = json.dumps(INIT_REQUEST).encode("utf-8")
    if size is not None and size > len(raw):
        raw = raw + (b" " * (size - len(raw)))
    return raw


async def test_missing_invalid_expired_revoked_tokens_return_401(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        body = _jsonrpc_bytes()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }

        missing = await env.rest.post("/mcp", content=body, headers=headers)
        assert missing.status_code == 401
        assert missing.headers.get("www-authenticate") == "Bearer"
        assert missing.json()["error"]["code"] == "UNAUTHENTICATED"

        invalid = await env.rest.post(
            "/mcp",
            content=body,
            headers={**headers, "Authorization": "Bearer not-a-real-token"},
        )
        assert invalid.status_code == 401
        assert invalid.headers.get("www-authenticate") == "Bearer"
        assert invalid.json()["error"] == missing.json()["error"]

        token, _ = await create_token_user(env)
        expired_ok = await env.rest.post(
            "/mcp",
            content=body,
            headers={**headers, "Authorization": f"Bearer {token}"},
        )
        assert expired_ok.status_code == 200

        await execute_update(
            env.postgres_url,
            update(ApiToken)
            .where(ApiToken.token_hash == hash_token(token))
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1)),
        )
        expired = await env.rest.post(
            "/mcp",
            content=body,
            headers={**headers, "Authorization": f"Bearer {token}"},
        )
        assert expired.status_code == 401
        assert expired.headers.get("www-authenticate") == "Bearer"
        assert expired.json()["error"] == missing.json()["error"]

        token2, _ = await create_token_user(env)
        await execute_update(
            env.postgres_url,
            update(ApiToken)
            .where(ApiToken.token_hash == hash_token(token2))
            .values(revoked_at=datetime.now(UTC)),
        )
        revoked = await env.rest.post(
            "/mcp",
            content=body,
            headers={**headers, "Authorization": f"Bearer {token2}"},
        )
        assert revoked.status_code == 401
        assert revoked.headers.get("www-authenticate") == "Bearer"
        assert revoked.json()["error"] == missing.json()["error"]


async def test_personal_and_eval_tokens_work_for_rest_and_mcp(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        profile = await env.rest.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        assert profile.status_code == 200
        async with mcp_client(env, token) as client:
            assert len((await client.list_tools()).tools) == 8

        eval_value = await eval_token(env, diet="veg", allergens=["peanut"], budget=600)
        eval_profile = await env.rest.get(
            "/api/profile", headers={"Authorization": f"Bearer {eval_value}"}
        )
        assert eval_profile.status_code == 200
        assert eval_profile.json()["allergens"] == ["peanut"]
        async with mcp_client(env, eval_value) as client:
            assert len((await client.list_tools()).tools) == 8
            cart = await call_ok(client, "view_cart")
            assert cart["items"] == []


async def test_origin_validation_allows_configured_domain_and_absent_origin(
    mcp_factory: Any,
) -> None:
    async with mcp_factory(domain="twiggy.example") as env:
        token, _ = await create_token_user(env)
        body = _jsonrpc_bytes()
        base_headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        allowed = await env.rest.post(
            "/mcp",
            content=body,
            headers={**base_headers, "Origin": "https://twiggy.example"},
        )
        assert allowed.status_code == 200

        absent = await env.rest.post("/mcp", content=body, headers=base_headers)
        assert absent.status_code == 200

        for origin in (
            "https://evil.example",
            "http://twiggy.example.evil.com",
            "http://127.0.0.1:8080",
            "https://twiggy.example.evil.com",
        ):
            rejected = await env.rest.post(
                "/mcp",
                content=body,
                headers={**base_headers, "Origin": origin},
            )
            assert rejected.status_code == 403, origin
            assert rejected.json()["error"]["code"] == "FORBIDDEN"

        async with mcp_client(
            env, token, extra_headers={"Origin": "https://twiggy.example"}
        ) as client:
            assert len((await client.list_tools()).tools) == 8


async def test_origin_validation_in_dev_without_domain_allows_loopback_only(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        allowed = await env.rest.post(
            "/mcp",
            content=_jsonrpc_bytes(),
            headers={**headers, "Origin": "http://127.0.0.1:8080"},
        )
        assert allowed.status_code == 200
        rejected = await env.rest.post(
            "/mcp",
            content=_jsonrpc_bytes(),
            headers={**headers, "Origin": "https://evil.example"},
        )
        assert rejected.status_code == 403


async def test_request_body_limit_below_and_above_64_kb(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        below = await env.rest.post("/mcp", content=_jsonrpc_bytes(65000), headers=headers)
        assert below.status_code != 413
        assert below.status_code == 200

        above = await env.rest.post("/mcp", content=_jsonrpc_bytes(65537), headers=headers)
        assert above.status_code == 413
        assert above.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        async def oversized_stream() -> Any:
            for _ in range(9):
                yield b" " * 8192

        streamed = await env.rest.post(
            "/mcp",
            content=oversized_stream(),
            headers=headers,
        )
        assert streamed.status_code == 413
        assert streamed.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


async def test_rate_limit_per_user_across_sessions_and_reset(mcp_factory: Any) -> None:
    async with mcp_factory(rate_limit_mcp_per_min=2) as env:
        token_a, user_a = await create_token_user(env)
        token_b, _user_b = await create_token_user(env)
        async with mcp_client(env, token_a) as client_a:
            await call_ok(client_a, "view_cart")
            await call_ok(client_a, "view_cart")
            limited = await call_error(client_a, "view_cart")
            assert limited["code"] == "RATE_LIMITED"
            assert limited["retryable"] is True
            assert limited["details"]["retry_after_seconds"] >= 1

        # A second MCP session for the same user cannot bypass the limit.
        async with mcp_client(env, token_a) as client_a2:
            second_session = await call_error(client_a2, "view_cart")
            assert second_session["code"] == "RATE_LIMITED"

        async with mcp_client(env, token_b) as client_b:
            other_user = await call_ok(client_b, "view_cart")
            assert other_user["items"] == []

        rows = await fetch_audit_rows(env.postgres_url, user_a)
        assert any(
            row["tool"] == "view_cart" and row["outcome"] == "blocked:RATE_LIMITED" for row in rows
        )

        # Simulate the end of the 60-second window.
        env.application.state.mcp_rate_limiter.reset(str(user_a))
        async with mcp_client(env, token_a) as client_after:
            after_reset = await call_ok(client_after, "view_cart")
            assert after_reset["items"] == []


async def test_user_isolation_identity_argument_and_session_reuse(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        dish_id = f"{prefix}D1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid),
            make_dish(dish_id, rid, name="Safe Dish", allergens=[], price_inr=150),
        )
        token_a, user_a = await create_token_user(env)
        token_b, _user_b = await create_token_user(env)
        async with mcp_client(env, token_a) as client_a:
            await call_ok(client_a, "add_to_cart", {"dish_id": dish_id, "qty": 1})
            cart_a = await call_ok(client_a, "view_cart")
            assert [item["dish_id"] for item in cart_a["items"]] == [dish_id]

        # Client-supplied identity fields must never override the bearer token.
        async with mcp_client(env, token_b) as client_b:
            try:
                cart_b = await call_ok(client_b, "view_cart", {"user_id": user_a, "userId": user_a})
            except AssertionError:
                error = await call_error(
                    client_b, "view_cart", {"user_id": user_a, "userId": user_a}
                )
                assert error["code"] == "INVALID_INPUT"
            else:
                assert cart_b["items"] == []

        # A stateless request cannot reuse another user's identity with a session id.
        fake_session = uuid.uuid4().hex
        raw = await env.rest.post(
            "/mcp",
            content=_jsonrpc_bytes(),
            headers={
                "Authorization": f"Bearer {token_b}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "Mcp-Session-Id": fake_session,
            },
        )
        assert raw.status_code == 200
        assert "mcp-session-id" not in {k.lower() for k in raw.headers}

        async with mcp_client(
            env, token_b, extra_headers={"Mcp-Session-Id": fake_session}
        ) as client_b2:
            cart_b2 = await call_ok(client_b2, "view_cart")
            assert cart_b2["items"] == []


async def test_tokens_and_secrets_do_not_appear_in_logs(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        stream = io.StringIO()
        configure_logging("INFO", stream=stream)
        async with mcp_client(env, token) as client:
            await call_ok(client, "view_cart")
        await env.rest.post(
            "/mcp",
            content=_jsonrpc_bytes(),
            headers={
                "Authorization": "Bearer super-secret-invalid-token",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        output = stream.getvalue()
        assert token not in output
        assert "super-secret-invalid-token" not in output
