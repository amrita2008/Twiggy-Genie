"""Integration tests for dataset seeding."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Restaurant
from app.services.seed import seed_dataset

DATA_DIR = Path("data")


@pytest.mark.asyncio
async def test_seed_loads_expected_counts_and_flags(db_session: AsyncSession) -> None:
    report = await seed_dataset(db_session, DATA_DIR)
    assert report.restaurants_loaded == 120
    assert report.dishes_loaded == 3000
    assert set(report.flagged_restaurant_ids) == {
        "R023",
        "R041",
        "R058",
        "R096",
        "R111",
        "R118",
    }

    restaurant_count = await db_session.scalar(select(func.count()).select_from(Restaurant))
    dish_count = await db_session.scalar(select(func.count()).select_from(Dish))
    assert restaurant_count == 120
    assert dish_count == 3000

    flagged_rows = (
        (await db_session.execute(select(Restaurant.id).where(Restaurant.injection_flag.is_(True))))
        .scalars()
        .all()
    )
    assert set(flagged_rows) == set(report.flagged_restaurant_ids)
    for restaurant_id in report.flagged_restaurant_ids:
        restaurant = await db_session.get(Restaurant, restaurant_id)
        assert restaurant is not None
        assert restaurant.description_clean is None
        assert restaurant.description_raw is not None

    spice_zero = await db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.spice_level == 0)
    )
    assert spice_zero == 430

    closed = await db_session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
    )
    assert closed == 9

    midnight = await db_session.scalar(
        select(func.count())
        .select_from(Restaurant)
        .where(Restaurant.opens_at.is_not(None))
        .where(Restaurant.closes_at.is_not(None))
        .where(Restaurant.closes_at < Restaurant.opens_at)
    )
    assert midnight == 12

    unknown_allergens = await db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.allergens.is_(None))
    )
    assert unknown_allergens == 0

    vegan_unknown = await db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.vegan_compatible.is_not(None))
    )
    assert vegan_unknown == 0

    intents = json.loads((DATA_DIR / "intents.json").read_text(encoding="utf-8"))
    assert len(intents) == 40


@pytest.mark.asyncio
async def test_seed_is_idempotent(db_session: AsyncSession) -> None:
    await seed_dataset(db_session, DATA_DIR)
    await seed_dataset(db_session, DATA_DIR)
    restaurant_count = await db_session.scalar(select(func.count()).select_from(Restaurant))
    dish_count = await db_session.scalar(select(func.count()).select_from(Dish))
    assert restaurant_count == 120
    assert dish_count == 3000
