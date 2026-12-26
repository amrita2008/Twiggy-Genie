"""Rate limits, input caps, ownership isolation and bounded loop tests for the agent."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.agent.support import (
    count_orders,
    fetch_messages,
    llm_text,
    llm_tool,
    preview_via_agent,
    put_in_cart,
    seed_menu,
)

pytestmark = pytest.mark.asyncio


async def test_agent_rate_limit_returns_structured_429(agent_factory: Any) -> None:
    async with agent_factory(rate_limit_chat_per_min=1) as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        env.script(llm_text("First reply."))
        first = await user.send(conversation_id, "Hello")
        assert first.status_code == 200, first.text

        second = await user.send(conversation_id, "Hello again")
        assert second.status_code == 429, second.text
        body = second.json()
        assert body["error"]["code"] == "RATE_LIMITED"
        assert "retry_after_seconds" in body["error"]["details"]
        assert second.headers.get("retry-after")
        assert len(env.llm.requests) == 1


async def test_agent_rejects_oversized_input_before_llm_or_mcp(agent_factory: Any) -> None:
    async with agent_factory(agent_max_input_chars=1000) as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        response = await user.send(conversation_id, "x" * 1001)
        assert response.status_code == 400, response.text
        assert response.json()["error"]["code"] == "INVALID_INPUT"
        assert env.llm.requests == []


async def test_agent_returns_503_when_llm_not_configured(agent_factory: Any) -> None:
    async with agent_factory(configure_llm=False) as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        response = await user.send(conversation_id, "Hello")
        assert response.status_code == 503, response.text
        assert response.json()["error"]["code"] == "LLM_NOT_CONFIGURED"
        streamed = await user.stream(conversation_id, "Hello")
        assert streamed.status_code == 503
        assert streamed.json()["error"]["code"] == "LLM_NOT_CONFIGURED"


async def test_agent_stops_at_max_steps_with_structured_error(agent_factory: Any) -> None:
    async with agent_factory(max_agent_steps=2) as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        env.script(
            llm_tool("view_cart", {}, call_id="max-1"),
            llm_tool("search_restaurants", {"query": "zzz"}, call_id="max-2"),
        )
        response = await user.send(conversation_id, "Loop forever")
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "MAX_AGENT_STEPS"
        assert len(env.llm.requests) == 2
        messages = await fetch_messages(env.postgres_url, conversation_id)
        assert messages[-1].role == "assistant"
        assert messages[-1].content.get("error") == "MAX_AGENT_STEPS"


async def test_agent_rejects_repeated_identical_tool_calls(agent_factory: Any) -> None:
    async with agent_factory() as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        env.script(
            llm_tool("view_cart", {}, call_id="rep-1"),
            llm_tool("view_cart", {}, call_id="rep-2"),
        )
        response = await user.send(conversation_id, "Loop")
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "REPEATED_TOOL_CALL"


async def test_conversation_ownership_isolation(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url)
        owner = await env.new_user()
        await put_in_cart(env, owner, dish_id)
        owner_conv = await owner.create_conversation()
        owner_confirmation, _ = await preview_via_agent(env, owner, owner_conv)

        intruder = await env.new_user()
        intruder_conv = await intruder.create_conversation()

        # Unauthenticated requests are rejected.
        via = httpx.ASGITransport(app=env.application, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=via, base_url="http://testserver") as anon:
            assert (await anon.get("/api/agent/conversations")).status_code == 401
            unauth_message = await anon.post(
                f"/api/agent/conversations/{owner_conv}/messages", json={"message": "hi"}
            )
            assert unauth_message.status_code == 401

        assert (await intruder.history(owner_conv)).status_code == 404
        denied_send = await intruder.send(owner_conv, "hi")
        assert denied_send.status_code == 404
        denied_stream = await intruder.stream(owner_conv, "hi")
        assert denied_stream.status_code == 404
        assert (await owner.history(owner_conv)).status_code == 200

        # The intruder's conversation list contains only their own conversation.
        listing = await intruder.client.get("/api/agent/conversations")
        assert listing.status_code == 200
        assert [c["conversation_id"] for c in listing.json()] == [intruder_conv]

        # The intruder cannot use the owner's confirmation or approval.
        env.script(
            llm_tool(
                "place_order",
                {"confirmation_id": owner_confirmation, "acknowledge_high_value": True},
                call_id="cross-user",
            ),
            llm_text("Not your confirmation."),
        )
        cross = await intruder.send(intruder_conv, "yes place order")
        assert cross.status_code == 200, cross.text
        assert await count_orders(env.postgres_url) == 0
