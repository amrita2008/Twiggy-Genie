"""Genie group-order actions routed through the real REST endpoints."""

from __future__ import annotations

from typing import Any

import pytest

from tests.agent.support import llm_text, llm_tool, seed_menu

pytestmark = pytest.mark.asyncio


def _last_tool_result(env: Any) -> dict[str, Any]:
    request = env.llm.requests[-1]
    tool_messages = [message for message in request.messages if message.role == "tool"]
    assert tool_messages
    result = tool_messages[-1].tool_result
    assert isinstance(result, dict)
    return result


async def test_genie_group_create_and_join_use_real_rest_endpoints(
    agent_factory: Any,
) -> None:
    async with agent_factory() as env:
        restaurant_id, _dish_id = await seed_menu(env.postgres_url, name="Group Bowl")
        host = await env.new_user()
        guest = await env.new_user()

        host_conversation = await host.create_conversation()
        env.script(
            llm_tool(
                "create_group_order",
                {"restaurant_id": restaurant_id, "city": "Bengaluru"},
                call_id="group-create",
            ),
            llm_text("Created the group order."),
        )
        created_response = await host.send(host_conversation, "Create a group order")
        assert created_response.status_code == 200, created_response.text
        created = _last_tool_result(env)
        group_id = created["group_order_id"]
        token = created["token"]
        assert token
        assert created["invite_url"].endswith(f"/group-order/join/{token}")
        assert created["restaurant"]["id"] == restaurant_id

        guest_conversation = await guest.create_conversation()
        env.script(
            llm_tool("join_group_order", {"invite_token": token}, call_id="group-join"),
            llm_text("Joined the group order."),
        )
        joined_response = await guest.send(
            guest_conversation, "Join the group order with my invite link"
        )
        assert joined_response.status_code == 200, joined_response.text
        joined = _last_tool_result(env)
        assert joined["group_order_id"] == group_id
        assert joined["joined"] is True
