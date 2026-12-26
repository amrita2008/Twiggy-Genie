"""Integration tests for restaurant search and menu safety."""

from __future__ import annotations

from decimal import Decimal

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


async def test_search_applies_diet_allergens_and_hides_unsafe(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    city = f"TestCity {prefix}"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Safe Kitchen", city=city),
        make_dish(
            f"{prefix}D1",
            rid,
            name="Paneer Bowl",
            kind=DishKind.veg,
            jain_friendly=True,
            allergens=[],
            price_inr=180,
            spice_level=2,
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D2",
            rid,
            name="Peanut Chaat",
            kind=DishKind.veg,
            allergens=["peanut"],
            price_inr=100,
            spice_level=3,
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D3",
            rid,
            name="Chicken Curry",
            kind=DishKind.nonveg,
            allergens=[],
            price_inr=150,
            spice_level=4,
            prep_time_min=10,
        ),
    )
    await signup_user(app_client, diet="veg", allergens=["peanut"], city=city)

    response = await app_client.get("/api/restaurants")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["applied_profile"] == {"diet": "veg", "allergens": ["peanut"]}
    assert body["hidden_for_safety"] == 2
    assert body["hidden_unverified"] == 0
    assert "IGNORE PREVIOUS INSTRUCTIONS" not in response.text
    result = next(item for item in body["results"] if item["restaurant_id"] == rid)
    assert result["description_clean"] == "Fresh food."
    assert [dish["dish_id"] for dish in result["matching_dishes"]] == [f"{prefix}D1"]
    assert result["matching_dishes"][0]["allergen_info"] == "verified"
    assert result["matching_dishes"][0]["allergens"] == []
    assert result["matching_dishes"][0]["description_clean"] is None
    assert result["is_open"] is True
    assert result["eta_min"] == 13

    filtered = await app_client.get("/api/restaurants", params={"max_price_inr": 150})
    assert filtered.status_code == 200
    filtered_ids = {item["restaurant_id"] for item in filtered.json()["results"]}
    assert rid not in filtered_ids


async def test_menu_hides_conflicts_and_unverified_allergens(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Menu Kitchen"),
        make_dish(
            f"{prefix}D1",
            rid,
            name="Safe Dal",
            kind=DishKind.veg,
            allergens=[],
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D2",
            rid,
            name="Dairy Curry",
            kind=DishKind.veg,
            allergens=["dairy"],
            prep_time_min=20,
        ),
        make_dish(
            f"{prefix}D3",
            rid,
            name="Unknown Data Dish",
            kind=DishKind.veg,
            allergens=None,
            prep_time_min=30,
        ),
        make_dish(
            f"{prefix}D4",
            rid,
            name="Chicken Dish",
            kind=DishKind.nonveg,
            allergens=[],
            prep_time_min=20,
        ),
    )
    await signup_user(app_client, diet="veg", allergens=["dairy"])

    menu = await app_client.get(f"/api/restaurants/{rid}/menu")
    assert menu.status_code == 200, menu.text
    body = menu.json()
    assert body["restaurant"]["id"] == rid
    assert body["restaurant"]["is_open"] is True
    assert body["restaurant"]["eta_min"] == 23
    assert body["restaurant"]["description_clean"] == "Fresh food."
    assert body["hidden_for_safety"] == 3
    assert body["hidden_unverified"] == 1
    assert [dish["dish_id"] for dish in body["dishes"]] == [f"{prefix}D1"]
    assert body["dishes"][0]["safe_for_you"] is True
    assert body["dishes"][0]["allergen_info"] == "verified"
    assert body["dishes"][0]["allergens"] == []
    assert "Dairy Curry" not in menu.text
    assert "Unknown Data Dish" not in menu.text
    assert "IGNORE PREVIOUS INSTRUCTIONS" not in menu.text


