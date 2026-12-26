"""MCP cart tools."""

from __future__ import annotations

from typing import Annotated, Literal, cast

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.context import McpIdentity
from app.mcp.runtime import McpRuntime
from app.mcp.schemas import CartOutput
from app.services import cart as cart_service


def register_cart_tools(server: MCPServer, runtime: McpRuntime) -> None:
    @server.tool(
        name="add_to_cart",
        title="Add or update a cart item",
        description=(
            "Adds, sets or removes a dish in the authenticated user's cart. Rejects dishes "
            "that violate the user's diet or allergens or belong to a closed restaurant. "
            "Vegan users only accept dishes explicitly verified as vegan compatible. Client "
            "prices are ignored; database prices are used. Cart changes invalidate "
            "outstanding order confirmations. When a server-enforced budget limit applies, "
            "the projected cart total must stay within it."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            open_world_hint=False,
        ),
    )
    async def add_to_cart(
        dish_id: Annotated[
            str,
            Field(
                description="Dish identifier from get_menu or search_restaurants.",
                min_length=1,
                max_length=64,
            ),
        ],
        qty: Annotated[
            int,
            Field(description="Quantity. In add mode 1 to 20; in set mode 0 removes the item."),
        ] = 1,
        mode: Annotated[
            Literal["add", "set"],
            Field(description="add adds to the current quantity; set replaces it."),
        ] = "add",
        replace_cart: Annotated[
            bool,
            Field(description="When true, replace a cart from another restaurant with this dish."),
        ] = False,
    ) -> CartOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> CartOutput:
            payload = await cart_service.add_to_cart(
                session,
                runtime.settings,
                identity.user_id,
                dish_id=dish_id,
                qty=qty,
                mode=mode,
                replace_cart=replace_cart,
            )
            return CartOutput.model_validate(payload)

        result = await runtime.execute(
            "add_to_cart",
            _operation,
            audit_args={
                "dish_id": dish_id,
                "qty": qty,
                "mode": mode,
                "replace_cart": replace_cart,
            },
        )
        return cast(CartOutput, result)

    @server.tool(
        name="view_cart",
        title="View cart",
        description=(
            "Returns the authenticated user's current cart with database prices, budget "
            "comparison, high-value flag and delivery address. Read-only."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            open_world_hint=False,
        ),
    )
    async def view_cart() -> CartOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> CartOutput:
            payload = await cart_service.view_cart(
                session,
                runtime.settings,
                identity.user_id,
            )
            return CartOutput.model_validate(payload)

        result = await runtime.execute("view_cart", _operation, audit_errors=True)
        return cast(CartOutput, result)
