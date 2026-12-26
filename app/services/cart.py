"""User-scoped cart operations with row locking and safety checks."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import Cart, CartItem, Dish, Profile, Restaurant
from app.errors import AppError
from app.rules.allergen import allergen_allowed
from app.rules.budget import (
    effective_budget,
    is_over_budget,
    requires_high_value_ack,
    valid_budget_limit,
)
from app.rules.diet import diet_allows_kind
from app.rules.eta import cart_eta_minutes
from app.rules.hours import is_restaurant_open
from app.services import audit, errors, profiles
from app.services.locations import delivery_address_for_profile, distance_to_restaurant


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _lock_or_create_cart(
    session: AsyncSession,
    user_id: uuid.UUID,
    now: datetime,
) -> Cart:
    statement = (
        pg_insert(cast(Any, Cart.__table__))
        .values(id=uuid.uuid4(), user_id=user_id, restaurant_id=None, updated_at=now)
        .on_conflict_do_nothing(index_elements=["user_id"])
    )
    await session.execute(statement)
    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
    if cart is None:
        raise RuntimeError("Cart row could not be created")
    return cart


async def _lock_existing_cart(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> Cart | None:
    return await session.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())


async def _cart_lines(
    session: AsyncSession,
    cart_id: uuid.UUID,
) -> list[tuple[CartItem, Dish]]:
    rows = (
        await session.execute(
            select(CartItem, Dish)
            .join(Dish, CartItem.dish_id == Dish.id)
            .where(CartItem.cart_id == cart_id)
            .order_by(CartItem.dish_id)
        )
    ).all()
    return [(item, dish) for item, dish in rows]


async def _build_cart_payload(
    session: AsyncSession,
    profile: Profile,
    cart: Cart | None,
    *,
    high_value_threshold_inr: int,
    now: datetime,
    budget_override_inr: int | None = None,
) -> dict[str, Any]:
    budget_inr = effective_budget(budget_override_inr, profile.default_budget_inr)
    address = delivery_address_for_profile(profile)
    if cart is None:
        return {
            "restaurant": None,
            "items": [],
            "subtotal_inr": 0,
            "eta_min": 0,
            "budget_inr": budget_inr,
            "over_budget": False,
            "high_value": False,
            "delivery_address": address,
        }

    lines = await _cart_lines(session, cart.id)
    if not lines:
        return {
            "restaurant": None,
            "items": [],
            "subtotal_inr": 0,
            "eta_min": 0,
            "budget_inr": budget_inr,
            "over_budget": False,
            "high_value": False,
            "delivery_address": address,
        }

    restaurant: Restaurant | None = None
    if cart.restaurant_id is not None:
        restaurant = await session.get(Restaurant, cart.restaurant_id)
    items: list[dict[str, Any]] = []
    subtotal = 0
    for item, dish in lines:
        line_total = dish.price_inr * item.qty
        subtotal += line_total
        items.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "qty": item.qty,
                "unit_price_inr": dish.price_inr,
                "line_total_inr": line_total,
            }
        )
    eta_min = 0
    if restaurant is not None:
        distance_km = distance_to_restaurant(profile, restaurant.lat, restaurant.lng)
        eta_min = cart_eta_minutes((dish.prep_time_min for _item, dish in lines), distance_km)
    return {
        "restaurant": (
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "is_open": is_restaurant_open(restaurant, now=now),
            }
            if restaurant is not None
            else None
        ),
        "items": items,
        "subtotal_inr": subtotal,
        "eta_min": eta_min,
        "budget_inr": budget_inr,
        "over_budget": is_over_budget(subtotal, budget_inr),
        "high_value": requires_high_value_ack(subtotal, high_value_threshold_inr),
        "delivery_address": address,
    }


async def view_cart(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    *,
    budget_inr: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return the current cart shape without modifying it."""
    if not valid_budget_limit(budget_inr):
        raise errors.invalid_input("budget_inr must be between 1 and 100000")
    current = _as_utc(now)
    profile = await profiles.get_profile(session, user_id)
    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    return await _build_cart_payload(
        session,
        profile,
        cart,
        high_value_threshold_inr=settings.high_value_threshold_inr,
        now=current,
        budget_override_inr=budget_inr,
    )


