"""Integration tests for updating food preferences and enforcement."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.domain.enums import DishKind
from tests.integration.commerce_support import (
    insert_rows,
    make_dish,
    make_restaurant,
    phase2_cleanup,  # noqa: F401
    signup_user,
    unique_prefix,
)

pytestmark = pytest.mark.asyncio


async def test_updated_preferences_change_search_and_checkout_checks(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    city = f"TestCity {prefix}"
    rid = f"{prefix}R1"
    safe_vegan = f"{prefix}D1"
    dairy_veg = f"{prefix}D2"
    peanut_vegan = f"{prefix}D3"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Preference Kitchen", city=city),
        make_dish(
            safe_vegan,
            rid,
            name="Safe Vegan Bowl",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=[],
        ),
        make_dish(
            dairy_veg,
            rid,
            name="Paneer Bowl",
            kind=DishKind.veg,
            vegan_compatible=False,
            allergens=[],
        ),
        make_dish(
            peanut_vegan,
            rid,
            name="Peanut Bowl",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=["peanut"],
        ),
    )
    await signup_user(app_client, diet="veg", allergens=[], city=city)

    initial = await app_client.get("/api/restaurants")
    assert initial.status_code == 200
    assert [dish["dish_id"] for dish in initial.json()["results"][0]["matching_dishes"]] == [
        safe_vegan,
        dairy_veg,
        peanut_vegan,
    ]

    # Add a dish that is allowed before the restriction changes.
    added = await app_client.post("/api/cart/items", json={"dish_id": dairy_veg})
    assert added.status_code == 200, added.text

    updated = await app_client.put(
        "/api/profile",
        json={"diet": "vegan", "allergens": ["peanuts"], "default_budget_inr": 800},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["diet"] == "vegan"
    assert updated.json()["allergens"] == ["peanut"]
    assert updated.json()["default_budget_inr"] == 800

    after = await app_client.get("/api/restaurants")
    assert after.status_code == 200
    assert [dish["dish_id"] for dish in after.json()["results"][0]["matching_dishes"]] == [
        safe_vegan
    ]
    assert after.json()["applied_profile"] == {"diet": "vegan", "allergens": ["peanut"]}
    assert after.json()["hidden_for_safety"] == 2

    # New cart additions are checked with the latest preferences.
    blocked_diet = await app_client.post("/api/cart/items", json={"dish_id": dairy_veg})
    assert blocked_diet.status_code == 403
    assert blocked_diet.json()["error"]["code"] == "DIET_CONFLICT"
    blocked_allergen = await app_client.post(
        "/api/cart/items", json={"dish_id": peanut_vegan}
    )
    assert blocked_allergen.status_code == 403
    assert blocked_allergen.json()["error"]["code"] == "ALLERGEN_CONFLICT"

    # The cart already contains dairy_veg, so checkout now rejects it.
    preview = await app_client.post("/api/orders/preview")
    assert preview.status_code == 403
    assert preview.json()["error"]["code"] == "DIET_CONFLICT"


async def test_invalid_updates_do_not_remove_existing_restrictions(
    app_client: AsyncClient,
) -> None:
    await signup_user(app_client, diet="jain", allergens=["peanut"])
    profile = (await app_client.get("/api/profile")).json()
    assert profile["diet"] == "jain"
    assert profile["allergens"] == ["peanut"]

    bad_diet = await app_client.put("/api/profile", json={"diet": "invalid"})
    assert bad_diet.status_code == 400
    bad_budget = await app_client.put("/api/profile", json={"default_budget_inr": 0})
    assert bad_budget.status_code == 400
    null_allergens = await app_client.put("/api/profile", json={"allergens": None})
    assert null_allergens.status_code == 400
    assert null_allergens.json()["error"]["code"] == "INVALID_INPUT"

    current = (await app_client.get("/api/profile")).json()
    assert current["diet"] == "jain"
    assert current["allergens"] == ["peanut"]
