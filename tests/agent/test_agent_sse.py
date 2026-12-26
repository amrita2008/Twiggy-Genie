"""Real SSE endpoint tests and duplicate/retry safety for the Genie Agent."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.agent.support import (
    count_orders,
    fetch_approvals,
    fetch_messages,
    llm_text,
    llm_tool,
    parse_sse,
    preview_via_agent,
    put_in_cart,
    seed_menu,
)

pytestmark = pytest.mark.asyncio


async def test_sse_endpoint_streams_required_events(agent_factory: Any) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url, price_inr=200)
        user = await env.new_user()
        await put_in_cart(env, user, dish_id)
        conversation_id = await user.create_conversation()
        env.llm.deltas = [[], ["Please ", "approve this order."]]
        env.script(
            llm_tool("preview_order", {}, call_id="sse-preview"),
            llm_text("Please approve this order."),
        )

        response = await user.stream(conversation_id, "Show me my order summary.")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(response.text)
        names = [e["event"] for e in events]
        assert names[0] == "message_start"
        assert names[-1] == "message_complete"
        assert "tool_call" in names
        assert "tool_result" in names
        assert "approval_required" in names
        assert names.count("assistant_delta") == 2

        # Every event carries event/event_id/data and an SSE id line.
        ids = []
        for event in events:
            assert set(event) >= {"event", "event_id", "data", "_sse_id"}
            assert event["_sse_id"] == event["event_id"]
            ids.append(event["event_id"])
        assert len(set(ids)) == len(ids)
        assert "\nid: " in response.text

        tool_call = next(e for e in events if e["event"] == "tool_call")
        assert tool_call["data"]["tool"] == "preview_order"
        tool_result = next(e for e in events if e["event"] == "tool_result")
        assert tool_result["data"]["ok"] is True
        approval = next(e for e in events if e["event"] == "approval_required")
        assert approval["data"]["confirmation_id"]
        assert approval["data"]["total_inr"] == 200
        deltas = [e["data"]["text"] for e in events if e["event"] == "assistant_delta"]
        assert deltas == ["Please ", "approve this order."]
        complete = events[-1]
        assert complete["data"]["text"] == "Please approve this order."
        assert complete["data"]["conversation_id"] == conversation_id
        assert complete["data"]["requires_approval"] is True


async def test_sse_reconnect_with_same_client_message_id_does_not_double_place(
    agent_factory: Any,
) -> None:
    async with agent_factory() as env:
        _, dish_id = await seed_menu(env.postgres_url, price_inr=200)
        user = await env.new_user()
        await put_in_cart(env, user, dish_id)
        conversation_id = await user.create_conversation()
        confirmation_id, _ = await preview_via_agent(env, user, conversation_id)

        env.script(
            llm_tool("place_order", {"confirmation_id": confirmation_id}, call_id="sse-place"),
            llm_text("Your order is placed."),
        )
        first = await user.stream(conversation_id, "yes", client_message_id="approve-once")
        assert first.status_code == 200, first.text
        first_events = parse_sse(first.text)
        assert first_events[-1]["event"] == "message_complete"
        assert first_events[-1]["data"]["text"] == "Your order is placed."
        assert await count_orders(env.postgres_url, user.user_id) == 1
        requests_after_first = len(env.llm.requests)

        # Client reconnects and resends the same message id: replay stored reply only.
        second = await user.stream(conversation_id, "yes", client_message_id="approve-once")
        assert second.status_code == 200
        second_events = parse_sse(second.text)
        assert [e["event"] for e in second_events] == [
            "message_start",
            "assistant_delta",
            "message_complete",
        ]
        assert second_events[-1]["data"]["duplicate"] is True
        assert second_events[-1]["data"]["text"] == "Your order is placed."
        assert await count_orders(env.postgres_url, user.user_id) == 1
        assert len(env.llm.requests) == requests_after_first
        approvals = await fetch_approvals(env.postgres_url, confirmation_id=confirmation_id)
        assert approvals[0].consumed_at is not None


async def test_concurrent_duplicate_messages_are_serialised_and_replied_once(
    agent_factory: Any,
) -> None:
    async with agent_factory() as env:
        user = await env.new_user()
        conversation_id = await user.create_conversation()
        env.script(llm_text("Only one reply."))

        first, second = await asyncio.gather(
            user.send(conversation_id, "Hello", client_message_id="same-id"),
            user.send(conversation_id, "Hello", client_message_id="same-id"),
        )
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert first.json()["message"] == "Only one reply."
        assert second.json()["message"] == "Only one reply."
        assert len(env.llm.requests) == 1
        messages = await fetch_messages(env.postgres_url, conversation_id)
        assert [m.role for m in messages] == ["user", "assistant"]
        assert messages[0].content.get("client_message_id") == "same-id"
        assert messages[1].content.get("in_reply_to") == "same-id"