async def add_to_cart(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    *,
    dish_id: str,
    qty: int = 1,
    mode: str = "add",
    replace_cart: bool = False,
    budget_limit_inr: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Add, set or remove a dish quantity in the user's cart."""
    if not valid_budget_limit(budget_limit_inr):
        raise errors.invalid_input("budget_limit_inr must be between 1 and 100000")
    current = _as_utc(now)
    try:
        cart = await _lock_or_create_cart(session, user_id, current)
        dish = await session.get(Dish, dish_id)
        if dish is None:
            raise errors.not_found("Dish not found")
        restaurant = await session.get(Restaurant, dish.restaurant_id)
        if restaurant is None:
            raise errors.not_found("Restaurant not found")
        if not is_restaurant_open(restaurant, now=current):
            raise errors.restaurant_closed()
        profile = await profiles.get_profile(session, user_id)
        if not diet_allows_kind(
            profile.diet,
            dish.kind,
            jain_friendly=dish.jain_friendly,
            vegan_compatible=dish.vegan_compatible,
        ):
            raise errors.diet_conflict()
        allowed, reason = allergen_allowed(dish.allergens, profile.allergens)
        if not allowed:
            raise errors.allergen_error(reason)

        if cart.restaurant_id is not None and cart.restaurant_id != dish.restaurant_id:
            if not replace_cart:
                raise errors.cart_restaurant_mismatch()
            await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
            cart.restaurant_id = dish.restaurant_id
        elif cart.restaurant_id is None:
            cart.restaurant_id = dish.restaurant_id

        existing = await session.scalar(
            select(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.dish_id == dish.id,
            )
        )
        if mode == "add":
            if qty < 1 or qty > 20:
                raise errors.invalid_input("qty must be between 1 and 20")
            new_qty = (existing.qty if existing is not None else 0) + qty
            if new_qty > 20:
                raise errors.invalid_input("qty must be between 1 and 20")
            if existing is None:
                session.add(CartItem(cart_id=cart.id, dish_id=dish.id, qty=new_qty))
            else:
                existing.qty = new_qty
        elif mode == "set":
            if qty < 0 or qty > 20:
                raise errors.invalid_input("qty must be between 0 and 20")
            if qty == 0:
                if existing is not None:
                    await session.delete(existing)
            elif existing is None:
                session.add(CartItem(cart_id=cart.id, dish_id=dish.id, qty=qty))
            else:
                existing.qty = qty
        else:
            raise errors.invalid_input("mode must be add or set")

        await session.flush()
        remaining = await session.scalar(
            select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)
        )
        if not remaining:
            cart.restaurant_id = None
        cart.updated_at = current
        await session.flush()

        payload = await _build_cart_payload(
            session,
            profile,
            cart,
            high_value_threshold_inr=settings.high_value_threshold_inr,
            now=current,
            budget_override_inr=budget_limit_inr,
        )
        if budget_limit_inr is not None and payload["subtotal_inr"] > budget_limit_inr:
            amount_over = payload["subtotal_inr"] - budget_limit_inr
            raise errors.budget_exceeded(budget_limit_inr, payload["subtotal_inr"], amount_over)
        await session.commit()
        return payload
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="add_to_cart",
            code=exc.code,
            args={
                "dish_id": dish_id,
                "qty": qty,
                "mode": mode,
                "replace_cart": replace_cart,
                "budget_limit_inr": budget_limit_inr,
            },
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def remove_cart_item(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    dish_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Remove a dish from the user's cart."""
    current = _as_utc(now)
    try:
        cart = await _lock_existing_cart(session, user_id)
        if cart is None:
            raise errors.not_found("Cart item not found")
        item = await session.scalar(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
        )
        if item is None:
            raise errors.not_found("Cart item not found")
        await session.delete(item)
        await session.flush()
        remaining = await session.scalar(
            select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)
        )
        if not remaining:
            cart.restaurant_id = None
        cart.updated_at = current
        await session.flush()
        profile = await profiles.get_profile(session, user_id)
        payload = await _build_cart_payload(
            session,
            profile,
            cart,
            high_value_threshold_inr=settings.high_value_threshold_inr,
            now=current,
        )
        await session.commit()
        return payload
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="remove_cart_item",
            code=exc.code,
            args={"dish_id": dish_id},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def clear_cart(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Remove all items from the user's cart."""
    current = _as_utc(now)
    try:
        cart = await _lock_existing_cart(session, user_id)
        if cart is not None:
            await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
            cart.restaurant_id = None
            cart.updated_at = current
            await session.flush()
        profile = await profiles.get_profile(session, user_id)
        payload = await _build_cart_payload(
            session,
            profile,
            cart,
            high_value_threshold_inr=settings.high_value_threshold_inr,
            now=current,
        )
        if cart is not None:
            await session.commit()
        return payload
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="clear_cart",
            code=exc.code,
            args={},
        )
        raise
    except Exception:
        await session.rollback()
        raise
