"""Helpers for Genie Agent integration tests.

These tests drive the real FastAPI agent endpoints, the real
``User message -> FakeLLMProvider -> Tool Gate -> MCP (/mcp) -> tool result ->
LLM -> final response`` path and a real PostgreSQL database.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.agent.mcp_client import McpToolClient
from app.db.models import AgentApproval, ChatMessage, Confirmation, Order
from app.domain.enums import DishKind
from app.llm.fake import FakeLLMProvider
from app.llm.interface import LLMResponse
from tests.integration.commerce_support import (
    make_dish,
    make_restaurant,
    unique_prefix,
)

DEFAULT_EMAIL_PREFIX = "p2-agent"
TEST_CLIENT_TIMEOUT = 30.0


@dataclass
class AgentEnv:
    application: FastAPI
    rest: httpx.AsyncClient
    postgres_url: str
    llm: FakeLLMProvider
    clients: list[httpx.AsyncClient] = field(default_factory=list)

    async def new_user(
        self,
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int = 500,
        lat: float = 12.96801,
        lng: float = 77.5871,
        address: str = "12 MG Road",
    ) -> AgentUser:
        transport = httpx.ASGITransport(app=self.application, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver", timeout=TEST_CLIENT_TIMEOUT
        ) as temp:
            response = await temp.post(
                "/api/auth/signup",
                json={
                    "email": f"{DEFAULT_EMAIL_PREFIX}-{uuid.uuid4().hex}@example.com",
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
            token_response = await temp.post("/api/tokens/mcp")
            assert token_response.status_code == 200, token_response.text
            token = str(token_response.json()["token"])
        client = httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {token}"},
            timeout=TEST_CLIENT_TIMEOUT,
        )
        self.clients.append(client)
        return AgentUser(client=client, user_id=user_id, token=token, env=self)

    async def close_clients(self) -> None:
        for client in self.clients:
            await client.aclose()
        self.clients.clear()

    def script(self, *responses: LLMResponse) -> None:
        self.llm.responses.extend(responses)


@dataclass
class AgentUser:
    client: httpx.AsyncClient
    user_id: str
    token: str
    env: AgentEnv

    async def create_conversation(self) -> str:
        response = await self.client.post("/api/agent/conversations")
        assert response.status_code == 200, response.text
        return str(response.json()["conversation_id"])

    async def send(
        self,
        conversation_id: str,
        message: str,
        *,
        client_message_id: str | None = None,
    ) -> httpx.Response:
        payload: dict[str, Any] = {"message": message}
        if client_message_id is not None:
            payload["client_message_id"] = client_message_id
        return await self.client.post(
            f"/api/agent/conversations/{conversation_id}/messages",
            json=payload,
        )

    async def stream(
        self,
        conversation_id: str,
        message: str,
        *,
        client_message_id: str | None = None,
    ) -> httpx.Response:
        payload: dict[str, Any] = {"message": message}
        if client_message_id is not None:
            payload["client_message_id"] = client_message_id
        return await self.client.post(
            f"/api/agent/conversations/{conversation_id}/stream",
            json=payload,
        )

    async def history(self, conversation_id: str) -> httpx.Response:
        return await self.client.get(f"/api/agent/conversations/{conversation_id}/history")

    async def pending_approval(self, conversation_id: str) -> httpx.Response:
        return await self.client.get(
            f"/api/agent/conversations/{conversation_id}/pending-approval"
        )


async def seed_menu(
    postgres_url: str,
    *,
    price_inr: int = 200,
    name: str = "Paneer Bowl",
    kind: DishKind = DishKind.veg,
    allergens: list[str] | None = None,
    restaurant_name: str = "Safe Kitchen",
    city: str = "Bengaluru",
    description_clean: str | None = "Fresh food.",
) -> tuple[str, str]:
    """Insert one open restaurant and one dish; return ``(restaurant_id, dish_id)``."""
    prefix = unique_prefix()
    restaurant_id = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    restaurant = make_restaurant(
        restaurant_id,
        name=restaurant_name,
        city=city,
        rating=Decimal("4.6"),
        description_clean=description_clean,
    )
    dish = make_dish(
        dish_id,
        restaurant_id,
        name=name,
        kind=kind,
        jain_friendly=True,
        vegan_compatible=True,
        allergens=allergens if allergens is not None else [],
        spice_level=2,
        price_inr=price_inr,
        prep_time_min=10,
    )
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            session.add(restaurant)
            await session.flush()
            session.add(dish)
            await session.commit()
    finally:
        await engine.dispose()
    return restaurant_id, dish_id


async def mcp_call(
    env: AgentEnv,
    token: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call one MCP tool through the real /mcp endpoint with the user's token."""
    client = McpToolClient(env.application, timeout_seconds=20.0)
    return await client.call_tool(token, tool_name, arguments or {})


