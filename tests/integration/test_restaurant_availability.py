"""Tests for restaurant availability metadata and closed-hours handling."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Profile, Restaurant, User
from app.domain.enums import Diet, DishKind
from app.services.restaurants import search_restaurants
from tests.integration.commerce_support import (
    insert_rows,
    make_dish,
    make_restaurant,
    phase2_cleanup,  # noqa: F401
    signup_user,
    unique_prefix,
)

pytestmark = pytest.mark.asyncio


async def _seed_profile(session: AsyncSession, city: str) -> Profile:
    user = User(
        id=uuid.uuid4(),
        email=f"p2-avail-{uuid.uuid4().hex}@example.com",
        password_hash="not-a-real-hash",
    )
    profile = Profile(
        user_id=user.id,
        address=None,
        city=city,
        lat=12.96801,
        lng=77.5871,
        diet=Diet.veg,
        allergens=[],
        default_budget_inr=500,
    )
    session.add(user)
    await session.flush()
    session.add(profile)
    await session.flush()
    return profile


def _restaurant(rid: str, city: str, **kwargs: object) -> Restaurant:
    return Restaurant(
        id=rid,
        name=f"Kitchen {rid}",
        city=city,
        cuisines=["North Indian"],
        lat=12.96801,
        lng=77.5871,
        rating=None,
        description_raw=None,
        description_clean=None,
        injection_flag=False,
        **kwargs,
    )


def _dish(did: str, rid: str) -> Dish:
    return Dish(
        id=did,
        restaurant_id=rid,
        name=f"Dish {did}",
        kind=DishKind.veg,
        jain_friendly=False,
        vegan_compatible=True,
        spice_level=1,
        allergens=[],
        price_inr=150,
        prep_time_min=10,
        rating=None,
        cuisine=None,
        description_raw=None,
        description_clean=None,
        injection_flag=False,
    )


async def test_closed_city_all_closed_and_no_restaurants_are_distinct(
    db_session: AsyncSession,
) -> None:
    city = f"AvailCity {uuid.uuid4().hex[:8]}"
    profile = await _seed_profile(db_session, city)

    empty = await search_restaurants(
        db_session,
        profile,
        now=datetime(2026, 1, 1, 6, 0, tzinfo=UTC),
    )
    assert empty["results"] == []
    assert empty["availability"]["city_restaurant_count"] == 0
    assert empty["availability"]["all_matching_closed"] is False

    rid = f"P2A{uuid.uuid4().hex[:8]}"
    db_session.add(
        _restaurant(
            rid,
            city,
            is_open=True,
            opens_at=time(10, 0),
            closes_at=time(23, 0),
        )
    )
    await db_session.flush()
    db_session.add(_dish(f"{rid}D1", rid))
    await db_session.flush()

    # 23:30 IST: the only matching restaurant is closed for the day.
    closed = await search_restaurants(
        db_session,
        profile,
        now=datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
    )
    assert closed["results"] == []
    assert closed["availability"] == {
        "city_restaurant_count": 1,
        "matching_restaurant_count": 1,
        "open_matching_count": 0,
        "closed_matching_count": 1,
        "all_matching_closed": True,
        "next_opening_at": "2026-01-02T10:00:00+05:30",
    }

    # Including closed restaurants keeps the existing browse option.
    included = await search_restaurants(
        db_session,
        profile,
        include_closed=True,
        now=datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
    )
    assert [item["restaurant_id"] for item in included["results"]] == [rid]
    assert included["results"][0]["is_open"] is False

    # During open hours, filters that match nothing are not reported as closed.
    open_now = await search_restaurants(
        db_session,
        profile,
        now=datetime(2026, 1, 1, 6, 0, tzinfo=UTC),
    )
    assert [item["restaurant_id"] for item in open_now["results"]] == [rid]
    no_match = await search_restaurants(
        db_session,
        profile,
        query="does-not-exist",
        now=datetime(2026, 1, 1, 6, 0, tzinfo=UTC),
    )
    assert no_match["results"] == []
    assert no_match["availability"]["city_restaurant_count"] == 1
    assert no_match["availability"]["matching_restaurant_count"] == 0
    assert no_match["availability"]["all_matching_closed"] is False


async def test_overnight_hours_open_and_next_opening(db_session: AsyncSession) -> None:
    city = f"NightCity {uuid.uuid4().hex[:8]}"
    profile = await _seed_profile(db_session, city)
    rid = f"P2N{uuid.uuid4().hex[:8]}"
    db_session.add(
        _restaurant(
            rid,
            city,
            is_open=True,
            opens_at=time(18, 0),
            closes_at=time(2, 0),
        )
    )
    await db_session.flush()
    db_session.add(_dish(f"{rid}D1", rid))
    await db_session.flush()

    # 01:00 IST: inside the overnight window.
    open_late = await search_restaurants(
        db_session,
        profile,
        now=datetime(2026, 1, 1, 19, 30, tzinfo=UTC),
    )
    assert [item["restaurant_id"] for item in open_late["results"]] == [rid]
    assert open_late["availability"]["all_matching_closed"] is False
    assert open_late["availability"]["next_opening_at"] is None

    # 03:00 IST: after closing, opens again today at 18:00 IST.
    closed_after = await search_restaurants(
        db_session,
        profile,
        now=datetime(2026, 1, 1, 21, 30, tzinfo=UTC),
    )
    assert closed_after["results"] == []
    assert closed_after["availability"]["all_matching_closed"] is True
    assert closed_after["availability"]["next_opening_at"] == "2026-01-02T18:00:00+05:30"

    # 17:00 IST: before opening, opens today at 18:00 IST.
    closed_before = await search_restaurants(
        db_session,
        profile,
        now=datetime(2026, 1, 1, 11, 30, tzinfo=UTC),
    )
    assert closed_before["availability"]["next_opening_at"] == "2026-01-01T18:00:00+05:30"


async def test_disabled_restaurant_does_not_fabricate_next_opening(
    db_session: AsyncSession,
) -> None:
    city = f"DisabledCity {uuid.uuid4().hex[:8]}"
    profile = await _seed_profile(db_session, city)
    rid = f"P2X{uuid.uuid4().hex[:8]}"
    db_session.add(
        _restaurant(
            rid,
            city,
            is_open=False,
            opens_at=time(10, 0),
            closes_at=time(23, 0),
        )
    )
    await db_session.flush()
    db_session.add(_dish(f"{rid}D1", rid))
    await db_session.flush()

    result = await search_restaurants(
        db_session, profile, now=datetime(2026, 1, 1, 6, 0, tzinfo=UTC)
    )
    assert result["results"] == []
    assert result["availability"]["all_matching_closed"] is True
    assert result["availability"]["next_opening_at"] is None


async def test_api_exposes_availability_and_include_closed(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    city = f"ApiAvailCity {prefix}"
    rid = f"{prefix}R1"
    await insert_rows(
        postgres_url,
        make_restaurant(
            rid,
            name="Disabled API Kitchen",
            city=city,
            is_open=False,
            opens_at=time(10, 0),
            closes_at=time(23, 0),
        ),
        make_dish(f"{prefix}D1", rid, allergens=[]),
    )
    await signup_user(app_client, diet="veg", allergens=[], city=city)

    response = await app_client.get("/api/restaurants")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["results"] == []
    assert body["availability"]["city_restaurant_count"] == 1
    assert body["availability"]["all_matching_closed"] is True
    assert body["availability"]["next_opening_at"] is None

    included = await app_client.get("/api/restaurants", params={"include_closed": "true"})
    assert included.status_code == 200
    assert [item["restaurant_id"] for item in included.json()["results"]] == [rid]
