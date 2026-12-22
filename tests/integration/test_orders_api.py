"""Integration tests for previews, confirmation safety and orders."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from app.config import Settings
from app.db.models import Order
from app.db.session import Database
from app.main import create_app
from app.services.orders import stream_order_events
from tests.integration.commerce_support import (
    execute_update,
    fetch_audit_rows,
    insert_rows,
    issue_bearer_token,
    make_dish,
    make_restaurant,
    phase2_cleanup,  # noqa: F401
    set_confirmation_expired,
    set_dish_price,
    set_restaurant_closed,
    signup_user,
    unique_prefix,
)

pytestmark = pytest.mark.asyncio


async def test_preview_place_history_and_confirmation_reuse(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    d1 = f"{prefix}D1"
    d2 = f"{prefix}D2"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Order Kitchen"),
        make_dish(
            d1,
            rid,
            name="Dish One",
            allergens=[],
            price_inr=200,
            prep_time_min=10,
        ),
        make_dish(
            d2,
            rid,
            name="Dish Two",
            allergens=[],
            price_inr=100,
            prep_time_min=20,
        ),
    )
    await signup_user(app_client, diet="veg", budget=1000, address="12 MG Road")
    assert (
        await app_client.post("/api/cart/items", json={"dish_id": d1, "qty": 1})
    ).status_code == 200
    assert (
        await app_client.post("/api/cart/items", json={"dish_id": d2, "qty": 2})
    ).status_code == 200

    preview = await app_client.post("/api/orders/preview")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    confirmation_id = body["confirmation_id"]
    assert uuid.UUID(confirmation_id)
    assert body["total_inr"] == 400
    assert body["eta_min"] == 23
    assert body["delivery_address"] == "12 MG Road"
    assert body["over_budget"] is False
    assert body["amount_over_inr"] == 0
    assert body["requires_high_value_ack"] is False
    assert body["warnings"] == []
    assert "Dish One" in body["summary"]
    assert "Dish Two" in body["summary"]
    assert "400" in body["summary"]
    assert "place_order" in body["instructions_for_assistant"]
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC)

    cart_after_preview = await app_client.get("/api/cart")
    assert cart_after_preview.json()["subtotal_inr"] == 400

    placed = await app_client.post("/api/orders", json={"confirmation_id": confirmation_id})
    assert placed.status_code == 200, placed.text
    order = placed.json()
    order_id = order["id"]
    assert order["status"] == "PLACED"
    assert order["total_inr"] == 400
    assert order["eta_min"] == 23
    assert order["restaurant_name"] == "Order Kitchen"
    assert len(order["items"]) == 2
    assert order["history"][0]["status"] == "PLACED"

    cart_after_place = await app_client.get("/api/cart")
    assert cart_after_place.json()["items"] == []

    detail = await app_client.get(f"/api/orders/{order_id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "PLACED"
    assert {event["status"] for event in detail.json()["history"]} == {"PLACED"}

    history = await app_client.get("/api/orders")
    assert history.status_code == 200
    assert any(item["id"] == order_id for item in history.json())

    reused = await app_client.post("/api/orders", json={"confirmation_id": confirmation_id})
    assert reused.status_code == 409
    reused_body = reused.json()
    assert reused_body["error"]["code"] == "CONFIRMATION_USED"
    assert reused_body["error"]["details"]["existing_order_id"] == order_id


async def test_preview_budget_and_high_value_acknowledgement(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    exact = f"{prefix}D1"
    over = f"{prefix}D2"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Threshold Kitchen"),
        make_dish(exact, rid, name="Exact 2000", allergens=[], price_inr=2000),
        make_dish(over, rid, name="Over 2001", allergens=[], price_inr=2001),
    )
    await signup_user(app_client, diet="veg", budget=1000)

    empty_preview = await app_client.post("/api/orders/preview")
    assert empty_preview.status_code == 409
    assert empty_preview.json()["error"]["code"] == "CART_EMPTY"

    await app_client.post("/api/cart/items", json={"dish_id": exact})
    exact_preview = await app_client.post("/api/orders/preview")
    assert exact_preview.status_code == 200
    exact_body = exact_preview.json()
    assert exact_body["total_inr"] == 2000
    assert exact_body["over_budget"] is True
    assert exact_body["amount_over_inr"] == 1000
    assert exact_body["budget_inr"] == 1000
    assert exact_body["requires_high_value_ack"] is False
    assert any("budget" in warning.lower() for warning in exact_body["warnings"])
    exact_placed = await app_client.post(
        "/api/orders", json={"confirmation_id": exact_body["confirmation_id"]}
    )
    assert exact_placed.status_code == 200, exact_placed.text

    await app_client.post("/api/cart/items", json={"dish_id": over})
    over_preview = await app_client.post("/api/orders/preview", json={"budget_inr": 5000})
    assert over_preview.status_code == 200
    over_body = over_preview.json()
    assert over_body["total_inr"] == 2001
    assert over_body["over_budget"] is False
    assert over_body["budget_inr"] == 5000
    assert over_body["requires_high_value_ack"] is True
    assert any("2000" in warning for warning in over_body["warnings"])

    blocked = await app_client.post(
        "/api/orders", json={"confirmation_id": over_body["confirmation_id"]}
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "HIGH_VALUE_ACK_REQUIRED"
    assert (await app_client.get("/api/cart")).json()["items"] != []
    assert len((await app_client.get("/api/orders")).json()) == 1

    acknowledged = await app_client.post(
        "/api/orders",
        json={
            "confirmation_id": over_body["confirmation_id"],
            "acknowledge_high_value": True,
        },
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["total_inr"] == 2001


async def test_confirmation_not_found_expired_and_missing_id(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(dish_id, rid, allergens=[], price_inr=200),
    )
    await signup_user(app_client, diet="veg")
    await app_client.post("/api/cart/items", json={"dish_id": dish_id})

    missing = await app_client.post("/api/orders", json={})
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "INVALID_INPUT"

    invalid_uuid = await app_client.post("/api/orders", json={"confirmation_id": "not-a-uuid"})
    assert invalid_uuid.status_code == 400

    random_id = await app_client.post("/api/orders", json={"confirmation_id": str(uuid.uuid4())})
    assert random_id.status_code == 404
    assert random_id.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"

    preview = await app_client.post("/api/orders/preview")
    confirmation_id = preview.json()["confirmation_id"]
    first_token = await issue_bearer_token(app_client)

    await signup_user(app_client, diet="veg")
    foreign = await app_client.post("/api/orders", json={"confirmation_id": confirmation_id})
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"

    fresh_preview = await app_client.post(
        "/api/orders/preview",
        headers={"Authorization": f"Bearer {first_token}"},
    )
    assert fresh_preview.status_code == 200
    fresh_id = fresh_preview.json()["confirmation_id"]
    await set_confirmation_expired(postgres_url, fresh_id)
    expired = await app_client.post(
        "/api/orders",
        json={"confirmation_id": fresh_id},
        headers={"Authorization": f"Bearer {first_token}"},
    )
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "CONFIRMATION_EXPIRED"


async def test_confirmation_cart_changed_variants(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    d1 = f"{prefix}D1"
    d2 = f"{prefix}D2"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(d1, rid, name="One", allergens=[], price_inr=100),
        make_dish(d2, rid, name="Two", allergens=[], price_inr=100),
    )
    await signup_user(app_client, diet="veg")
    await app_client.post("/api/cart/items", json={"dish_id": d1})

    # Add after preview.
    preview_add = (await app_client.post("/api/orders/preview")).json()
    await app_client.post("/api/cart/items", json={"dish_id": d2})
    changed_add = await app_client.post(
        "/api/orders", json={"confirmation_id": preview_add["confirmation_id"]}
    )
    assert changed_add.status_code == 409
    assert changed_add.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"

    # Quantity change after preview.
    preview_qty = (await app_client.post("/api/orders/preview")).json()
    await app_client.patch(f"/api/cart/items/{d1}", json={"qty": 2})
    changed_qty = await app_client.post(
        "/api/orders", json={"confirmation_id": preview_qty["confirmation_id"]}
    )
    assert changed_qty.status_code == 409
    assert changed_qty.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"

    # Remove after preview.
    preview_remove = (await app_client.post("/api/orders/preview")).json()
    await app_client.delete(f"/api/cart/items/{d2}")
    changed_remove = await app_client.post(
        "/api/orders", json={"confirmation_id": preview_remove["confirmation_id"]}
    )
    assert changed_remove.status_code == 409
    assert changed_remove.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"


async def test_restaurant_closed_between_preview_and_place(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(dish_id, rid, allergens=[]),
    )
    await signup_user(app_client, diet="veg")
    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview = await app_client.post("/api/orders/preview")
    assert preview.status_code == 200
    await set_restaurant_closed(postgres_url, rid)
    closed = await app_client.post(
        "/api/orders", json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert closed.status_code == 403
    assert closed.json()["error"]["code"] == "RESTAURANT_CLOSED"


async def test_cancel_lifecycle_and_cross_user_isolation(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    # Distance is non-zero so OUT_FOR_DELIVERY is a real window.
    await insert_rows(
        postgres_url,
        make_restaurant(rid, lat=12.99, lng=77.62),
        make_dish(dish_id, rid, allergens=[], price_inr=200, prep_time_min=10),
    )
    await signup_user(
        app_client,
        diet="veg",
        lat=12.97,
        lng=77.59,
    )

    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview = await app_client.post("/api/orders/preview")
    placed = await app_client.post(
        "/api/orders", json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["id"]
    eta_min = placed.json()["eta_min"]
    assert eta_min >= 20

    cancelled = await app_client.post(f"/api/orders/{order_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    cancelled_body = cancelled.json()
    assert cancelled_body["status"] == "CANCELLED"
    assert cancelled_body["cancelled_at"] is not None
    assert "CANCELLED" in {event["status"] for event in cancelled_body["history"]}
    again = await app_client.post(f"/api/orders/{order_id}/cancel")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"

    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview_2 = await app_client.post("/api/orders/preview")
    placed_2 = await app_client.post(
        "/api/orders", json={"confirmation_id": preview_2.json()["confirmation_id"]}
    )
    order_2_id = placed_2.json()["id"]
    first_token = await issue_bearer_token(app_client)

    # Simulated elapsed minutes = 20: in OUT_FOR_DELIVERY (prep_end = eta - travel).
    now = datetime.now(UTC)
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(order_2_id))
        .values(placed_at=now - timedelta(minutes=1)),
    )
    dispatched = await app_client.get(
        f"/api/orders/{order_2_id}",
        headers={"Authorization": f"Bearer {first_token}"},
    )
    assert dispatched.status_code == 200
    assert dispatched.json()["status"] == "OUT_FOR_DELIVERY"
    assert "OUT_FOR_DELIVERY" in {event["status"] for event in dispatched.json()["history"]}
    too_late = await app_client.post(
        f"/api/orders/{order_2_id}/cancel",
        headers={"Authorization": f"Bearer {first_token}"},
    )
    assert too_late.status_code == 409
    assert too_late.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"

    # Cross-user order access and cancellation return the same NOT_FOUND.
    await signup_user(app_client, diet="veg")
    foreign_get = await app_client.get(f"/api/orders/{order_2_id}")
    assert foreign_get.status_code == 404
    assert foreign_get.json()["error"]["code"] == "NOT_FOUND"
    foreign_cancel = await app_client.post(f"/api/orders/{order_2_id}/cancel")
    assert foreign_cancel.status_code == 404
    assert foreign_cancel.json()["error"]["code"] == "NOT_FOUND"

    # Simulated elapsed minutes = 100: DELIVERED.
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(order_2_id))
        .values(placed_at=datetime.now(UTC) - timedelta(minutes=5)),
    )
    delivered = await app_client.get(
        f"/api/orders/{order_2_id}",
        headers={"Authorization": f"Bearer {first_token}"},
    )
    assert delivered.status_code == 200
    assert delivered.json()["status"] == "DELIVERED"
    assert delivered.json()["eta_minutes_remaining"] == 0
    assert "DELIVERED" in {event["status"] for event in delivered.json()["history"]}


async def test_confirmation_price_change_rolls_back_atomically(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(dish_id, rid, allergens=[], price_inr=100),
    )
    await signup_user(app_client, diet="veg")
    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview = await app_client.post("/api/orders/preview")
    assert preview.status_code == 200

    await set_dish_price(postgres_url, dish_id, 120)
    changed = await app_client.post(
        "/api/orders", json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"

    cart = await app_client.get("/api/cart")
    assert cart.status_code == 200
    assert cart.json()["subtotal_inr"] == 120
    assert [item["dish_id"] for item in cart.json()["items"]] == [dish_id]
    orders = await app_client.get("/api/orders")
    assert orders.status_code == 200
    assert orders.json() == []

    fresh_preview = await app_client.post("/api/orders/preview")
    assert fresh_preview.status_code == 200
    assert fresh_preview.json()["total_inr"] == 120
    placed = await app_client.post(
        "/api/orders", json={"confirmation_id": fresh_preview.json()["confirmation_id"]}
    )
    assert placed.status_code == 200, placed.text
    assert placed.json()["total_inr"] == 120


async def test_tracking_every_status_and_idempotent_history(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, lat=12.99, lng=77.62),
        make_dish(dish_id, rid, allergens=[], price_inr=200, prep_time_min=10),
    )
    await signup_user(app_client, diet="veg", lat=12.97, lng=77.59)
    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview = await app_client.post("/api/orders/preview")
    placed = await app_client.post(
        "/api/orders", json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["id"]
    eta_min = placed.json()["eta_min"]
    assert eta_min >= 20

    async def read_order() -> dict[str, Any]:
        response = await app_client.get(f"/api/orders/{order_id}")
        assert response.status_code == 200, response.text
        data: dict[str, Any] = response.json()
        return data

    initial = await read_order()
    assert initial["status"] == "PLACED"
    assert initial["eta_minutes_remaining"] == eta_min
    assert [event["status"] for event in initial["history"]] == ["PLACED"]
    assert len((await read_order())["history"]) == len(initial["history"])

    # Simulated elapsed minutes: 2 -> ACCEPTED.
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(order_id))
        .values(placed_at=datetime.now(UTC) - timedelta(seconds=6)),
    )
    accepted = await read_order()
    assert accepted["status"] == "ACCEPTED"
    assert accepted["eta_minutes_remaining"] > 0
    assert {"PLACED", "ACCEPTED"} <= {event["status"] for event in accepted["history"]}
    assert len((await read_order())["history"]) == len(accepted["history"])

    # Simulated elapsed minutes: 4 -> PREPARING.
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(order_id))
        .values(placed_at=datetime.now(UTC) - timedelta(seconds=12)),
    )
    preparing = await read_order()
    assert preparing["status"] == "PREPARING"
    assert "PREPARING" in {event["status"] for event in preparing["history"]}
    assert len((await read_order())["history"]) == len(preparing["history"])

    # Simulated elapsed minutes: 20 -> OUT_FOR_DELIVERY.
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(order_id))
        .values(placed_at=datetime.now(UTC) - timedelta(minutes=1)),
    )
    out = await read_order()
    assert out["status"] == "OUT_FOR_DELIVERY"
    assert "OUT_FOR_DELIVERY" in {event["status"] for event in out["history"]}
    assert len((await read_order())["history"]) == len(out["history"])

    # Simulated elapsed minutes: 100 -> DELIVERED.
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(order_id))
        .values(placed_at=datetime.now(UTC) - timedelta(minutes=5)),
    )
    delivered = await read_order()
    assert delivered["status"] == "DELIVERED"
    assert delivered["eta_minutes_remaining"] == 0
    assert "DELIVERED" in {event["status"] for event in delivered["history"]}
    assert len((await read_order())["history"]) == len(delivered["history"])


async def test_cancel_allowed_during_accepted_and_preparing(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, lat=12.99, lng=77.62),
        make_dish(dish_id, rid, allergens=[], prep_time_min=10),
    )
    await signup_user(app_client, diet="veg", lat=12.97, lng=77.59)

    async def place() -> str:
        await app_client.post("/api/cart/items", json={"dish_id": dish_id})
        preview = await app_client.post("/api/orders/preview")
        placed = await app_client.post(
            "/api/orders", json={"confirmation_id": preview.json()["confirmation_id"]}
        )
        assert placed.status_code == 200, placed.text
        order_id: str = placed.json()["id"]
        return order_id

    accepted_id = await place()
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(accepted_id))
        .values(placed_at=datetime.now(UTC) - timedelta(seconds=6)),
    )
    accepted = await app_client.get(f"/api/orders/{accepted_id}")
    assert accepted.json()["status"] == "ACCEPTED"
    cancelled_accepted = await app_client.post(f"/api/orders/{accepted_id}/cancel")
    assert cancelled_accepted.status_code == 200, cancelled_accepted.text
    assert cancelled_accepted.json()["status"] == "CANCELLED"

    preparing_id = await place()
    await execute_update(
        postgres_url,
        update(Order)
        .where(Order.id == uuid.UUID(preparing_id))
        .values(placed_at=datetime.now(UTC) - timedelta(seconds=12)),
    )
    preparing = await app_client.get(f"/api/orders/{preparing_id}")
    assert preparing.json()["status"] == "PREPARING"
    cancelled_preparing = await app_client.post(f"/api/orders/{preparing_id}/cancel")
    assert cancelled_preparing.status_code == 200, cancelled_preparing.text
    assert cancelled_preparing.json()["status"] == "CANCELLED"


async def test_blocked_actions_write_audit_log(app_client: AsyncClient, postgres_url: str) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    peanut_dish = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(peanut_dish, rid, allergens=["peanut"]),
    )
    signup = await signup_user(app_client, diet="veg", allergens=["peanut"])
    user_id = signup.json()["user_id"]

    blocked_add = await app_client.post("/api/cart/items", json={"dish_id": peanut_dish})
    assert blocked_add.status_code == 403
    assert blocked_add.json()["error"]["code"] == "ALLERGEN_CONFLICT"
    empty_preview = await app_client.post("/api/orders/preview")
    assert empty_preview.status_code == 409
    random_confirmation = await app_client.post(
        "/api/orders", json={"confirmation_id": str(uuid.uuid4())}
    )
    assert random_confirmation.status_code == 404
    missing_order = await app_client.get(f"/api/orders/{uuid.uuid4()}")
    assert missing_order.status_code == 404

    rows = await fetch_audit_rows(postgres_url, user_id)
    pairs = {(row["tool"], row["outcome"]) for row in rows}
    assert ("add_to_cart", "blocked:ALLERGEN_CONFLICT") in pairs
    assert ("preview_order", "blocked:CART_EMPTY") in pairs
    assert ("place_order", "blocked:CONFIRMATION_NOT_FOUND") in pairs
    assert ("track_order", "blocked:NOT_FOUND") in pairs
    assert all(row["outcome"].startswith("blocked:") for row in rows)


async def test_order_stream_emits_sse_until_delivered(
    postgres_url: str, settings_factory: Any
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(
            dish_id,
            rid,
            allergens=[],
            price_inr=100,
            prep_time_min=1,
        ),
    )
    settings: Settings = settings_factory(database_url=postgres_url, sim_speed=10000)
    application = create_app(settings)
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            unauth = await client.get(f"/api/orders/{uuid.uuid4()}/stream")
            assert unauth.status_code == 401
            assert unauth.json()["error"]["code"] == "UNAUTHENTICATED"
            await signup_user(client, diet="veg")
            await client.post("/api/cart/items", json={"dish_id": dish_id})
            preview = await client.post("/api/orders/preview")
            placed = await client.post(
                "/api/orders",
                json={"confirmation_id": preview.json()["confirmation_id"]},
            )
            assert placed.status_code == 200, placed.text
            order_id = placed.json()["id"]

            streamed = await asyncio.wait_for(
                client.get(f"/api/orders/{order_id}/stream"),
                timeout=5.0,
            )
            assert streamed.status_code == 200
            assert streamed.headers["content-type"].startswith("text/event-stream")
            assert "event: order_update" in streamed.text
            assert "DELIVERED" in streamed.text
    finally:
        await application.state.database.dispose()


async def test_order_stream_heartbeat_and_disconnect(
    app_client: AsyncClient, postgres_url: str, settings_factory: Any
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(dish_id, rid, allergens=[], price_inr=100, prep_time_min=10),
    )
    signup = await signup_user(app_client, diet="veg")
    user_id = signup.json()["user_id"]
    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview = await app_client.post("/api/orders/preview")
    placed = await app_client.post(
        "/api/orders", json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["id"]

    settings: Settings = settings_factory(database_url=postgres_url, sim_speed=1)
    database = Database(postgres_url)
    checks = 0

    async def is_disconnected() -> bool:
        nonlocal checks
        checks += 1
        return checks > 2

    chunks: list[str] = []
    try:
        async for chunk in stream_order_events(
            database,
            settings,
            uuid.UUID(user_id),
            uuid.UUID(order_id),
            is_disconnected=is_disconnected,
            poll_interval=0.01,
            heartbeat_interval=0.0,
        ):
            chunks.append(chunk)
    finally:
        await database.dispose()

    assert any("event: order_update" in chunk for chunk in chunks)
    assert ": heartbeat\n\n" in chunks
    assert checks == 3
