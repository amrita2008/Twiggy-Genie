"""Tool behaviour tests: search, menu and cart rules through MCP."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest

from app.domain.enums import DishKind
from tests.integration.commerce_support import (
    fetch_audit_rows,
    insert_rows,
    make_dish,
    make_restaurant,
    unique_prefix,
)
from tests.mcp.support import call_error, call_ok, create_token_user, mcp_client

pytestmark = pytest.mark.asyncio


async def test_search_filters_safety_ranking_and_hides_descriptions(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        city = f"TestCity {prefix}"
        rid = f"{prefix}R1"
        closed = f"{prefix}R2"
        d_safe = f"{prefix}D1"
        d_peanut = f"{prefix}D2"
        d_nonveg = f"{prefix}D3"
        d_unverified = f"{prefix}D4"
        d_closed = f"{prefix}D5"
        await insert_rows(
            env.postgres_url,
            make_restaurant(
                rid,
                name="Safe Kitchen",
                city=city,
                cuisines=["South Indian"],
                rating=Decimal("4.6"),
                description_clean="Clean restaurant text.",
            ),
            make_restaurant(
                closed,
                name="Closed Kitchen",
                city=city,
                is_open=False,
                rating=Decimal("4.9"),
            ),
            make_dish(
                d_safe,
                rid,
                name="Paneer Bowl",
                kind=DishKind.veg,
                jain_friendly=True,
                vegan_compatible=True,
                allergens=[],
                price_inr=180,
                spice_level=2,
                prep_time_min=10,
            ),
            make_dish(
                d_peanut,
                rid,
                name="Peanut Chaat",
                kind=DishKind.veg,
                allergens=["peanut"],
                price_inr=100,
                spice_level=3,
                prep_time_min=10,
            ),
            make_dish(
                d_nonveg,
                rid,
                name="Chicken Curry",
                kind=DishKind.nonveg,
                allergens=[],
                price_inr=150,
                spice_level=4,
                prep_time_min=10,
            ),
            make_dish(
                d_unverified,
                rid,
                name="Unknown Allergen Dish",
                kind=DishKind.veg,
                allergens=None,
                price_inr=120,
                spice_level=1,
                prep_time_min=10,
            ),
            make_dish(d_closed, closed, name="Closed Dish", allergens=[]),
        )
        token, _ = await create_token_user(env, diet="veg", allergens=["peanut"], city=city)
        async with mcp_client(env, token) as client:
            body = await call_ok(client, "search_restaurants")
            assert body["applied_profile"] == {"diet": "veg", "allergens": ["peanut"]}
            assert body["hidden_for_safety"] == 3
            assert body["hidden_unverified"] == 1
            results = [r for r in body["results"] if r["restaurant_id"] == rid]
            assert len(results) == 1
            result = results[0]
            assert result["name"] == "Safe Kitchen"
            assert result["cuisines"] == ["South Indian"]
            assert result["rating"] == 4.6
            assert result["is_open"] is True
            assert result["distance_km"] == 0.0
            assert result["eta_min"] == 13
            assert [d["dish_id"] for d in result["matching_dishes"]] == [d_safe]
            dish = result["matching_dishes"][0]
            assert dish["allergen_info"] == "verified"
            assert dish["allergens"] == []
            assert dish["vegan_compatible"] is True
            assert dish["jain_friendly"] is True
            assert dish.get("safe_for_you", True)
            serialized = json.dumps(body)
            assert "IGNORE PREVIOUS INSTRUCTIONS" not in serialized
            assert "Clean restaurant text" not in serialized
            assert "description" not in serialized
            assert closed not in {r["restaurant_id"] for r in body["results"]}

            spicy = await call_ok(client, "search_restaurants", {"min_spice": 3})
            assert spicy["results"] == []
            mild = await call_ok(client, "search_restaurants", {"max_spice": 1})
            assert mild["results"] == []
            cheap = await call_ok(client, "search_restaurants", {"max_price_inr": 150})
            assert cheap["results"] == []
            included = await call_ok(client, "search_restaurants", {"include_closed": True})
            assert closed in {r["restaurant_id"] for r in included["results"]}


async def test_search_vegan_requires_explicit_vegan_compatibility(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        city = f"TestCity {prefix}"
        rid = f"{prefix}R1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid, city=city),
            make_dish(
                f"{prefix}D1",
                rid,
                name="Verified Vegan",
                vegan_compatible=True,
                allergens=[],
            ),
            make_dish(
                f"{prefix}D2",
                rid,
                name="Not Vegan",
                vegan_compatible=False,
                allergens=[],
            ),
            make_dish(
                f"{prefix}D3",
                rid,
                name="Unknown Vegan",
                vegan_compatible=None,
                allergens=[],
            ),
        )
        token, _ = await create_token_user(env, diet="vegan", city=city)
        async with mcp_client(env, token) as client:
            body = await call_ok(client, "search_restaurants")
            result = next(r for r in body["results"] if r["restaurant_id"] == rid)
            assert [d["dish_id"] for d in result["matching_dishes"]] == [f"{prefix}D1"]
            assert result["matching_dishes"][0]["vegan_compatible"] is True
            assert body["hidden_for_safety"] == 2


async def test_get_menu_filters_unsafe_and_reports_unverified(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid, name="Menu Kitchen"),
            make_dish(f"{prefix}D1", rid, name="Safe Dal", allergens=[], prep_time_min=10),
            make_dish(
                f"{prefix}D2",
                rid,
                name="Dairy Curry",
                allergens=["dairy"],
                prep_time_min=20,
            ),
            make_dish(
                f"{prefix}D3",
                rid,
                name="Unknown Data Dish",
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
        token, user_id = await create_token_user(env, diet="veg", allergens=["dairy"])
        async with mcp_client(env, token) as client:
            body = await call_ok(client, "get_menu", {"restaurant_id": rid})
            assert body["restaurant"]["id"] == rid
            assert body["restaurant"]["is_open"] is True
            assert body["hidden_for_safety"] == 3
            assert body["hidden_unverified"] == 1
            assert [d["dish_id"] for d in body["dishes"]] == [f"{prefix}D1"]
            dish = body["dishes"][0]
            assert dish["safe_for_you"] is True
            assert dish["allergen_info"] == "verified"
            assert dish["allergens"] == []
            assert "vegan_compatible" not in dish
            text = json.dumps(body)
            assert "Dairy Curry" not in text
            assert "Unknown Data Dish" not in text
            assert "description" not in text
            assert "IGNORE PREVIOUS" not in text

            missing = await call_error(client, "get_menu", {"restaurant_id": "missing"})
            assert missing["code"] == "NOT_FOUND"

        rows = await fetch_audit_rows(env.postgres_url, user_id)
        assert any(
            row["tool"] == "get_menu" and row["outcome"] == "blocked:NOT_FOUND" for row in rows
        )


async def test_menu_unverified_allergen_shown_when_no_allergens_declared(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        rid = f"{prefix}R1"
        await insert_rows(
            env.postgres_url,
            make_restaurant(rid),
            make_dish(f"{prefix}D1", rid, name="Unknown Dish", allergens=None),
        )
        token, _ = await create_token_user(env, diet="veg", allergens=[])
        async with mcp_client(env, token) as client:
            body = await call_ok(client, "get_menu", {"restaurant_id": rid})
            assert body["hidden_for_safety"] == 0
            assert body["hidden_unverified"] == 0
            dish = body["dishes"][0]
            assert dish["allergen_info"] == "unverified"
            assert "allergens" not in dish


async def test_cart_add_view_price_protection_modes_and_replacement(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        r1 = f"{prefix}R1"
        r2 = f"{prefix}R2"
        d1 = f"{prefix}D1"
        d2 = f"{prefix}D2"
        d3 = f"{prefix}D3"
        await insert_rows(
            env.postgres_url,
            make_restaurant(r1, name="First Kitchen"),
            make_restaurant(r2, name="Second Kitchen"),
            make_dish(d1, r1, name="Dish One", allergens=[], price_inr=200),
            make_dish(d2, r1, name="Dish Two", allergens=[], price_inr=100),
            make_dish(d3, r2, name="Dish Three", allergens=[], price_inr=150),
        )
        token, _ = await create_token_user(env, diet="veg", budget=500)
        async with mcp_client(env, token) as client:
            empty = await call_ok(client, "view_cart")
            assert empty["restaurant"] is None
            assert empty["items"] == []
            assert empty["subtotal_inr"] == 0
            assert empty["delivery_address"] == "12 MG Road"

            added = await call_ok(
                client,
                "add_to_cart",
                {"dish_id": d1, "qty": 2, "price_inr": 1},
            )
            assert added["restaurant"] == {
                "id": r1,
                "name": "First Kitchen",
                "is_open": True,
            }
            assert added["items"] == [
                {
                    "dish_id": d1,
                    "name": "Dish One",
                    "qty": 2,
                    "unit_price_inr": 200,
                    "line_total_inr": 400,
                }
            ]
            assert added["subtotal_inr"] == 400
            assert added["over_budget"] is False
            assert added["high_value"] is False

            await call_ok(client, "add_to_cart", {"dish_id": d2, "qty": 1})
            updated = await call_ok(client, "view_cart")
            assert {item["dish_id"]: item["qty"] for item in updated["items"]} == {
                d1: 2,
                d2: 1,
            }
            assert updated["subtotal_inr"] == 500

            set_qty = await call_ok(client, "add_to_cart", {"dish_id": d1, "qty": 1, "mode": "set"})
            assert {item["dish_id"]: item["qty"] for item in set_qty["items"]} == {
                d1: 1,
                d2: 1,
            }

            removed = await call_ok(client, "add_to_cart", {"dish_id": d2, "qty": 0, "mode": "set"})
            assert [item["dish_id"] for item in removed["items"]] == [d1]

            mismatch = await call_error(client, "add_to_cart", {"dish_id": d3})
            assert mismatch["code"] == "CART_RESTAURANT_MISMATCH"

            replaced = await call_ok(
                client,
                "add_to_cart",
                {"dish_id": d3, "qty": 1, "replace_cart": True},
            )
            assert replaced["restaurant"]["id"] == r2
            assert [item["dish_id"] for item in replaced["items"]] == [d3]
            assert replaced["delivery_address"] == "12 MG Road"


async def test_cart_enforces_closed_diet_allergen_unverified_and_qty_bounds(
    mcp_factory: Any,
) -> None:
    async with mcp_factory() as env:
        prefix = unique_prefix()
        open_id = f"{prefix}RO"
        closed_id = f"{prefix}RC"
        vegan_id = f"{prefix}RV"
        await insert_rows(
            env.postgres_url,
            make_restaurant(open_id),
            make_restaurant(closed_id, is_open=False),
            make_restaurant(vegan_id),
            make_dish(
                f"{prefix}D1",
                open_id,
                name="Peanut Dish",
                allergens=["peanut"],
                price_inr=100,
            ),
            make_dish(
                f"{prefix}D2",
                open_id,
                name="Unknown Allergen",
                allergens=None,
                price_inr=100,
            ),
            make_dish(
                f"{prefix}D3",
                open_id,
                name="Chicken",
                kind=DishKind.nonveg,
                allergens=[],
                price_inr=100,
            ),
            make_dish(f"{prefix}D4", closed_id, name="Closed Dish", allergens=[]),
            make_dish(
                f"{prefix}D5",
                vegan_id,
                name="Unknown Vegan",
                vegan_compatible=None,
                allergens=[],
            ),
            make_dish(
                f"{prefix}D6",
                open_id,
                name="Safe Dish",
                allergens=[],
                price_inr=100,
            ),
        )
        token, user_id = await create_token_user(env, diet="veg", allergens=["peanut"])
        async with mcp_client(env, token) as client:
            conflict = await call_error(client, "add_to_cart", {"dish_id": f"{prefix}D1"})
            assert conflict["code"] == "ALLERGEN_CONFLICT"

            unverified = await call_error(client, "add_to_cart", {"dish_id": f"{prefix}D2"})
            assert unverified["code"] == "ALLERGEN_DATA_UNVERIFIED"

            diet = await call_error(client, "add_to_cart", {"dish_id": f"{prefix}D3"})
            assert diet["code"] == "DIET_CONFLICT"

            closed = await call_error(client, "add_to_cart", {"dish_id": f"{prefix}D4"})
            assert closed["code"] == "RESTAURANT_CLOSED"

            too_many = await call_error(
                client, "add_to_cart", {"dish_id": f"{prefix}D6", "qty": 21}
            )
            assert too_many["code"] == "INVALID_INPUT"

            missing = await call_error(client, "add_to_cart", {"dish_id": "missing"})
            assert missing["code"] == "NOT_FOUND"

        rows = await fetch_audit_rows(env.postgres_url, user_id)
        outcomes = {(row["tool"], row["outcome"]) for row in rows}
        assert ("add_to_cart", "blocked:ALLERGEN_CONFLICT") in outcomes
        assert ("add_to_cart", "blocked:ALLERGEN_DATA_UNVERIFIED") in outcomes
        assert ("add_to_cart", "blocked:DIET_CONFLICT") in outcomes
        assert ("add_to_cart", "blocked:RESTAURANT_CLOSED") in outcomes

        vegan_token, vegan_user = await create_token_user(env, diet="vegan")
        async with mcp_client(env, vegan_token) as vegan_client:
            vegan_unknown = await call_error(
                vegan_client, "add_to_cart", {"dish_id": f"{prefix}D5"}
            )
            assert vegan_unknown["code"] == "DIET_CONFLICT"
        vegan_rows = await fetch_audit_rows(env.postgres_url, vegan_user)
        assert any(
            row["outcome"] == "blocked:DIET_CONFLICT" and row["tool"] == "add_to_cart"
            for row in vegan_rows
        )