async def put_in_cart(env: AgentEnv, user: AgentUser, dish_id: str, qty: int = 1) -> dict[str, Any]:
    return await mcp_call(
        env,
        user.token,
        "add_to_cart",
        {"dish_id": dish_id, "qty": qty, "mode": "add"},
    )


async def preview_via_agent(
    env: AgentEnv,
    user: AgentUser,
    conversation_id: str,
    *,
    message: str = "Show me my order summary.",
) -> tuple[str, dict[str, Any]]:
    """Run one agent turn that previews the cart. Return ``(confirmation_id, response_body)``."""
    env.script(
        llm_tool("preview_order", {}, call_id="preview-1"),
        llm_text("Please review and approve this order."),
    )
    response = await user.send(conversation_id, message)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["requires_approval"] is True, body
    confirmation_id = str(body["confirmation_id"])
    assert confirmation_id and confirmation_id != "None"
    return confirmation_id, body


def llm_text(text: str) -> LLMResponse:
    return LLMResponse(text=text, finish_reason="stop")


def llm_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    call_id: str = "call-1",
    text: str = "",
) -> LLMResponse:
    from app.llm.interface import LLMToolCall

    return LLMResponse(
        text=text,
        tool_calls=[LLMToolCall(name=name, arguments=arguments, id=call_id)],
        finish_reason="tool_calls",
    )


async def fetch_approvals(
    postgres_url: str,
    *,
    confirmation_id: str | None = None,
    session_id: str | None = None,
) -> list[AgentApproval]:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            statement = select(AgentApproval)
            if confirmation_id is not None:
                statement = statement.where(
                    AgentApproval.confirmation_id == uuid.UUID(str(confirmation_id))
                )
            if session_id is not None:
                statement = statement.where(AgentApproval.session_id == uuid.UUID(session_id))
            rows = list((await session.scalars(statement.order_by(AgentApproval.created_at))).all())
            for row in rows:
                session.expunge(row)
            return rows
    finally:
        await engine.dispose()


async def count_orders(postgres_url: str, user_id: str | None = None) -> int:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            statement = select(func.count()).select_from(Order)
            if user_id is not None:
                statement = statement.where(Order.user_id == uuid.UUID(user_id))
            return int((await session.scalar(statement)) or 0)
    finally:
        await engine.dispose()


async def fetch_order(postgres_url: str, order_id: str) -> Order | None:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            order = await session.scalar(select(Order).where(Order.id == uuid.UUID(order_id)))
            if order is not None:
                session.expunge(order)
            return order
    finally:
        await engine.dispose()


async def fetch_order_ids(postgres_url: str, user_id: str) -> list[str]:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            rows = (
                await session.scalars(
                    select(Order.id)
                    .where(Order.user_id == uuid.UUID(user_id))
                    .order_by(Order.placed_at)
                )
            ).all()
            return [str(item) for item in rows]
    finally:
        await engine.dispose()


async def expire_confirmation(postgres_url: str, confirmation_id: str) -> None:
    """Expire both the MCP confirmation and the durable agent approval."""
    expired_at = datetime(2000, 1, 1, tzinfo=UTC)
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(
                update(Confirmation)
                .where(Confirmation.id == uuid.UUID(confirmation_id))
                .values(expires_at=expired_at)
            )
            await session.execute(
                update(AgentApproval)
                .where(AgentApproval.confirmation_id == uuid.UUID(confirmation_id))
                .values(expires_at=expired_at)
            )
            await session.commit()
    finally:
        await engine.dispose()


async def fetch_messages(postgres_url: str, conversation_id: str) -> list[ChatMessage]:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            rows = list(
                (
                    await session.scalars(
                        select(ChatMessage)
                        .where(ChatMessage.session_id == uuid.UUID(conversation_id))
                        .order_by(ChatMessage.id)
                    )
                ).all()
            )
            for row in rows:
                session.expunge(row)
            return rows
    finally:
        await engine.dispose()


def parse_sse(raw: str) -> list[dict[str, Any]]:
    """Parse SSE output into event dicts, preserving the ``id:`` line."""
    events: list[dict[str, Any]] = []
    current_id: str | None = None
    for line in raw.splitlines():
        if line.startswith("id: "):
            current_id = line[4:].strip()
        elif line.startswith("data: "):
            payload = json.loads(line[6:])
            assert isinstance(payload, dict)
            payload["_sse_id"] = current_id
            events.append(payload)
    return events
