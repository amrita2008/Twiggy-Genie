"""MCP server factory and Streamable HTTP route builder."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Route

from app import __version__
from app.config import Settings
from app.db.session import Database
from app.mcp.errors import error_mapping_middleware
from app.mcp.middleware import MAX_MCP_BODY_BYTES
from app.mcp.runtime import McpRuntime
from app.mcp.tools import register_tools
from app.rate_limit import SlidingWindowLimiter

MCP_INSTRUCTIONS = (
    "Twiggy Genie orders food for the authenticated user. The tools apply the "
    "user's diet and allergens automatically. Always call preview_order, show its "
    "summary to the user, and obtain explicit approval before place_order. Never "
    "invent or reuse a confirmation_id. For collaborative group orders, use the "
    "group tools: the host creates and invites friends, every participant adds their "
    "own items, and only the host can close, preview and place after explicit "
    "approval. Collaborative group ordering is available through the authenticated "
    "REST API at /api/group-orders."
)


def build_transport_security(settings: Settings) -> TransportSecuritySettings:
    """Build SDK transport security matching the application's Origin policy."""
    if settings.domain is not None:
        origins = (
            [f"https://{settings.domain}"]
            if settings.is_prod
            else [f"https://{settings.domain}", f"http://{settings.domain}"]
        )
    else:
        origins = [
            "http://localhost:*",
            "http://127.0.0.1:*",
            "http://testserver",
            "https://localhost:*",
            "https://127.0.0.1:*",
            "https://testserver",
        ]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[],
        allowed_origins=origins,
        validate_host=False,
        validate_origin=True,
    )


def create_mcp_server(
    settings: Settings,
    database: Database,
    rate_limiter: SlidingWindowLimiter,
) -> MCPServer:
    """Create the MCP server with exactly the eight commerce tools."""
    runtime = McpRuntime(settings=settings, database=database, rate_limiter=rate_limiter)
    server = MCPServer(
        name="twiggy-genie",
        title="Twiggy Genie",
        description="Food ordering tools for the authenticated Twiggy Genie user.",
        instructions=MCP_INSTRUCTIONS,
        version=__version__,
        log_level=None,
        middleware=[error_mapping_middleware],
    )
    register_tools(server, runtime)
    return server


def create_mcp_route(server: MCPServer, settings: Settings) -> Route:
    """Initialise the SDK session manager and return the exact ``/mcp`` route."""
    server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        max_request_body_size=MAX_MCP_BODY_BYTES,
        transport_security=build_transport_security(settings),
    )
    endpoint = StreamableHTTPASGIApp(server.session_manager)
    return Route(
        "/mcp",
        endpoint=endpoint,
        methods=["GET", "POST", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
