"""MCP concurrency test: parallel placements with one confirmation."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from mcp.types import CallToolResult
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.models import Order
from tests.integration.commerce_support import (
    insert_rows,
    make_dish,
    make_restaurant,
    unique_prefix,
)
from tests.mcp.support import (
    call_ok,
    create_token_user,
    mcp_client,
    structured,
)

pytestmark = pytest.mark.asyncio


async def test_parallel_place_order_via_mcp_creates_one_order(mcp_factory: Any) -> None:
    async with mcp_factory(sim_speed=1) as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        dish_id = f"{prefix}D1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid),
            make_dish(dish_id, rid, name="Race Dish", allergens=[], price_inr=200),
        )
        token, user_id = await create_token_user(env)
        async with mcp_client(env, token) as client:
            await call_ok(client, "add_to_cart", {"dish_id": dish_id})
            preview = await call_ok(client, "preview_order")
            confirmation_id = preview["confirmation_id"]

        async with (
            mcp_client(env, token) as client_one,
            mcp_client(env, token) as client_two,
        ):
            results = await asyncio.gather(
                client_one.call_tool("place_order", {"confirmation_id": confirmation_id}),
                client_two.call_tool("place_order", {"confirmation_id": confirmation_id}),
            )

        assert all(isinstance(result, CallToolResult) for result in results)
        successes = [r for r in results if isinstance(r, CallToolResult) and not r.is_error]
        failures = [r for r in results if isinstance(r, CallToolResult) and r.is_error]
        assert len(successes) == 1
        assert len(failures) == 1
        failure_payload = structured(failures[0])
        assert failure_payload["code"] == "CONFIRMATION_USED"

        engine = create_async_engine(env.postgres_url)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                count = await session.scalar(
                    select(func.count())
                    .select_from(Order)
                    .where(Order.confirmation_id == uuid.UUID(confirmation_id))
                )
                assert count == 1
                user_orders = await session.scalar(
                    select(func.count())
                    .select_from(Order)
                    .where(Order.user_id == uuid.UUID(user_id))
                )
                assert user_orders == 1
        finally:
            await engine.dispose()
