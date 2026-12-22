"""Integration tests for cart operations and safety checks."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.domain.enums import DishKind
from tests.integration.commerce_support import (
    insert_rows,
    issue_bearer_token,
    make_dish,
    make_restaurant,
    phase2_cleanup,  # noqa: F401
    signup_user,
    unique_prefix,
)

pytestmark = pytest.mark.asyncio


async def test_cart_add_view_update_remove_and_clear(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    d1 = f"{prefix}D1"
    d2 = f"{prefix}D2"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Cart Kitchen"),
        make_dish(
            d1,
            rid,
            name="Dish One",
            allergens=[],
            price_inr=100,
            prep_time_min=10,
        ),
        make_dish(
            d2,
            rid,
            name="Dish Two",
            allergens=[],
            price_inr=50,
            prep_time_min=20,
        ),
    )
    await signup_user(app_client, diet="veg", budget=150, address="Flat 7")

    empty = await app_client.get("/api/cart")
    assert empty.status_code == 200
    empty_body = empty.json()
    assert empty_body["restaurant"] is None
    assert empty_body["items"] == []
    assert empty_body["subtotal_inr"] == 0
    assert empty_body["eta_min"] == 0
    assert empty_body["budget_inr"] == 150
    assert empty_body["over_budget"] is False
    assert empty_body["high_value"] is False
    assert empty_body["delivery_address"] == "Flat 7"

    added = await app_client.post("/api/cart/items", json={"dish_id": d1, "qty": 1})
    assert added.status_code == 200, added.text
    body = added.json()
    assert body["restaurant"] == {"id": rid, "name": "Cart Kitchen", "is_open": True}
    assert body["items"] == [
        {
            "dish_id": d1,
            "name": "Dish One",
            "qty": 1,
            "unit_price_inr": 100,
            "line_total_inr": 100,
        }
    ]
    assert body["subtotal_inr"] == 100
    assert body["eta_min"] == 13
    assert body["over_budget"] is False

    second = await app_client.post("/api/cart/items", json={"dish_id": d2, "qty": 1})
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["subtotal_inr"] == 150
    assert second_body["eta_min"] == 23
    assert second_body["over_budget"] is False

    updated = await app_client.patch(f"/api/cart/items/{d1}", json={"qty": 2})
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["subtotal_inr"] == 250
    assert updated_body["over_budget"] is True
    first_item = next(item for item in updated_body["items"] if item["dish_id"] == d1)
    assert first_item["qty"] == 2
    assert first_item["line_total_inr"] == 200

    summed = await app_client.post("/api/cart/items", json={"dish_id": d1, "qty": 1})
    assert summed.status_code == 200
    assert next(item for item in summed.json()["items"] if item["dish_id"] == d1)["qty"] == 3

    removed_by_set = await app_client.post(
        "/api/cart/items",
        json={"dish_id": d2, "qty": 0, "mode": "set"},
    )
    assert removed_by_set.status_code == 200
    assert [item["dish_id"] for item in removed_by_set.json()["items"]] == [d1]

    removed = await app_client.delete(f"/api/cart/items/{d1}")
    assert removed.status_code == 200
    assert removed.json()["restaurant"] is None
    assert removed.json()["items"] == []

    await app_client.post("/api/cart/items", json={"dish_id": d1, "qty": 1})
    cleared = await app_client.delete("/api/cart")
    assert cleared.status_code == 200
    assert cleared.json()["items"] == []
    assert cleared.json()["subtotal_inr"] == 0


async def test_cart_safety_mismatch_replace_and_bounds(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    r1 = f"{prefix}R1"
    r2 = f"{prefix}R2"
    rc = f"{prefix}RC"
    safe1 = f"{prefix}D1"
    safe2 = f"{prefix}D2"
    peanut = f"{prefix}D3"
    unknown = f"{prefix}D4"
    nonveg = f"{prefix}D5"
    closed_dish = f"{prefix}D6"
    await insert_rows(
        postgres_url,
        make_restaurant(r1, name="First Kitchen"),
        make_restaurant(r2, name="Second Kitchen"),
        make_restaurant(rc, name="Closed Kitchen", is_open=False),
        make_dish(safe1, r1, name="Safe One", allergens=[]),
        make_dish(safe2, r2, name="Safe Two", allergens=[]),
        make_dish(peanut, r2, name="Peanut Dish", allergens=["peanut"]),
        make_dish(unknown, r2, name="Unknown Dish", allergens=None),
        make_dish(nonveg, r1, name="Chicken Dish", kind=DishKind.nonveg, allergens=[]),
        make_dish(closed_dish, rc, name="Closed Dish", allergens=[]),
    )
    await signup_user(app_client, diet="veg", allergens=["peanut"])

    first = await app_client.post("/api/cart/items", json={"dish_id": safe1})
    assert first.status_code == 200

    for dish_id, expected_code in (
        (peanut, "ALLERGEN_CONFLICT"),
        (unknown, "ALLERGEN_DATA_UNVERIFIED"),
        (closed_dish, "RESTAURANT_CLOSED"),
        (nonveg, "DIET_CONFLICT"),
    ):
        response = await app_client.post("/api/cart/items", json={"dish_id": dish_id})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == expected_code

    mismatch = await app_client.post("/api/cart/items", json={"dish_id": safe2})
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "CART_RESTAURANT_MISMATCH"

    replaced = await app_client.post(
        "/api/cart/items", json={"dish_id": safe2, "replace_cart": True}
    )
    assert replaced.status_code == 200
    assert replaced.json()["restaurant"]["id"] == r2
    assert [item["dish_id"] for item in replaced.json()["items"]] == [safe2]

    # Client-supplied prices are ignored; the database price is used.
    manipulated = await app_client.post(
        "/api/cart/items",
        json={
            "dish_id": safe2,
            "qty": 1,
            "price_inr": 1,
            "unit_price_inr": 1,
            "line_total_inr": 1,
        },
    )
    assert manipulated.status_code == 200, manipulated.text
    manipulated_body = manipulated.json()
    assert manipulated_body["subtotal_inr"] == 400
    assert manipulated_body["items"][0]["unit_price_inr"] == 200
    assert manipulated_body["items"][0]["qty"] == 2

    too_many = await app_client.post("/api/cart/items", json={"dish_id": safe2, "qty": 21})
    assert too_many.status_code == 400
    assert too_many.json()["error"]["code"] == "INVALID_INPUT"

    zero_add = await app_client.post("/api/cart/items", json={"dish_id": safe2, "qty": 0})
    assert zero_add.status_code == 400

    over_set = await app_client.patch(f"/api/cart/items/{safe2}", json={"qty": 21})
    assert over_set.status_code == 400

    missing = await app_client.post("/api/cart/items", json={"dish_id": f"{prefix}NOPE"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    missing_remove = await app_client.delete(f"/api/cart/items/{prefix}NOPE")
    assert missing_remove.status_code == 404


async def test_vegan_requires_explicit_compatibility(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    unknown_dish = f"{prefix}D1"
    vegan_dish = f"{prefix}D2"
    not_vegan_dish = f"{prefix}D3"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Vegan Kitchen"),
        make_dish(
            unknown_dish,
            rid,
            name="Maybe Vegan",
            kind=DishKind.veg,
            vegan_compatible=None,
            allergens=[],
        ),
        make_dish(
            vegan_dish,
            rid,
            name="Verified Vegan",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=[],
        ),
        make_dish(
            not_vegan_dish,
            rid,
            name="Not Vegan",
            kind=DishKind.veg,
            vegan_compatible=False,
            allergens=[],
        ),
    )
    await signup_user(app_client, diet="vegan", allergens=[])

    for dish_id in (unknown_dish, not_vegan_dish):
        rejected = await app_client.post("/api/cart/items", json={"dish_id": dish_id})
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "DIET_CONFLICT"

    accepted = await app_client.post("/api/cart/items", json={"dish_id": vegan_dish})
    assert accepted.status_code == 200


async def test_cart_isolation_between_users(app_client: AsyncClient, postgres_url: str) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Isolation Kitchen"),
        make_dish(dish_id, rid, name="Shared Dish", allergens=[]),
    )
    await signup_user(app_client, diet="veg")
    first_token = await issue_bearer_token(app_client)
    assert (await app_client.post("/api/cart/items", json={"dish_id": dish_id})).status_code == 200

    await signup_user(app_client, diet="veg")
    second_cart = await app_client.get("/api/cart")
    assert second_cart.status_code == 200
    assert second_cart.json()["items"] == []
    assert (await app_client.delete(f"/api/cart/items/{dish_id}")).status_code == 404

    first_cart = await app_client.get(
        "/api/cart", headers={"Authorization": f"Bearer {first_token}"}
    )
    assert first_cart.status_code == 200
    assert [item["dish_id"] for item in first_cart.json()["items"]] == [dish_id]
