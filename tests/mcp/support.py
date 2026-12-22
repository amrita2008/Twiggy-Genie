"""Helpers for MCP integration tests over the real Streamable HTTP transport."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
import httpx2
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.models import AuditLog, Order, OrderEvent, OrderItem, User


@dataclass(slots=True)
class McpEnv:
    application: FastAPI
    rest: httpx.AsyncClient
    postgres_url: str


class McpHttpTransport:
    """MCP client transport backed by the FastAPI app through httpx2 ASGI."""

    def __init__(
        self,
        application: FastAPI,
        token: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self._application = application
        self._token = token
        self._extra_headers = extra_headers or {}
        self._http: httpx2.AsyncClient | None = None
        self._streams: Any = None

    async def __aenter__(self) -> Any:
        headers = {"Authorization": f"Bearer {self._token}", **self._extra_headers}
        self._http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self._application),
            base_url="http://testserver",
            headers=headers,
        )
        await self._http.__aenter__()
        self._streams = streamable_http_client("http://testserver/mcp", http_client=self._http)
        streams: Any = await self._streams.__aenter__()
        return streams

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: Any,
    ) -> None:
        try:
            if self._streams is not None:
                await self._streams.__aexit__(exc_type, exc, tb)
        finally:
            if self._http is not None:
                await self._http.__aexit__(exc_type, exc, tb)


@asynccontextmanager
async def mcp_client(
    env: McpEnv,
    token: str,
    *,
    mode: str = "legacy",
    extra_headers: dict[str, str] | None = None,
) -> AsyncIterator[Client]:
    transport = McpHttpTransport(env.application, token, extra_headers=extra_headers)
    async with Client(server=transport, mode=mode) as client:
        yield client


async def create_token_user(
    env: McpEnv,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
    lat: float = 12.96801,
    lng: float = 77.5871,
    address: str = "12 MG Road",
) -> tuple[str, str]:
    """Sign up a user over REST and issue a personal MCP bearer token."""
    response = await env.rest.post(
        "/api/auth/signup",
        json={
            "email": f"p2-{uuid.uuid4().hex}@example.com",
            "password": "long-enough-password",
            "profile": {
                "address": address,
                "city": city,
                "lat": lat,
                "lng": lng,
                "diet": diet,
                "allergens": allergens or [],
                "default_budget_inr": budget,
            },
        },
    )
    assert response.status_code == 201, response.text
    user_id = str(response.json()["user_id"])
    token_response = await env.rest.post("/api/tokens/mcp")
    assert token_response.status_code == 200, token_response.text
    token = str(token_response.json()["token"])
    return token, user_id


async def eval_token(
    env: McpEnv,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
) -> str:
    response = await env.rest.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def structured(result: CallToolResult) -> dict[str, Any]:
    assert result.structured_content is not None, result
    assert isinstance(result.structured_content, dict)
    return result.structured_content


async def call_ok(
    client: Client, name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    result = await client.call_tool(name, arguments or {})
    assert isinstance(result, CallToolResult), result
    assert result.is_error is False, result
    return structured(result)


async def call_error(
    client: Client, name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    result = await client.call_tool(name, arguments or {})
    assert isinstance(result, CallToolResult), result
    assert result.is_error is True, result
    payload = structured(result)
    assert set(payload) == {"code", "message", "details", "retryable"}
    assert isinstance(payload["message"], str) and payload["message"]
    assert isinstance(payload["details"], dict)
    assert isinstance(payload["retryable"], bool)
    return payload


async def cleanup_eval_users(postgres_url: str) -> None:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            eval_users = select(User.id).where(User.email.like("eval-%@eval.invalid"))
            eval_orders = select(Order.id).where(Order.user_id.in_(eval_users))
            await session.execute(delete(OrderItem).where(OrderItem.order_id.in_(eval_orders)))
            await session.execute(delete(OrderEvent).where(OrderEvent.order_id.in_(eval_orders)))
            await session.execute(delete(Order).where(Order.user_id.in_(eval_users)))
            await session.execute(delete(AuditLog).where(AuditLog.user_id.in_(eval_users)))
            ids = (await session.scalars(eval_users)).all()
            if ids:
                await session.execute(delete(User).where(User.id.in_(ids)))
                await session.commit()
    finally:
        await engine.dispose()
