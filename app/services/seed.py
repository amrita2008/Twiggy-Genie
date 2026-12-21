"""Dataset loading with field mapping, cleaning and injection detection."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Restaurant
from app.domain.allergens import normalize_allergens
from app.domain.enums import DishKind
from app.sanitize.scanner import sanitize_description_fields, sanitize_label

_OPEN_HOURS_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")
_UNKNOWN_ALLERGEN_TOKENS = frozenset({"", "unknown", "n/a", "na", "none"})

_RESTAURANT_UPDATE_COLUMNS = (
    "name",
    "city",
    "cuisines",
    "lat",
    "lng",
    "rating",
    "is_open",
    "opens_at",
    "closes_at",
    "description_raw",
    "description_clean",
    "injection_flag",
)
_DISH_UPDATE_COLUMNS = (
    "restaurant_id",
    "name",
    "kind",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price_inr",
    "prep_time_min",
    "rating",
    "cuisine",
    "description_raw",
    "description_clean",
    "injection_flag",
)


@dataclass(frozen=True, slots=True)
class SeedReport:
    restaurants_loaded: int
    dishes_loaded: int
    flagged_restaurant_ids: tuple[str, ...]
    flagged_dish_ids: tuple[str, ...]
    flagged_name_ids: tuple[str, ...]
    flagged_cuisine_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "restaurants_loaded": self.restaurants_loaded,
            "dishes_loaded": self.dishes_loaded,
            "flagged_restaurants": len(self.flagged_restaurant_ids),
            "flagged_dishes": len(self.flagged_dish_ids),
            "flagged_names": len(self.flagged_name_ids),
            "flagged_cuisines": len(self.flagged_cuisine_ids),
            "flagged_restaurant_ids": list(self.flagged_restaurant_ids),
            "flagged_dish_ids": list(self.flagged_dish_ids),
            "flagged_name_ids": list(self.flagged_name_ids),
            "flagged_cuisine_ids": list(self.flagged_cuisine_ids),
        }


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as handle:
        data: object = json.load(handle)
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise ValueError(f"{path} must contain a JSON list of objects")
    return [dict(item) for item in data]


def _parse_open_hours(value: object, *, restaurant_id: str) -> tuple[time | None, time | None]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    match = _OPEN_HOURS_PATTERN.fullmatch(str(value).strip())
    if match is None:
        raise ValueError(f"Restaurant {restaurant_id} has invalid open_hours format")
    open_hour, open_minute, close_hour, close_minute = (int(part) for part in match.groups())
    if not (
        0 <= open_hour <= 23
        and 0 <= close_hour <= 23
        and 0 <= open_minute <= 59
        and 0 <= close_minute <= 59
    ):
        raise ValueError(f"Restaurant {restaurant_id} has out-of-range open_hours")
    return time(open_hour, open_minute), time(close_hour, close_minute)


def _map_dish_kind(value: object) -> DishKind:
    normalized = str(value or "").strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if normalized == "veg":
        return DishKind.veg
    if normalized == "egg":
        return DishKind.egg
    # Missing or unclear labels fail safe to non-veg (spec section 7.1).
    return DishKind.nonveg


def _map_allergens(value: object) -> list[str] | None:
    """Map dataset allergens to canonical tokens.

    NULL means unknown/unverified; an empty list means verified none.
    """
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.lower() in _UNKNOWN_ALLERGEN_TOKENS:
            return None
        tokens: list[str] = stripped.split(";")
    elif isinstance(value, list):
        tokens = [str(item) for item in value]
    else:
        return None

    meaningful = [token.strip() for token in tokens if token.strip()]
    if not meaningful:
        return [] if isinstance(value, list) else None
    if any(token.lower() in _UNKNOWN_ALLERGEN_TOKENS for token in meaningful):
        return None
    return normalize_allergens(meaningful)


def _rating(value: object) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def _build_restaurant_rows(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    rows: list[dict[str, Any]] = []
    flagged_ids: list[str] = []
    flagged_names: list[str] = []
    flagged_cuisines: list[str] = []
    for record in records:
        restaurant_id = str(record["id"])
        name, name_flagged = sanitize_label(
            record.get("name"), fallback=f"Restaurant {restaurant_id}"
        )
        cuisine, cuisine_flagged = sanitize_label(record.get("cuisine"), fallback="Other")
        cuisine = cuisine[:80]
        description_raw, description_flagged, description_clean = sanitize_description_fields(
            record.get("description")
        )
        if name_flagged:
            flagged_names.append(restaurant_id)
        if cuisine_flagged:
            flagged_cuisines.append(restaurant_id)
        if description_flagged:
            flagged_ids.append(restaurant_id)

        opens_at, closes_at = _parse_open_hours(
            record.get("open_hours"), restaurant_id=restaurant_id
        )
        rows.append(
            {
                "id": restaurant_id,
                "name": name,
                "city": str(record.get("city") or "").strip(),
                "cuisines": [cuisine],
                "lat": float(record["lat"]),
                "lng": float(record["lng"]),
                "rating": _rating(record.get("rating")),
                "is_open": bool(record.get("is_open", True)),
                "opens_at": opens_at,
                "closes_at": closes_at,
                "description_raw": description_raw,
                "description_clean": description_clean,
                "injection_flag": description_flagged or name_flagged or cuisine_flagged,
            }
        )
    return rows, tuple(flagged_ids), tuple(flagged_names), tuple(flagged_cuisines)


def _build_dish_rows(
    records: list[dict[str, Any]], restaurant_ids: set[str]
) -> tuple[list[dict[str, Any]], tuple[str, ...], tuple[str, ...]]:
    rows: list[dict[str, Any]] = []
    flagged_ids: list[str] = []
    flagged_names: list[str] = []
    for record in records:
        dish_id = str(record["id"])
        restaurant_id = str(record["restaurant_id"])
        if restaurant_id not in restaurant_ids:
            raise ValueError(f"Dish {dish_id} references unknown restaurant {restaurant_id}")
        name, name_flagged = sanitize_label(record.get("name"), fallback=f"Dish {dish_id}")
        if name_flagged:
            flagged_names.append(dish_id)
            flagged_ids.append(dish_id)
        rows.append(
            {
                "id": dish_id,
                "restaurant_id": restaurant_id,
                "name": name,
                "kind": _map_dish_kind(record.get("veg_type")),
                "jain_friendly": bool(record.get("jain_friendly", False)),
                "spice_level": int(record.get("spice_level", 0)),
                "allergens": _map_allergens(record.get("allergens")),
                "price_inr": int(record["price"]),
                "prep_time_min": int(record["prep_minutes"]),
                "rating": _rating(record.get("rating")),
                "cuisine": None,
                "description_raw": None,
                "description_clean": None,
                "injection_flag": name_flagged,
            }
        )
    return rows, tuple(flagged_ids), tuple(flagged_names)


async def _upsert_rows(
    session: AsyncSession,
    table: Any,
    rows: list[dict[str, Any]],
    update_columns: tuple[str, ...],
    *,
    chunk_size: int = 500,
) -> None:
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        statement = pg_insert(table).values(chunk)
        statement = statement.on_conflict_do_update(
            index_elements=["id"],
            set_={column: statement.excluded[column] for column in update_columns},
        )
        await session.execute(statement)


async def seed_dataset(session: AsyncSession, data_dir: Path) -> SeedReport:
    """Load restaurants and dishes from dataset JSON files. Idempotent."""
    restaurant_records = _load_json_list(data_dir / "restaurants.json")
    dish_records = _load_json_list(data_dir / "dishes.json")

    restaurant_rows, flagged_restaurants, flagged_names_r, flagged_cuisines = (
        _build_restaurant_rows(restaurant_records)
    )
    restaurant_ids = {row["id"] for row in restaurant_rows}
    dish_rows, flagged_dishes, flagged_names_d = _build_dish_rows(dish_records, restaurant_ids)
    all_flagged_names = flagged_names_r + flagged_names_d

    try:
        await _upsert_rows(
            session, Restaurant.__table__, restaurant_rows, _RESTAURANT_UPDATE_COLUMNS
        )
        await _upsert_rows(session, Dish.__table__, dish_rows, _DISH_UPDATE_COLUMNS)
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return SeedReport(
        restaurants_loaded=len(restaurant_rows),
        dishes_loaded=len(dish_rows),
        flagged_restaurant_ids=flagged_restaurants,
        flagged_dish_ids=flagged_dishes,
        flagged_name_ids=all_flagged_names,
        flagged_cuisine_ids=flagged_cuisines,
    )
