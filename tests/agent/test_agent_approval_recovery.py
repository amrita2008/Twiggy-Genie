"""Approval recovery endpoint tests through the real agent API and database."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.models import Confirmation
from tests.agent.support import (
    count_orders,
    expire_confirmation,
    llm_text,
    llm_tool,
    preview_via_agent,
    put_in_cart,
    seed_menu,
)

pytestmark = pytest.mark.asyncio


async def _approve_without_tool(env: Any, user: Any, conversation_id: str) -> None:
    env.script(llm_text("Should I place the order?"))
    response = await user.send(conversation_id, "yes")
    assert response.status_code == 200, response.text


async def test_pending_approval_is_restored_from_server_after_reload(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url, price_inr=200, name="Paneer Bowl")
        user = await env.new_user(address="12 MG Road")
        await put_in_cart(env, user, dish_id, qty=2)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)

        # A fresh GET, as after a page reload, reconstructs the approval.
        response = await user.pending_approval(conversation_id)
        assert response.status_code == 200, response.text
        approval = response.json()["approval"]
        assert approval["status"] == "pending"
        assert approval["stage"] == "awaiting_approval"
        assert approval["confirmation_id"] == confirmation_id
        assert approval["restaurant"] == {
            "id": approval["restaurant"]["id"],
            "name": "Safe Kitchen",
        }
        assert approval["items"][0]["name"] == "Paneer Bowl"
        assert approval["items"][0]["qty"] == 2
        assert approval["items"][0]["unit_price_inr"] == 200
        assert approval["items"][0]["line_total_inr"] == 400
        assert approval["total_inr"] == 400
        assert approval["delivery_address"] == "12 MG Road"
        assert approval["eta_min"] > 0
        assert approval["expires_at"]
        assert approval["requires_high_value_ack"] is False
        assert approval["existing_order_id"] is None

        # No internal security metadata or secrets are exposed.
        serialised = str(response.json()).lower()
        for word in ("cart_hash", "token", "secret", "password", "snapshot"):
            assert word not in serialised

        # Recovery never places an order, even when called again.
        second = await user.pending_approval(conversation_id)
        assert second.status_code == 200
        assert await count_orders(env.postgres_url, user.user_id) == 0


async def test_pending_approval_requires_conversation_ownership(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url)
        owner = await env.new_user()
        await put_in_cart(env, owner, dish_id)
        owner_conv = await owner.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, owner, owner_conv)

        attacker = await env.new_user()
        response = await attacker.pending_approval(owner_conv)
        assert response.status_code == 404
        assert "approval" not in response.text

        missing = await attacker.pending_approval(str(uuid.uuid4()))
        assert missing.status_code == 404

        owner_response = await owner.pending_approval(owner_conv)
        assert owner_response.status_code == 200
        assert owner_response.json()["approval"]["confirmation_id"] == confirmation_id


async def test_expired_pending_approval_reports_expired(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url)
        user = await env.new_user()
        await put_in_cart(env, user, dish_id)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)
        await expire_confirmation(env.postgres_url, confirmation_id)

        response = await user.pending_approval(conversation_id)
        assert response.status_code == 200, response.text
        approval = response.json()["approval"]
        assert approval["status"] == "expired"
        assert approval["stage"] is None
        assert approval["confirmation_id"] == confirmation_id
        assert approval["total_inr"] == 200
        assert await count_orders(env.postgres_url, user.user_id) == 0


async def test_changed_cart_marks_recovered_approval_stale(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url, price_inr=200)
        user = await env.new_user()
        await put_in_cart(env, user, dish_id, qty=1)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)

        # An external cart change leaves the approval row but changes the cart hash.
        await put_in_cart(env, user, dish_id, qty=1)
        response = await user.pending_approval(conversation_id)
        assert response.status_code == 200, response.text
        approval = response.json()["approval"]
        assert approval["status"] == "stale"
        assert approval["stage"] is None
        assert approval["confirmation_id"] == confirmation_id
        assert await count_orders(env.postgres_url, user.user_id) == 0


async def test_used_approval_reports_existing_order_without_duplicate(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url, price_inr=200)
        user = await env.new_user()
        await put_in_cart(env, user, dish_id)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)
        await _approve_without_tool(env, user, conversation_id)

        env.script(
            llm_tool("place_order", {"confirmation_id": confirmation_id}, call_id="place-1"),
            llm_text("Order placed."),
        )
        placed = await user.send(conversation_id, "yes, I approve this order.")
        assert placed.status_code == 200, placed.text
        assert await count_orders(env.postgres_url, user.user_id) == 1

        for _ in range(2):
            response = await user.pending_approval(conversation_id)
            assert response.status_code == 200, response.text
            approval = response.json()["approval"]
            assert approval["status"] == "used"
            assert approval["stage"] is None
            assert approval["confirmation_id"] == confirmation_id
            assert approval["existing_order_id"]
        assert await count_orders(env.postgres_url, user.user_id) == 1


async def test_high_value_acknowledgement_is_preserved_after_reload(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url, price_inr=2500)
        user = await env.new_user(budget=5000)
        await put_in_cart(env, user, dish_id)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)

        first = await user.pending_approval(conversation_id)
        approval = first.json()["approval"]
        assert approval["status"] == "pending"
        assert approval["requires_high_value_ack"] is True
        assert approval["total_inr"] == 2500
        assert approval["stage"] == "awaiting_approval"

        await _approve_without_tool(env, user, conversation_id)
        second = await user.pending_approval(conversation_id)
        approval = second.json()["approval"]
        assert approval["status"] == "pending"
        assert approval["stage"] == "awaiting_high_value_ack"
        assert approval["requires_high_value_ack"] is True
        assert approval["confirmation_id"] == confirmation_id
        assert await count_orders(env.postgres_url, user.user_id) == 0


async def test_invalid_confirmation_state_is_reported(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url)
        user = await env.new_user()
        await put_in_cart(env, user, dish_id)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)

        other = await env.new_user()
        engine = create_async_engine(env.postgres_url)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                await session.execute(
                    update(Confirmation)
                    .where(Confirmation.id == uuid.UUID(confirmation_id))
                    .values(user_id=uuid.UUID(other.user_id))
                )
                await session.commit()
        finally:
            await engine.dispose()

        response = await user.pending_approval(conversation_id)
        assert response.status_code == 200, response.text
        approval = response.json()["approval"]
        assert approval["status"] == "invalid"
        assert approval["stage"] is None
        assert approval["confirmation_id"] == confirmation_id
        assert approval["total_inr"] is None
        assert await count_orders(env.postgres_url, user.user_id) == 0


async def test_conversation_without_approval_returns_null(agent_factory: Any) -> None:
    async with agent_factory() as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        response = await user.pending_approval(conversation_id)
        assert response.status_code == 200
        assert response.json() == {"approval": None}
