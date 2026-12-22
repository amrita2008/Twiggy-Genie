"""MCP order preview, placement, tracking and cancellation tools."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.context import McpIdentity
from app.mcp.runtime import McpRuntime
from app.mcp.schemas import (
    CancelOrderOutput,
    OrderSummary,
    PlaceOrderOutput,
    PreviewOrderOutput,
    TrackOrderOutput,
)
from app.services import orders as order_service


def register_order_tools(server: MCPServer, runtime: McpRuntime) -> None:
    @server.tool(
        name="preview_order",
        title="Preview order",
        description=(
            "Required before ordering. Validates the current cart and returns an expiring "
            "confirmation_id with the exact summary. Show the summary to the user and "
            "obtain explicit user approval before calling place_order. If "
            "requires_high_value_ack is true, ask a separate approval question and mention "
            "the total."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            open_world_hint=False,
        ),
    )
    async def preview_order(
        budget_inr: Annotated[
            int | None,
            Field(
                description="Optional budget override in INR for the over-budget comparison.",
                ge=1,
                le=100000,
            ),
        ] = None,
    ) -> PreviewOrderOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> PreviewOrderOutput:
            payload = await order_service.preview_order(
                session,
                runtime.settings,
                identity.user_id,
                budget_inr=budget_inr,
            )
            return PreviewOrderOutput.model_validate(payload)

        result = await runtime.execute(
            "preview_order",
            _operation,
            audit_args={"budget_inr": budget_inr},
        )
        return cast(PreviewOrderOutput, result)

    @server.tool(
        name="place_order",
        title="Place order",
        description=(
            "Places an order only with a valid, unexpired confirmation_id for the unchanged "
            "cart. Never call without explicit user approval. Requires a fresh preview_order "
            "confirmation for the exact cart and, for high-value orders, "
            "acknowledge_high_value=true after a separate approval question."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            open_world_hint=False,
        ),
    )
    async def place_order(
        confirmation_id: Annotated[
            uuid.UUID,
            Field(
                description="Single-use confirmation id for the unchanged cart from preview_order."
            ),
        ],
        acknowledge_high_value: Annotated[
            bool,
            Field(
                description="Set true only after the user explicitly approves a high-value total."
            ),
        ] = False,
    ) -> PlaceOrderOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> PlaceOrderOutput:
            payload = await order_service.place_order(
                session,
                runtime.settings,
                identity.user_id,
                confirmation_id,
                acknowledge_high_value=acknowledge_high_value,
            )
            return PlaceOrderOutput(order=OrderSummary.model_validate(payload))

        result = await runtime.execute(
            "place_order",
            _operation,
            audit_args={
                "confirmation_id": str(confirmation_id),
                "acknowledge_high_value": acknowledge_high_value,
            },
        )
        return cast(PlaceOrderOutput, result)

    @server.tool(
        name="track_order",
        title="Track order",
        description=(
            "Returns the current simulated status, remaining ETA and status history for one "
            "order owned by the authenticated user. Read-only."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            open_world_hint=False,
        ),
    )
    async def track_order(
        order_id: Annotated[
            uuid.UUID,
            Field(description="Order id returned by place_order."),
        ],
    ) -> TrackOrderOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> TrackOrderOutput:
            payload = await order_service.track_order(
                session, runtime.settings, identity.user_id, order_id
            )
            return TrackOrderOutput.model_validate(payload)

        result = await runtime.execute(
            "track_order",
            _operation,
            audit_args={"order_id": str(order_id)},
        )
        return cast(TrackOrderOutput, result)

    @server.tool(
        name="cancel_order",
        title="Cancel order",
        description=(
            "Cancels an order owned by the authenticated user only before OUT_FOR_DELIVERY. "
            "Destructive: it changes the order status to CANCELLED. Later statuses return "
            "ORDER_NOT_CANCELLABLE."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            open_world_hint=False,
        ),
    )
    async def cancel_order(
        order_id: Annotated[
            uuid.UUID,
            Field(description="Order id returned by place_order."),
        ],
    ) -> CancelOrderOutput:
        async def _operation(session: AsyncSession, identity: McpIdentity) -> CancelOrderOutput:
            payload = await order_service.cancel_order(
                session, runtime.settings, identity.user_id, order_id
            )
            return CancelOrderOutput(order=OrderSummary.model_validate(payload))

        result = await runtime.execute(
            "cancel_order",
            _operation,
            audit_args={"order_id": str(order_id)},
        )
        return cast(CancelOrderOutput, result)
