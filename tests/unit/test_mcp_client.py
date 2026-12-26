"""Unit tests for the authenticated in-process MCP client timeout handling."""

from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI

from app.agent.mcp_client import McpClientError, McpToolClient

pytestmark = pytest.mark.asyncio


async def test_mcp_tool_client_timeout_returns_structured_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = McpToolClient(FastAPI(), timeout_seconds=0.05)

    async def slow_call(
        token: str, tool_name: str, arguments: dict[str, object]
    ) -> dict[str, object]:
        await asyncio.sleep(1.0)
        return {}

    monkeypatch.setattr(client, "_call_once", slow_call)
    with pytest.raises(McpClientError) as exc_info:
        await client.call_tool("token-not-real", "view_cart", {})
    assert exc_info.value.code == "MCP_TIMEOUT"
    assert exc_info.value.retryable is True


async def test_mcp_tool_client_rejects_unknown_tool_without_call() -> None:
    client = McpToolClient(FastAPI(), timeout_seconds=1.0)
    with pytest.raises(McpClientError) as exc_info:
        await client.call_tool("token-not-real", "not_a_tool", {})
    assert exc_info.value.code == "UNKNOWN_TOOL"
