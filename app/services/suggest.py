"""Time-of-day and weather-based dish suggestions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import Dish, Restaurant

logger = structlog.get_logger(__name__)

# Asia/Kolkata timezone offset (UTC+5:30)
KOLKATA_OFFSET = 5 * 60 * 60 + 30 * 60


def get_kolkata_time() -> datetime:
    """Return current time in Asia/Kolkata."""
    return datetime.now(UTC).astimezone(timezone(timedelta(seconds=KOLKATA_OFFSET)))


def time_of_day_period(now: datetime | None = None) -> str:
    """Determine time-of-day period for suggestions."""
    if now is None:
        now = get_kolkata_time()
    hour = now.hour
    if 6 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 15:
        return "lunch"
    if 15 <= hour < 18:
        return "evening_snack"
    if 18 <= hour < 22:
        return "dinner"
    return "late_night"


PERIOD_LABELS = {
    "breakfast": "Breakfast",
    "lunch": "Lunch",
    "evening_snack": "Evening snacks",
    "dinner": "Dinner",
    "late_night": "Late night food",
}

# Weather conditions: clear, cloudy, rain, hot, cold
WEATHER_SUGGESTIONS = {
    "rain": "warm snacks and comforting food",
    "hot": "lighter meals and refreshing options",
    "cold": "warm soups and hearty meals",
    "clear": "any available option",
    "cloudy": "comfort food options",
}


async def fetch_weather(settings: Settings) -> dict[str, Any] | None:
    """Fetch weather from a free API. Returns None on failure."""
    import httpx

    url = getattr(settings, "weather_api_url", None) or "https://wttr.in/?format=j1"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
            # wttr.in format
            if isinstance(data, dict):
                current = (
                    data.get("current_condition", [{}])[0] if "current_condition" in data else data
                )
                if isinstance(current, list):
                    current = current[0] if current else {}
                temp = current.get("temp_C", "")
                weather_desc = (
                    current.get("weatherDesc", [{}])[0].get("value", "")
                    if isinstance(current.get("weatherDesc"), list)
                    else current.get("weatherDesc", "")
                )
                return {"temp": temp, "description": weather_desc}
            return None
    except Exception as exc:
        logger.warning("weather_fetch_failed", error_type=type(exc).__name__)
        return None


def weather_category(weather: dict[str, Any] | None) -> str:
    """Map weather data to a suggestion category."""
    if not weather:
        return "clear"
    desc = str(weather.get("description", "")).lower()
    temp = weather.get("temp")
    try:
        temp_int = int(temp) if temp else 0
    except (ValueError, TypeError):
        temp_int = 0
    if "rain" in desc or "drizzle" in desc:
        return "rain"
    if "snow" in desc or "cold" in desc:
        return "cold"
    if temp_int >= 30:
        return "hot"
    if temp_int <= 15:
        return "cold"
    return "clear"


async def get_suggestions(
    session: AsyncSession,
    settings: Settings,
    user_id: Any,
    *,
    diet: str | None = None,
    allergens: list[str] | None = None,
    budget_inr: int | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Return time-of-day and weather-aware dish suggestions.

    Uses actual dishes from the catalogue, respecting diet/allergen/budget.
    Never invents items or adds anything to cart.
    """
    period = time_of_day_period()
    weather = await fetch_weather(settings)
    weather_cat = weather_category(weather)

    # Build query for available dishes
    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.is_open.is_(True))
    )
    rows = (await session.execute(stmt.limit(200))).all()

    suggestions = []
    for dish, restaurant in rows:
        # Diet check
        if diet:
            from app.domain.enums import Diet
            from app.rules.diet import diet_allows_kind

            try:
                d = Diet(diet.lower())
            except ValueError:
                d = None
            if d is not None and not diet_allows_kind(
                d,
                dish.kind,
                jain_friendly=dish.jain_friendly,
                vegan_compatible=dish.vegan_compatible,
            ):
                continue
        # Allergen check
        if allergens and dish.allergens:
            from app.rules.allergen import allergen_allowed

            allowed, _ = allergen_allowed(dish.allergens, allergens)
            if not allowed:
                continue
        # Budget check
        if budget_inr is not None and dish.price_inr > budget_inr:
            continue

        suggestions.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "price_inr": dish.price_inr,
                "restaurant_id": restaurant.id,
                "restaurant_name": restaurant.name,
                "restaurant_open": restaurant.is_open,
                "spice_level": dish.spice_level,
                "kind": dish.kind.value if hasattr(dish.kind, "value") else str(dish.kind),
            }
        )

    # Sort by rating (if available) or just take first N
    suggestions = suggestions[:limit]

    return {
        "period": period,
        "period_label": PERIOD_LABELS.get(period, period),
        "weather_category": weather_cat,
        "weather_description": weather.get("description") if weather else None,
        "weather_suggestion": WEATHER_SUGGESTIONS.get(weather_cat, "any available option"),
        "suggestions": suggestions,
        "note": "These are suggestions only. You must explicitly choose and add items to cart.",
    }
