"""Initial MCP smoke test used while wiring the test harness."""

from __future__ import annotations

import pytest

from tests.mcp.support import call_ok, create_token_user, mcp_client

pytestmark = pytest.mark.asyncio


async def test_mcp_client_lists_and_calls_view_cart(mcp_factory: object) -> None:
    factory = mcp_factory
    assert callable(factory)
    async with factory() as env:
        token, _user_id = await create_token_user(env)
        async with mcp_client(env, token) as client:
            tools = await client.list_tools()
            assert len(tools.tools) == 8
            cart = await call_ok(client, "view_cart")
            assert cart["items"] == []
