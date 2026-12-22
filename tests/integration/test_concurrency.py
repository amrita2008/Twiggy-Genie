"""Concurrency tests for cart locks and single-use confirmations."""

from __future__ import annotations

import asyncio

import pytest
from httpx import AsyncClient

from tests.integration.commerce_support import (
    insert_rows,
    make_dish,
    make_restaurant,
    phase2_cleanup,  # noqa: F401
    signup_user,
    unique_prefix,
)

pytestmark = pytest.mark.asyncio


async def test_parallel_add_to_cart_keeps_final_quantity(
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

    for _ in range(5):
        await app_client.delete("/api/cart")
        first, second = await asyncio.gather(
            app_client.post("/api/cart/items", json={"dish_id": dish_id, "qty": 1}),
            app_client.post("/api/cart/items", json={"dish_id": dish_id, "qty": 1}),
        )
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        cart = await app_client.get("/api/cart")
        assert cart.json()["items"][0]["qty"] == 2


async def test_parallel_place_order_with_one_confirmation(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(dish_id, rid, allergens=[], price_inr=150),
    )
    await signup_user(app_client, diet="veg", budget=1000)
    await app_client.post("/api/cart/items", json={"dish_id": dish_id})
    preview = await app_client.post("/api/orders/preview")
    confirmation_id = preview.json()["confirmation_id"]

    first, second = await asyncio.gather(
        app_client.post("/api/orders", json={"confirmation_id": confirmation_id}),
        app_client.post("/api/orders", json={"confirmation_id": confirmation_id}),
    )
    responses = [first, second]
    success = [response for response in responses if response.status_code == 200]
    conflicts = [response for response in responses if response.status_code == 409]
    assert len(success) == 1
    assert len(conflicts) == 1
    winner_id = success[0].json()["id"]
    conflict_body = conflicts[0].json()
    assert conflict_body["error"]["code"] == "CONFIRMATION_USED"
    assert conflict_body["error"]["details"]["existing_order_id"] == winner_id

    orders = await app_client.get("/api/orders")
    assert orders.status_code == 200
    assert len(orders.json()) == 1


async def test_add_racing_place_order_never_mixes_cart(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    d1 = f"{prefix}D1"
    d2 = f"{prefix}D2"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(d1, rid, name="Previewed Dish", allergens=[], price_inr=100),
        make_dish(d2, rid, name="Racing Dish", allergens=[], price_inr=100),
    )
    await signup_user(app_client, diet="veg", budget=1000)

    for _ in range(3):
        await app_client.delete("/api/cart")
        await app_client.post("/api/cart/items", json={"dish_id": d1})
        preview = await app_client.post("/api/orders/preview")
        assert preview.status_code == 200, preview.text
        confirmation_id = preview.json()["confirmation_id"]

        placed, added = await asyncio.gather(
            app_client.post("/api/orders", json={"confirmation_id": confirmation_id}),
            app_client.post("/api/cart/items", json={"dish_id": d2, "qty": 1}),
        )
        assert added.status_code == 200, added.text
        if placed.status_code == 200:
            order = placed.json()
            assert [item["dish_id"] for item in order["items"]] == [d1]
            detail = await app_client.get(f"/api/orders/{order['id']}")
            assert detail.status_code == 200
            assert [item["dish_id"] for item in detail.json()["items"]] == [d1]
        else:
            assert placed.status_code == 409
            assert placed.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"
            cart = await app_client.get("/api/cart")
            assert {item["dish_id"] for item in cart.json()["items"]} == {d1, d2}
