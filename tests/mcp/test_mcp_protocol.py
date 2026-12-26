"""MCP protocol conformance tests over the real Streamable HTTP transport."""

from __future__ import annotations

from typing import Any

import pytest

from tests.mcp.support import call_error, call_ok, create_token_user, mcp_client

pytestmark = pytest.mark.asyncio

EXPECTED_TOOLS = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]

READ_ONLY = {"search_restaurants", "get_menu", "view_cart", "track_order"}
DESTRUCTIVE = {"place_order", "cancel_order"}
EXPECTED_INPUTS: dict[str, set[str]] = {
    "search_restaurants": {
        "query",
        "cuisine",
        "veg_only",
        "max_price_inr",
        "min_rating",
        "max_eta_min",
        "min_spice",
        "max_spice",
        "include_closed",
        "limit",
    },
    "get_menu": {"restaurant_id"},
    "add_to_cart": {"dish_id", "qty", "mode", "replace_cart"},
    "view_cart": set(),
    "preview_order": {"budget_inr"},
    "place_order": {"confirmation_id", "acknowledge_high_value"},
    "track_order": {"order_id"},
    "cancel_order": {"order_id"},
}


def _all_properties(schema: dict[str, Any]) -> list[dict[str, Any]]:
    properties: list[dict[str, Any]] = []
    defs = schema.get("$defs", {})
    for definition in defs.values():
        if isinstance(definition, dict):
            props = definition.get("properties", {})
            if isinstance(props, dict):
                properties.extend(p for p in props.values() if isinstance(p, dict))
    props = schema.get("properties", {})
    if isinstance(props, dict):
        properties.extend(p for p in props.values() if isinstance(p, dict))
    return properties


async def test_initialize_handshake_and_protocol_negotiation(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        async with mcp_client(env, token) as client:
            assert client.protocol_version
            assert client.server_info is not None
            assert client.server_info.name == "twiggy-genie"
            assert client.server_capabilities.tools is not None
            assert client.instructions and "preview_order" in client.instructions


async def test_tools_list_has_exactly_eight_typed_tools_with_annotations(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        async with mcp_client(env, token) as client:
            listing = await client.list_tools()
            names = [tool.name for tool in listing.tools]
            assert names == EXPECTED_TOOLS
            assert len(listing.tools) == 8
            for tool in listing.tools:
                assert tool.description and len(tool.description) > 40
                assert tool.input_schema["type"] == "object"
                assert isinstance(tool.input_schema.get("properties", {}), dict)
                assert tool.output_schema is not None
                assert tool.output_schema["type"] == "object"
                input_names = set(tool.input_schema.get("properties", {}).keys())
                assert input_names == EXPECTED_INPUTS[tool.name]
                assert input_names.isdisjoint(
                    {"user_id", "userId", "token", "password", "authorization", "auth"}
                )
                for prop in _all_properties(tool.input_schema):
                    assert prop.get("description")
                for prop in _all_properties(tool.output_schema):
                    assert prop.get("description")
                annotation = tool.annotations
                assert annotation is not None
                if tool.name in READ_ONLY:
                    assert annotation.read_only_hint is True
                else:
                    assert annotation.read_only_hint is False
                if tool.name in DESTRUCTIVE:
                    assert annotation.destructive_hint is True
                else:
                    assert annotation.destructive_hint is not True


async def test_safety_descriptions_state_actual_guarantees(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        async with mcp_client(env, token) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert "filtered" in (tools["search_restaurants"].description or "").lower()
            assert "allergen" in (tools["search_restaurants"].description or "").lower()
            assert "vegan" in (tools["add_to_cart"].description or "").lower()
            preview_desc = (tools["preview_order"].description or "").lower()
            assert "confirmation_id" in preview_desc
            assert "approval" in preview_desc
            place_desc = (tools["place_order"].description or "").lower()
            assert "explicit user approval" in place_desc
            assert "unchanged cart" in place_desc
            for tool in tools.values():
                desc = (tool.description or "").lower()
                assert "cross-contamination" not in desc
                assert "cross contamination" not in desc


async def test_tools_call_success_and_structured_input_errors(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        async with mcp_client(env, token) as client:
            cart = await call_ok(client, "view_cart", {})
            assert cart["items"] == []

            missing = await call_error(client, "get_menu", {})
            assert missing["code"] == "INVALID_INPUT"
            assert missing["retryable"] is False

            bad_spice = await call_error(client, "search_restaurants", {"min_spice": 9})
            assert bad_spice["code"] == "INVALID_INPUT"

            unknown = await call_error(client, "not_a_tool", {})
            assert unknown["code"] == "INVALID_INPUT"

            bad_uuid = await call_error(client, "place_order", {"confirmation_id": "not-a-uuid"})
            assert bad_uuid["code"] == "INVALID_INPUT"
            assert "not-a-uuid" not in str(bad_uuid)


async def test_stateless_companion_methods_are_handled_by_sdk(mcp_factory: Any) -> None:
    async with mcp_factory() as env:
        token, _ = await create_token_user(env)
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        }
        get_response = await env.rest.get("/mcp", headers=headers)
        assert get_response.status_code == 405
        assert get_response.headers.get("allow") == "POST"

        delete_response = await env.rest.delete("/mcp", headers=headers)
        assert delete_response.status_code == 405
        assert delete_response.headers.get("allow") == "POST"

        no_auth_get = await env.rest.get("/mcp")
        assert no_auth_get.status_code == 401
        assert no_auth_get.headers.get("www-authenticate") == "Bearer"