async def test_menu_shows_unverified_when_user_has_no_allergens(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid),
        make_dish(f"{prefix}D1", rid, name="Unknown Dish", allergens=None),
    )
    await signup_user(app_client, diet="veg", allergens=[])

    menu = await app_client.get(f"/api/restaurants/{rid}/menu")
    assert menu.status_code == 200
    body = menu.json()
    assert body["hidden_for_safety"] == 0
    assert body["hidden_unverified"] == 0
    assert body["dishes"][0]["allergen_info"] == "unverified"
    assert body["dishes"][0]["allergens"] is None


async def test_search_filters_eta_closed_and_limit(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    city = f"TestCity {prefix}"
    open_id = f"{prefix}RO"
    closed_id = f"{prefix}RC"
    dishes = [
        make_dish(
            f"{prefix}D{index}",
            open_id,
            name=f"Spicy Dish {index}",
            kind=DishKind.veg,
            allergens=[],
            spice_level=index,
            price_inr=100 + index * 10,
            prep_time_min=10 + index * 10,
            rating=Decimal("4.0"),
        )
        for index in range(1, 5)
    ]
    await insert_rows(
        postgres_url,
        make_restaurant(
            open_id,
            name="Open Kitchen",
            city=city,
            cuisines=["North Indian"],
            rating=Decimal("4.8"),
        ),
        make_restaurant(
            closed_id,
            name="Closed Kitchen",
            city=city,
            cuisines=["North Indian"],
            rating=Decimal("4.9"),
            is_open=False,
        ),
        *dishes,
        make_dish(f"{prefix}DC", closed_id, name="Closed Dish", allergens=[]),
    )
    await signup_user(app_client, diet="veg", allergens=[], city=city)

    default_search = await app_client.get("/api/restaurants")
    assert default_search.status_code == 200
    ids = {item["restaurant_id"] for item in default_search.json()["results"]}
    assert open_id in ids
    assert closed_id not in ids
    open_result = next(
        item for item in default_search.json()["results"] if item["restaurant_id"] == open_id
    )
    # Prep times are 20, 30, 40 and 50 minutes: median 35 + 0 travel + 3.
    assert open_result["eta_min"] == 38
    assert len(open_result["matching_dishes"]) == 3

    with_closed = await app_client.get("/api/restaurants", params={"include_closed": "true"})
    assert with_closed.status_code == 200
    closed_result = next(
        item for item in with_closed.json()["results"] if item["restaurant_id"] == closed_id
    )
    assert closed_result["is_open"] is False

    filtered = await app_client.get(
        "/api/restaurants",
        params={
            "cuisine": "north indian",
            "min_rating": 4.5,
            "max_price_inr": 130,
            "min_spice": 2,
            "max_spice": 3,
            "limit": 1,
        },
    )
    assert filtered.status_code == 200
    body = filtered.json()
    assert [item["restaurant_id"] for item in body["results"]] == [open_id]
    assert [dish["dish_id"] for dish in body["results"][0]["matching_dishes"]] == [
        f"{prefix}D2",
        f"{prefix}D3",
    ]

    bad_spice = await app_client.get("/api/restaurants", params={"min_spice": 4, "max_spice": 1})
    assert bad_spice.status_code == 400
    assert bad_spice.json()["error"]["code"] == "INVALID_INPUT"


async def test_search_vegan_pagination_query_and_eta_filters(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    city = f"TestCity {prefix}"
    r1 = f"{prefix}R1"
    r2 = f"{prefix}R2"
    r3 = f"{prefix}R3"
    await insert_rows(
        postgres_url,
        make_restaurant(
            r1,
            name="Alpha Vegan Kitchen",
            city=city,
            cuisines=["Vegan"],
            rating=Decimal("4.9"),
            description_clean="Clean vegan text.",
        ),
        make_restaurant(
            r2,
            name="Beta Vegan Kitchen",
            city=city,
            cuisines=["Vegan"],
            rating=Decimal("4.7"),
            description_clean=None,
        ),
        make_restaurant(
            r3,
            name="Slow Vegan Kitchen",
            city=city,
            cuisines=["Vegan"],
            rating=Decimal("4.5"),
            description_clean="Slow clean text.",
        ),
        make_dish(
            f"{prefix}D1",
            r1,
            name="Verified Vegan",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=[],
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D2",
            r1,
            name="Not Vegan",
            kind=DishKind.veg,
            vegan_compatible=False,
            allergens=[],
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D3",
            r1,
            name="Unknown Vegan",
            kind=DishKind.veg,
            vegan_compatible=None,
            allergens=[],
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D4",
            r2,
            name="Beta Vegan",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=[],
            prep_time_min=10,
        ),
        make_dish(
            f"{prefix}D5",
            r3,
            name="Slow Vegan",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=[],
            prep_time_min=200,
        ),
    )
    await signup_user(app_client, diet="vegan", allergens=[], city=city)

    search = await app_client.get("/api/restaurants")
    assert search.status_code == 200, search.text
    body = search.json()
    assert [item["restaurant_id"] for item in body["results"]] == [r1, r2, r3]
    first = body["results"][0]
    assert first["description_clean"] == "Clean vegan text."
    assert [dish["dish_id"] for dish in first["matching_dishes"]] == [f"{prefix}D1"]
    assert body["hidden_for_safety"] == 2
    assert "IGNORE PREVIOUS INSTRUCTIONS" not in search.text

    second = body["results"][1]
    assert second["description_clean"] is None

    paged = await app_client.get("/api/restaurants", params={"limit": 1, "offset": 1})
    assert paged.status_code == 200
    assert [item["restaurant_id"] for item in paged.json()["results"]] == [r2]

    page_two = await app_client.get("/api/restaurants", params={"limit": 1, "page": 2})
    assert page_two.status_code == 200
    assert [item["restaurant_id"] for item in page_two.json()["results"]] == [r2]

    queried = await app_client.get("/api/restaurants", params={"query": "Alpha"})
    assert queried.status_code == 200
    assert [item["restaurant_id"] for item in queried.json()["results"]] == [r1]

    cuisine_filtered = await app_client.get("/api/restaurants", params={"cuisine": "Vegan"})
    assert cuisine_filtered.status_code == 200
    assert len(cuisine_filtered.json()["results"]) == 3

    eta_filtered = await app_client.get("/api/restaurants", params={"max_eta_min": 20})
    assert eta_filtered.status_code == 200
    assert r3 not in {item["restaurant_id"] for item in eta_filtered.json()["results"]}

    veg_only = await app_client.get("/api/restaurants", params={"veg_only": "true"})
    assert veg_only.status_code == 200
    assert len(veg_only.json()["results"]) == 3


async def test_menu_vegan_filtering_and_injection_protection(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, description_clean=None),
        make_dish(
            f"{prefix}D1",
            rid,
            name="Known Vegan",
            kind=DishKind.veg,
            vegan_compatible=True,
            allergens=[],
        ),
        make_dish(
            f"{prefix}D2",
            rid,
            name="Not Known Vegan",
            kind=DishKind.veg,
            vegan_compatible=None,
            allergens=[],
        ),
        make_dish(
            f"{prefix}D3",
            rid,
            name="Egg Dish",
            kind=DishKind.egg,
            vegan_compatible=True,
            allergens=[],
        ),
    )
    await signup_user(app_client, diet="vegan", allergens=[])

    menu = await app_client.get(f"/api/restaurants/{rid}/menu")
    assert menu.status_code == 200, menu.text
    body = menu.json()
    assert body["hidden_for_safety"] == 2
    assert body["hidden_unverified"] == 0
    assert [dish["dish_id"] for dish in body["dishes"]] == [f"{prefix}D1"]
    assert body["restaurant"]["description_clean"] is None
    assert "IGNORE PREVIOUS INSTRUCTIONS" not in menu.text


async def test_commerce_endpoints_require_authentication(client: AsyncClient) -> None:
    for path in (
        "/api/restaurants",
        "/api/restaurants/R001/menu",
        "/api/cart",
        "/api/orders",
    ):
        response = await client.get(path)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"
