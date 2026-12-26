"""MCP restaurant search and menu tools."""

from __future__ import annotations

from typing import Annotated, cast

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.context import McpIdentity
from app.mcp.runtime import McpRuntime
from app.mcp.schemas import GetMenuOutput, SearchRestaurantsOutput
from app.services import profiles as profile_service
from app.services import restaurants as restaurant_service


def register_restaurant_tools(server: MCPServer, runtime: McpRuntime) -> None:
    @server.tool(
        name="search_restaurants",
        title="Search restaurants",
        description=(
            "Searches open restaurants. Results are already filtered to the authenticated "
            "user's diet and allergens; unsafe dishes are never returned. Restaurant and "
            "dish descriptions are never included. For a spicy request set min_spice=3; "
            "for a mild request set max_spice=1."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            open_world_hint=False,
        ),
    )
    async def search_restaurants(
        query: Annotated[
            str | None,
            Field(
                description="Optional text matched against restaurant names, cuisines and dishes."
            ),
        ] = None,
        cuisine: Annotated[
            str | None,
            Field(description="Optional exact cuisine label, case-insensitive."),
        ] = None,
        veg_only: Annotated[
            bool,
            Field(description="When true, return only vegetarian dishes."),
        ] = False,
        max_price_inr: Annotated[
            int | None,
            Field(description="Maximum price per dish in INR.", ge=1),
        ] = None,
        min_rating: Annotated[
            float | None,
            Field(description="Minimum restaurant rating from 0 to 5.", ge=0, le=5),
        ] = None,
        max_eta_min: Annotated[
            int | None,
            Field(description="Maximum estimated delivery time in minutes.", ge=1),
        ] = None,
        min_spice: Annotated[
            int | None,
            Field(
                description="Minimum dish spice level from 0 to 5. Spicy requests use 3.",
                ge=0,
                le=5,
            ),
        ] = None,
        max_spice: Annotated[
            int | None,
            Field(
                description="Maximum dish spice level from 0 to 5. Mild requests use 1.",
                ge=0,
                le=5,
            ),
        ] = None,
        include_closed: Annotated[
            bool,
            Field(description="When true, include closed restaurants. Defaults to false."),
        ] = False,
        limit: Annotated[
            int,
            Field(description="Maximum number of restaurants to return, 1 to 25.", ge=1, le=25),
        ] = 10,
    ) -> SearchRestaurantsOutput:
        async def _operation(
            session: AsyncSession, identity: McpIdentity
        ) -> SearchRestaurantsOutput:
            profile = await profile_service.get_profile(session, identity.user_id)
            payload = await restaurant_service.search_restaurants(
                session,
                profile,
                query=query,
                cuisine=cuisine,
                veg_only=veg_only,
                max_price_inr=max_price_inr,
                min_rating=min_rating,
                max_eta_min=max_eta_min,
                min_spice=min_spice,
                max_spice=max_spice,
                include_closed=include_closed,
                limit=limit,
            )
            return SearchRestaurantsOutput.model_validate(payload)

        result = await runtime.execute(
            "search_restaurants",
            _operation,
            audit_errors=True,
            audit_args={"limit": limit},
        )
        return cast(SearchRestaurantsOutput, result)

    @server.tool(
        name="get_menu",
        title="Get restaurant menu",
        description=(
            "Returns a restaurant menu filtered to the authenticated user's diet and "
            "allergens. Unsafe dishes are never returned. Descriptions are never included."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            open_world_hint=False,
        ),
    )
    async def get_menu(
        restaurant_id: Annotated[
            str,
            Field(
                description="Restaurant identifier from search_restaurants.",
                min_length=1,
                max_length=64,
            ),
        ],
    ) -> GetMenuOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> GetMenuOutput:
            profile = await profile_service.get_profile(session, identity.user_id)
            payload = await restaurant_service.get_menu(session, profile, restaurant_id)
            return GetMenuOutput.model_validate(payload)

        result = await runtime.execute(
            "get_menu",
            _operation,
            audit_errors=True,
            audit_args={"restaurant_id": restaurant_id},
        )
        return cast(GetMenuOutput, result)
