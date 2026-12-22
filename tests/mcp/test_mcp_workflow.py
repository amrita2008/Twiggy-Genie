"""End-to-end MCP ordering workflow and confirmation safety tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import update

from app.db.models import Order
from tests.integration.commerce_support import (
    execute_update,
    fetch_audit_rows,
    insert_rows,
    make_dish,
    make_restaurant,
    set_confirmation_expired,
    unique_prefix,
)
from tests.mcp.support import (
    call_error,
    call_ok,
    create_token_user,
    eval_token,
    mcp_client,
)

pytestmark = pytest.mark.asyncio


def _expected_tool_names() -> set[str]:
    return {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }


async def test_full_eval_token_workflow_via_mcp(mcp_factory: Any) -> None:
    async with mcp_factory(sim_speed=1) as env:
        prefix = unique_prefix()
        city = f"EvalCity {prefix}"
        rid = f"{prefix}R1"
        dish_id = f"{prefix}D1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid, name="Eval Kitchen", city=city, rating=Decimal("4.7")),
            make_dish(
                dish_id,
                rid,
                name="Eval Thali",
                allergens=[],
                price_inr=250,
                prep_time_min=10,
            ),
        )
        token = await eval_token(env, diet="veg", allergens=["peanut"], city=city, budget=500)

        async with mcp_client(env, token) as client:
            listing = await client.list_tools()
            assert {tool.name for tool in listing.tools} == _expected_tool_names()
            assert not {tool.name for tool in listing.tools} - _expected_tool_names()
            assert len(listing.tools) == 8

            search = await call_ok(client, "search_restaurants", {"query": "Eval"})
            result = next(r for r in search["results"] if r["restaurant_id"] == rid)
            assert search["applied_profile"] == {"diet": "veg", "allergens": ["peanut"]}
            assert [d["dish_id"] for d in result["matching_dishes"]] == [dish_id]

            menu = await call_ok(client, "get_menu", {"restaurant_id": rid})
            assert [d["dish_id"] for d in menu["dishes"]] == [dish_id]
            assert menu["dishes"][0]["safe_for_you"] is True

            cart = await call_ok(client, "add_to_cart", {"dish_id": dish_id, "qty": 1})
            assert cart["subtotal_inr"] == 250
            assert [item["dish_id"] for item in cart["items"]] == [dish_id]

            viewed = await call_ok(client, "view_cart")
            assert viewed["subtotal_inr"] == 250
            assert viewed["restaurant"]["id"] == rid

            preview = await call_ok(client, "preview_order", {"budget_inr": 400})
            confirmation_id = preview["confirmation_id"]
            assert uuid.UUID(confirmation_id)
            assert preview["total_inr"] == 250
            assert preview["eta_min"] == 13
            assert preview["over_budget"] is False
            assert preview["requires_high_value_ack"] is False
            assert preview["delivery_address"] == city
            assert "Eval Thali" in preview["summary"]
            assert "place_order" in preview["instructions_for_assistant"]
            assert "approval" in preview["instructions_for_assistant"].lower()

            placed = await call_ok(client, "place_order", {"confirmation_id": confirmation_id})
            order = placed["order"]
            order_id = order["id"]
            assert order["status"] == "PLACED"
            assert order["total_inr"] == 250
            assert order["restaurant_name"] == "Eval Kitchen"
            assert order["items"][0]["dish_id"] == dish_id

            tracked = await call_ok(client, "track_order", {"order_id": order_id})
            assert tracked["status"] == "PLACED"
            assert tracked["restaurant_name"] == "Eval Kitchen"
            assert tracked["history"][0]["status"] == "PLACED"
            assert tracked["eta_minutes_remaining"] >= 0

            cancelled = await call_ok(client, "cancel_order", {"order_id": order_id})
            assert cancelled["order"]["status"] == "CANCELLED"
            assert cancelled["order"]["id"] == order_id

            again = await call_error(client, "cancel_order", {"order_id": order_id})
            assert again["code"] == "ORDER_NOT_CANCELLABLE"

        profile = await env.rest.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        assert profile.status_code == 200
        assert profile.json()["diet"] == "veg"


async def test_missing_expired_changed_and_reused_confirmations_blocked(
    mcp_factory: Any,
) -> None:
    async with mcp_factory(sim_speed=1) as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        d1 = f"{prefix}D1"
        d2 = f"{prefix}D2"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid),
            make_dish(d1, rid, name="Dish One", allergens=[], price_inr=200),
            make_dish(d2, rid, name="Dish Two", allergens=[], price_inr=100),
        )
        token, user_id = await create_token_user(env, diet="veg", budget=1000)
        async with mcp_client(env, token) as client:
            await call_ok(client, "add_to_cart", {"dish_id": d1})

            missing_arg = await call_error(client, "place_order", {})
            assert missing_arg["code"] == "INVALID_INPUT"

            random_id = str(uuid.uuid4())
            random_confirmation = await call_error(
                client, "place_order", {"confirmation_id": random_id}
            )
            assert random_confirmation["code"] == "CONFIRMATION_NOT_FOUND"

            preview = await call_ok(client, "preview_order")
            await call_ok(client, "add_to_cart", {"dish_id": d2})
            changed = await call_error(
                client,
                "place_order",
                {"confirmation_id": preview["confirmation_id"]},
            )
            assert changed["code"] == "CONFIRMATION_CART_CHANGED"

            preview2 = await call_ok(client, "preview_order")
            await set_confirmation_expired(env.postgres_url, preview2["confirmation_id"])
            expired = await call_error(
                client,
                "place_order",
                {"confirmation_id": preview2["confirmation_id"]},
            )
            assert expired["code"] == "CONFIRMATION_EXPIRED"

            preview3 = await call_ok(client, "preview_order")
            placed = await call_ok(
                client,
                "place_order",
                {"confirmation_id": preview3["confirmation_id"]},
            )
            order_id = placed["order"]["id"]
            reused = await call_error(
                client,
                "place_order",
                {"confirmation_id": preview3["confirmation_id"]},
            )
            assert reused["code"] == "CONFIRMATION_USED"
            assert reused["details"]["existing_order_id"] == order_id

        rows = await fetch_audit_rows(env.postgres_url, user_id)
        outcomes = {(row["tool"], row["outcome"]) for row in rows}
        assert ("place_order", "blocked:CONFIRMATION_NOT_FOUND") in outcomes
        assert ("place_order", "blocked:CONFIRMATION_CART_CHANGED") in outcomes
        assert ("place_order", "blocked:CONFIRMATION_EXPIRED") in outcomes
        assert ("place_order", "blocked:CONFIRMATION_USED") in outcomes


async def test_cross_user_confirmation_isolation(mcp_factory: Any) -> None:
    async with mcp_factory(sim_speed=1) as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        dish_id = f"{prefix}D1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid),
            make_dish(dish_id, rid, name="Dish", allergens=[], price_inr=200),
        )
        token_a, _ = await create_token_user(env)
        token_b, user_b = await create_token_user(env)
        async with mcp_client(env, token_a) as client_a:
            await call_ok(client_a, "add_to_cart", {"dish_id": dish_id})
            preview = await call_ok(client_a, "preview_order")
        async with mcp_client(env, token_b) as client_b:
            foreign = await call_error(
                client_b,
                "place_order",
                {"confirmation_id": preview["confirmation_id"]},
            )
            assert foreign["code"] == "CONFIRMATION_NOT_FOUND"
        rows = await fetch_audit_rows(env.postgres_url, user_b)
        assert any(
            row["tool"] == "place_order" and row["outcome"] == "blocked:CONFIRMATION_NOT_FOUND"
            for row in rows
        )


async def test_high_value_acknowledgement_and_audit(mcp_factory: Any) -> None:
    async with mcp_factory(sim_speed=1) as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        dish_id = f"{prefix}D1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid),
            make_dish(dish_id, rid, name="Chef Special", allergens=[], price_inr=2001),
        )
        token, user_id = await create_token_user(env, diet="veg", budget=500)
        async with mcp_client(env, token) as client:
            await call_ok(client, "add_to_cart", {"dish_id": dish_id})
            preview = await call_ok(client, "preview_order", {"budget_inr": 5000})
            assert preview["requires_high_value_ack"] is True
            assert preview["over_budget"] is False
            blocked = await call_error(
                client,
                "place_order",
                {"confirmation_id": preview["confirmation_id"]},
            )
            assert blocked["code"] == "HIGH_VALUE_ACK_REQUIRED"
            cart = await call_ok(client, "view_cart")
            assert [item["dish_id"] for item in cart["items"]] == [dish_id]
            placed = await call_ok(
                client,
                "place_order",
                {
                    "confirmation_id": preview["confirmation_id"],
                    "acknowledge_high_value": True,
                },
            )
            assert placed["order"]["total_inr"] == 2001
        rows = await fetch_audit_rows(env.postgres_url, user_id)
        assert any(
            row["tool"] == "place_order" and row["outcome"] == "blocked:HIGH_VALUE_ACK_REQUIRED"
            for row in rows
        )


async def test_track_order_reports_simulated_states_and_cross_user_not_found(
    mcp_factory: Any,
) -> None:
    async with mcp_factory(sim_speed=1) as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        dish_id = f"{prefix}D1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid, lat=12.99, lng=77.62),
            make_dish(dish_id, rid, allergens=[], price_inr=200, prep_time_min=10),
        )
        token_a, _ = await create_token_user(env, lat=12.97, lng=77.59)
        token_b, _ = await create_token_user(env)
        async with mcp_client(env, token_a) as client_a:
            await call_ok(client_a, "add_to_cart", {"dish_id": dish_id})
            preview = await call_ok(client_a, "preview_order")
            placed = await call_ok(
                client_a,
                "place_order",
                {"confirmation_id": preview["confirmation_id"]},
            )
            order_id = placed["order"]["id"]

            # sim_speed=1, 20 simulated minutes elapsed = 20 real minutes ago.
            await execute_update(
                env.postgres_url,
                update(Order)
                .where(Order.id == uuid.UUID(order_id))
                .values(placed_at=datetime.now(UTC) - timedelta(minutes=20)),
            )
            tracking = await call_ok(client_a, "track_order", {"order_id": order_id})
            assert "OUT_FOR_DELIVERY" in {event["status"] for event in tracking["history"]}
            too_late = await call_error(client_a, "cancel_order", {"order_id": order_id})
            assert too_late["code"] == "ORDER_NOT_CANCELLABLE"

        async with mcp_client(env, token_b) as client_b:
            foreign_track = await call_error(client_b, "track_order", {"order_id": order_id})
            assert foreign_track["code"] == "NOT_FOUND"
            foreign_cancel = await call_error(client_b, "cancel_order", {"order_id": order_id})
            assert foreign_cancel["code"] == "NOT_FOUND"
