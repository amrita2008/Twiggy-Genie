"""Registration of the eight public MCP tools."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from app.mcp.runtime import McpRuntime
from app.mcp.tools.cart import register_cart_tools
from app.mcp.tools.orders import register_order_tools
from app.mcp.tools.restaurants import register_restaurant_tools


def register_tools(server: MCPServer, runtime: McpRuntime) -> None:
    """Register exactly the eight Phase 3 tools on the MCP server."""
    register_restaurant_tools(server, runtime)
    register_cart_tools(server, runtime)
    register_order_tools(server, runtime)
