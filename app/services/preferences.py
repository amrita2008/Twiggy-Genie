"""Preference aggregation from user's order history."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Order, OrderItem, Restaurant


async def get_preferences(
    session: AsyncSession,
    user_id: Any,
    *,
    top_n: int = 10,
    since_days: int | None = None,
) -> dict[str, Any]:
    """Aggregate frequently ordered dishes and restaurants from past orders.

    Returns a dict with:
      - "top_dishes": list of {dish_id, name, order_count, last_ordered_at}
      - "top_restaurants": list of {restaurant_id, name, order_count}
      - "total_orders": number of eligible orders in the window
    """
    since = None
    if since_days is not None:
        since = datetime.now(UTC) - timedelta(days=since_days)

    stmt = (
        select(
            Dish.id.label("dish_id"),
            Dish.name.label("dish_name"),
            Restaurant.id.label("restaurant_id"),
            Restaurant.name.label("restaurant_name"),
            func.count(Order.id).label("order_count"),
            func.max(Order.placed_at).label("last_ordered_at"),
        )
        .select_from(Dish)
        .join(OrderItem, OrderItem.dish_id == Dish.id)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Order.user_id == user_id)
        .where(Order.cancelled_at.is_(None))
    )

    if since is not None:
        stmt = stmt.where(Order.placed_at >= since)

    stmt = stmt.group_by(Dish.id, Restaurant.id).order_by(func.count(Order.id).desc())

    rows = (await session.execute(stmt.limit(top_n * 2))).all()

    dish_map: dict[str, dict[str, Any]] = {}
    restaurant_map: dict[str, dict[str, Any]] = {}

    for row in rows:
        dish_id = str(row.dish_id)
        dish_name = str(row.dish_name) if row.dish_name else None
        restaurant_id = str(row.restaurant_id)
        restaurant_name = str(row.restaurant_name) if row.restaurant_name else None
        count = int(row.order_count) if row.order_count else 0
        last = row.last_ordered_at

        if dish_id not in dish_map or count > dish_map[dish_id].get("order_count", 0):
            entry = {
                "dish_id": dish_id,
                "name": dish_name,
                "order_count": count,
            }
            if last is not None:
                entry["last_ordered_at"] = last.isoformat()
            dish_map[dish_id] = entry

        if restaurant_id not in restaurant_map or count > restaurant_map[restaurant_id].get(
            "order_count", 0
        ):
            restaurant_map[restaurant_id] = {
                "restaurant_id": restaurant_id,
                "name": restaurant_name,
                "order_count": count,
            }

    top_dishes = sorted(dish_map.values(), key=lambda x: -x["order_count"])[:top_n]
    top_restaurants = sorted(restaurant_map.values(), key=lambda x: -x["order_count"])[:top_n]

    return {
        "top_dishes": top_dishes,
        "top_restaurants": top_restaurants,
        "total_orders": len(rows),
    }


async def get_user_preference_summary(
    session: AsyncSession,
    user_id: Any,
    since_days: int | None = None,
) -> dict[str, Any]:
    """Return a short structured summary for injection into the model prompt.

    Includes only dish names and restaurant names with counts — no raw
    IDs or DB metadata — so the model can resolve them through normal
    tools and rules.
    """
    prefs = await get_preferences(session, user_id, top_n=5, since_days=since_days)

    dish_summary = []
    for d in prefs.get("top_dishes", [])[:5]:
        name = d.get("name")
        if name:
            dish_summary.append(f"{d.get('order_count', 0)} x {name}")

    rest_summary = []
    for r in prefs.get("top_restaurants", [])[:3]:
        name = r.get("name")
        if name:
            count = r.get("order_count", 0)
            rest_summary.append(f"from {name} ({count} orders)")

    return {
        "dish_summary": "; ".join(dish_summary) if dish_summary else "no order history",
        "restaurant_summary": "; ".join(rest_summary) if rest_summary else "no restaurant history",
        "total_orders": prefs.get("total_orders", 0),
    }
