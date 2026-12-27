"""Restaurant search and menu services with diet and allergen safety."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Profile, Restaurant
from app.domain.cities import city_centroid
from app.domain.enums import DishKind
from app.rules.allergen import allergen_allowed, allergen_info
from app.rules.diet import diet_allows_kind
from app.rules.eta import eta_minutes, median_prep_minutes
from app.rules.hours import is_restaurant_open, next_opening_for_restaurant
from app.services import errors
from app.services.locations import distance_to_restaurant


def _dish_safety(dish: Dish, profile: Profile) -> tuple[bool, bool, str | None]:
    """Return (allowed, unverified_hidden, reason)."""
    if not diet_allows_kind(
        profile.diet,
        dish.kind,
        jain_friendly=dish.jain_friendly,
        vegan_compatible=dish.vegan_compatible,
    ):
        return False, False, "DIET_CONFLICT"
    allowed, reason = allergen_allowed(dish.allergens, profile.allergens)
    if not allowed:
        return False, reason == "ALLERGEN_DATA_UNVERIFIED", reason
    return True, False, None


def _dish_payload(dish: Dish, *, include_safe_for_you: bool = False) -> dict[str, Any]:
    info = allergen_info(dish.allergens)
    payload: dict[str, Any] = {
        "dish_id": dish.id,
        "name": dish.name,
        "price_inr": dish.price_inr,
        "spice_level": dish.spice_level,
        "kind": dish.kind.value,
        "jain_friendly": dish.jain_friendly,
        "prep_time_min": dish.prep_time_min,
        "allergen_info": info,
        "allergens": list(dish.allergens) if dish.allergens is not None else None,
        "vegan_compatible": dish.vegan_compatible,
        "description_clean": dish.description_clean,
    }
    if include_safe_for_you:
        payload["safe_for_you"] = True
    return payload


def _rating_value(value: Any) -> float | None:
    return float(value) if value is not None else None


def _dish_sort_key(dish: Dish) -> tuple[float, int, str]:
    rating = float(dish.rating) if dish.rating is not None else 0.0
    return (-rating, dish.price_inr, dish.id)


async def search_restaurants(
    session: AsyncSession,
    profile: Profile,
    *,
    query: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price_inr: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    include_closed: bool = False,
    limit: int = 10,
    offset: int = 0,
    city: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Search restaurants with automatic profile diet and allergen filtering."""
    if not 1 <= limit <= 25:
        raise errors.invalid_input("limit must be between 1 and 25")
    if offset < 0:
        raise errors.invalid_input("offset must not be negative")
    if min_spice is not None and max_spice is not None and min_spice > max_spice:
        raise errors.invalid_input("min_spice must not exceed max_spice")

    query_text = query.strip().casefold() if query else ""
    cuisine_filter = cuisine.strip().casefold() if cuisine else ""
    if city is not None:
        if city_centroid(city) is None:
            raise errors.invalid_input("Unsupported city")
        city_filter = city.strip().casefold()
    else:
        city_filter = profile.city.strip().casefold()

    restaurants = (
        await session.scalars(
            select(Restaurant)
            .where(func.lower(Restaurant.city) == city_filter)
            .order_by(Restaurant.id)
        )
    ).all()
    restaurant_ids = [restaurant.id for restaurant in restaurants]
    dishes_by_restaurant: dict[str, list[Dish]] = {rid: [] for rid in restaurant_ids}
    if restaurant_ids:
        all_dishes = (
            await session.scalars(
                select(Dish).where(Dish.restaurant_id.in_(restaurant_ids)).order_by(Dish.id)
            )
        ).all()
        for dish in all_dishes:
            dishes_by_restaurant[dish.restaurant_id].append(dish)

    hidden_for_safety = 0
    hidden_unverified = 0
    matched: list[tuple[tuple[float, int, str], dict[str, Any], bool, Restaurant]] = []

    for restaurant in restaurants:
        if cuisine_filter and not any(
            item.strip().casefold() == cuisine_filter for item in restaurant.cuisines
        ):
            continue
        rating = _rating_value(restaurant.rating)
        if min_rating is not None and (rating is None or rating < min_rating):
            continue
        open_now = is_restaurant_open(restaurant, now=now)

        restaurant_dishes = dishes_by_restaurant.get(restaurant.id, [])
        distance_km = distance_to_restaurant(profile, restaurant.lat, restaurant.lng)
        restaurant_eta = eta_minutes(
            median_prep_minutes(dish.prep_time_min for dish in restaurant_dishes),
            distance_km,
        )
        if max_eta_min is not None and restaurant_eta > max_eta_min:
            continue

        restaurant_matches_query = bool(query_text) and (
            query_text in restaurant.name.casefold()
            or any(query_text in item.casefold() for item in restaurant.cuisines)
        )
        matching_dishes: list[Dish] = []
        for dish in restaurant_dishes:
            if (
                query_text
                and not restaurant_matches_query
                and query_text not in dish.name.casefold()
            ):
                continue
            if veg_only and dish.kind is not DishKind.veg:
                continue
            if max_price_inr is not None and dish.price_inr > max_price_inr:
                continue
            if min_spice is not None and dish.spice_level < min_spice:
                continue
            if max_spice is not None and dish.spice_level > max_spice:
                continue

            safe, unverified_hidden, _reason = _dish_safety(dish, profile)
            if not safe:
                hidden_for_safety += 1
                if unverified_hidden:
                    hidden_unverified += 1
                continue
            matching_dishes.append(dish)

        if not matching_dishes:
            continue

        matching_dishes.sort(key=_dish_sort_key)
        result = {
            "restaurant_id": restaurant.id,
            "name": restaurant.name,
            "cuisines": list(restaurant.cuisines),
            "rating": rating,
            "is_open": open_now,
            "distance_km": round(distance_km, 2),
            "eta_min": restaurant_eta,
            "description_clean": restaurant.description_clean,
            "matching_dishes": [_dish_payload(dish) for dish in matching_dishes[:3]],
        }
        sort_key = (-(rating if rating is not None else 0.0), restaurant_eta, restaurant.id)
        matched.append((sort_key, result, open_now, restaurant))

    matched.sort(key=lambda item: item[0])
    matching_count = len(matched)
    open_matching_count = sum(1 for item in matched if item[2])
    closed_matching_count = matching_count - open_matching_count
    all_matching_closed = matching_count > 0 and open_matching_count == 0

    next_openings = [
        opening
        for _sort_key, _result, is_open, restaurant in matched
        if not is_open
        and (opening := next_opening_for_restaurant(restaurant, now=now)) is not None
    ]
    next_opening = min(next_openings) if next_openings else None

    visible = [
        result
        for _sort_key, result, is_open, _restaurant in matched
        if include_closed or is_open
    ]
    results = visible[offset : offset + limit]
    return {
        "results": results,
        "hidden_for_safety": hidden_for_safety,
        "hidden_unverified": hidden_unverified,
        "applied_profile": {
            "diet": profile.diet.value,
            "allergens": list(profile.allergens),
        },
        "availability": {
            "city_restaurant_count": len(restaurants),
            "matching_restaurant_count": matching_count,
            "open_matching_count": open_matching_count,
            "closed_matching_count": closed_matching_count,
            "all_matching_closed": all_matching_closed,
            "next_opening_at": next_opening.isoformat() if next_opening is not None else None,
        },
    }


async def get_menu(
    session: AsyncSession,
    profile: Profile,
    restaurant_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a restaurant menu with only dishes safe for the profile."""
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise errors.not_found("Restaurant not found")

    dishes = (
        await session.scalars(
            select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
        )
    ).all()
    distance_km = distance_to_restaurant(profile, restaurant.lat, restaurant.lng)
    eta = eta_minutes(median_prep_minutes(dish.prep_time_min for dish in dishes), distance_km)
    safe_dishes: list[dict[str, Any]] = []
    hidden_for_safety = 0
    hidden_unverified = 0
    for dish in dishes:
        safe, unverified_hidden, _reason = _dish_safety(dish, profile)
        if not safe:
            hidden_for_safety += 1
            if unverified_hidden:
                hidden_unverified += 1
            continue
        safe_dishes.append(_dish_payload(dish, include_safe_for_you=True))

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "is_open": is_restaurant_open(restaurant, now=now),
            "eta_min": eta,
            "description_clean": restaurant.description_clean,
        },
        "dishes": safe_dishes,
        "hidden_for_safety": hidden_for_safety,
        "hidden_unverified": hidden_unverified,
    }
