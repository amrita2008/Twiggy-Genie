"""Confirmation, order placement, simulator reads, cancellation and history."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    Profile,
    Restaurant,
)
from app.db.session import Database
from app.domain.enums import OrderStatus
from app.errors import AppError
from app.rules.allergen import allergen_allowed
from app.rules.budget import (
    amount_over_budget,
    effective_budget,
    is_over_budget,
    valid_budget_limit,
)
from app.rules.cart_hash import compute_cart_hash
from app.rules.diet import diet_allows_kind
from app.rules.eta import cart_eta_minutes, travel_minutes
from app.rules.hours import is_restaurant_open
from app.services import audit, errors, profiles, webhooks
from app.services.locations import delivery_address_for_profile, distance_to_restaurant
from app.simulator.state import OrderTimeline, build_order_timeline

INSTRUCTIONS_FOR_ASSISTANT = (
    "Show this summary to the user and obtain their explicit approval before calling "
    "place_order. If requires_high_value_ack is true, ask again and mention the total."
)


@dataclass(frozen=True, slots=True)
class _ValidatedCart:
    restaurant: Restaurant
    lines: tuple[tuple[Dish, int], ...]
    subtotal_inr: int
    eta_min: int
    travel_min: int


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _load_cart_lines(session: AsyncSession, cart_id: uuid.UUID) -> list[tuple[Dish, int]]:
    rows = (
        await session.execute(
            select(Dish, CartItem.qty)
            .join(CartItem, CartItem.dish_id == Dish.id)
            .where(CartItem.cart_id == cart_id)
            .order_by(Dish.id)
        )
    ).all()
    return [(dish, int(qty)) for dish, qty in rows]


async def _validate_cart(
    session: AsyncSession,
    profile: Profile,
    cart: Cart | None,
    *,
    now: datetime,
) -> _ValidatedCart:
    if cart is None:
        raise errors.cart_empty()
    lines = await _load_cart_lines(session, cart.id)
    if not lines:
        raise errors.cart_empty()
    if cart.restaurant_id is None:
        raise errors.cart_empty()
    restaurant = await session.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise errors.cart_empty()
    if not is_restaurant_open(restaurant, now=now):
        raise errors.restaurant_closed()

    for dish, qty in lines:
        if not 1 <= qty <= 20:
            raise errors.invalid_input("qty must be between 1 and 20")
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

    subtotal = sum(dish.price_inr * qty for dish, qty in lines)
    distance_km = distance_to_restaurant(profile, restaurant.lat, restaurant.lng)
    travel = travel_minutes(distance_km)
    eta = cart_eta_minutes((dish.prep_time_min for dish, _qty in lines), distance_km)
    return _ValidatedCart(
        restaurant=restaurant,
        lines=tuple(lines),
        subtotal_inr=subtotal,
        eta_min=eta,
        travel_min=travel,
    )


def _cart_hash(
    user_id: uuid.UUID,
    restaurant_id: str | None,
    lines: list[tuple[Dish, int]] | tuple[tuple[Dish, int], ...],
) -> str:
    return compute_cart_hash(
        user_id,
        restaurant_id,
        [(dish.id, qty, dish.price_inr) for dish, qty in lines],
    )


def _summary_lines(
    restaurant_name: str,
    lines: tuple[tuple[Dish, int], ...],
    *,
    total_inr: int,
    eta_min: int,
    delivery_address: str,
    warnings: list[str],
) -> list[str]:
    summary = [f"Restaurant: {restaurant_name}"]
    for dish, qty in lines:
        summary.append(f"{qty} x {dish.name} — ₹{dish.price_inr * qty}")
    summary.append(f"Total: ₹{total_inr}")
    summary.append(f"ETA: {eta_min} min")
    summary.append(f"Deliver to: {delivery_address}")
    for warning in warnings:
        summary.append(f"Warning: {warning}")
    return summary


async def preview_order(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    *,
    budget_inr: int | None = None,
    enforce_budget: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate the current cart and create a single-use confirmation row."""
    current = _as_utc(now)
    if not valid_budget_limit(budget_inr):
        raise errors.invalid_input("budget_inr must be between 1 and 100000")
    if enforce_budget and budget_inr is None:
        raise errors.invalid_input("An explicit budget_inr is required for enforced budgets")
    try:
        cart = await session.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
        profile = await profiles.get_profile(session, user_id)
        validated = await _validate_cart(session, profile, cart, now=current)
        budget = effective_budget(budget_inr, profile.default_budget_inr)
        over_budget = is_over_budget(validated.subtotal_inr, budget)
        amount_over = amount_over_budget(validated.subtotal_inr, budget)
        if enforce_budget and over_budget:
            raise errors.budget_exceeded(budget, validated.subtotal_inr, amount_over)
        high_value = validated.subtotal_inr > settings.high_value_threshold_inr
        address = delivery_address_for_profile(profile)
        warnings: list[str] = []
        if over_budget:
            warnings.append(f"Total exceeds your budget of ₹{budget} by ₹{amount_over}.")
        if high_value:
            warnings.append(
                f"Total is above ₹{settings.high_value_threshold_inr}; "
                "a second explicit approval is required."
            )
        if any(dish.allergens is None for dish, _qty in validated.lines):
            warnings.append("Some dishes have unverified allergen data.")

        lines = _summary_lines(
            validated.restaurant.name,
            validated.lines,
            total_inr=validated.subtotal_inr,
            eta_min=validated.eta_min,
            delivery_address=address,
            warnings=warnings,
        )
        summary_text = "\n".join(lines)
        cart_hash = _cart_hash(user_id, validated.restaurant.id, validated.lines)
        expires_at = current + timedelta(minutes=settings.confirmation_ttl_min)

        await session.execute(
            delete(Confirmation).where(
                Confirmation.user_id == user_id,
                Confirmation.kind == "order",
                Confirmation.used_at.is_(None),
            )
        )
        snapshot: dict[str, Any] = {
            "restaurant": {
                "id": validated.restaurant.id,
                "name": validated.restaurant.name,
            },
            "items": [
                {
                    "dish_id": dish.id,
                    "name": dish.name,
                    "qty": qty,
                    "unit_price_inr": dish.price_inr,
                    "line_total_inr": dish.price_inr * qty,
                }
                for dish, qty in validated.lines
            ],
            "subtotal_inr": validated.subtotal_inr,
            "total_inr": validated.subtotal_inr,
            "eta_min": validated.eta_min,
            "travel_min": validated.travel_min,
            "prep_end_min": validated.eta_min - validated.travel_min,
            "delivery_address": address,
            "budget_inr": budget,
            "budget_enforced": bool(enforce_budget or budget_inr is not None),
            "over_budget": over_budget,
            "amount_over_inr": amount_over,
            "requires_high_value_ack": high_value,
            "warnings": warnings,
            "summary": summary_text,
        }
        confirmation = Confirmation(
            id=uuid.uuid4(),
            user_id=user_id,
            cart_hash=cart_hash,
            total_inr=validated.subtotal_inr,
            eta_min=validated.eta_min,
            requires_high_value_ack=high_value,
            snapshot=snapshot,
            expires_at=expires_at,
            used_at=None,
        )
        session.add(confirmation)
        await session.flush()
        await session.commit()
        return {
            "confirmation_id": confirmation.id,
            "expires_at": expires_at,
            "summary": summary_text,
            "total_inr": validated.subtotal_inr,
            "eta_min": validated.eta_min,
            "delivery_address": address,
            "over_budget": over_budget,
            "amount_over_inr": amount_over,
            "budget_inr": budget,
            "requires_high_value_ack": high_value,
            "warnings": warnings,
            "instructions_for_assistant": INSTRUCTIONS_FOR_ASSISTANT,
        }
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="preview_order",
            code=exc.code,
            args={"budget_inr": budget_inr, "enforce_budget": enforce_budget},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def place_order(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    *,
    acknowledge_high_value: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Place an order only with a valid, unexpired, cart-bound confirmation."""
    current = _as_utc(now)
    try:
        cart = await session.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
        confirmation = await session.scalar(
            select(Confirmation)
            .where(
                Confirmation.id == confirmation_id,
                Confirmation.user_id == user_id,
            )
            .with_for_update()
        )
        if confirmation is None or confirmation.kind != "order":
            raise errors.confirmation_not_found()
        if confirmation.used_at is not None:
            existing_order_id = await session.scalar(
                select(Order.id).where(Order.confirmation_id == confirmation.id)
            )
            details = (
                {"existing_order_id": str(existing_order_id)}
                if existing_order_id is not None
                else None
            )
            raise errors.confirmation_used(details)
        if confirmation.expires_at <= current:
            raise errors.confirmation_expired()

        profile = await profiles.get_profile(session, user_id)
        current_lines: list[tuple[Dish, int]] = []
        if cart is not None:
            current_lines = await _load_cart_lines(session, cart.id)
        current_hash = _cart_hash(
            user_id,
            cart.restaurant_id if cart is not None else None,
            current_lines,
        )
        if current_hash != confirmation.cart_hash:
            raise errors.confirmation_cart_changed()

        validated = await _validate_cart(session, profile, cart, now=current)
        if validated.subtotal_inr != confirmation.total_inr:
            raise errors.confirmation_cart_changed()

        snapshot = confirmation.snapshot if isinstance(confirmation.snapshot, dict) else {}
        if snapshot.get("budget_enforced") is True:
            snapshot_budget = snapshot.get("budget_inr")
            if not isinstance(snapshot_budget, int) or not valid_budget_limit(snapshot_budget):
                raise errors.invalid_input("Invalid stored budget constraint")
            if validated.subtotal_inr > snapshot_budget:
                raise errors.budget_exceeded(
                    snapshot_budget,
                    validated.subtotal_inr,
                    validated.subtotal_inr - snapshot_budget,
                )

        if confirmation.requires_high_value_ack and not acknowledge_high_value:
            raise errors.high_value_ack_required()

        snapshot_address = snapshot.get("delivery_address")
        if isinstance(snapshot_address, str) and snapshot_address.strip():
            delivery_address = snapshot_address
        else:
            delivery_address = delivery_address_for_profile(profile)

        order = Order(
            id=uuid.uuid4(),
            user_id=user_id,
            restaurant_id=validated.restaurant.id,
            total_inr=confirmation.total_inr,
            eta_min=confirmation.eta_min,
            delivery_address=delivery_address,
            placed_at=current,
            cancelled_at=None,
            confirmation_id=confirmation.id,
        )
        session.add(order)
        for dish, qty in validated.lines:
            session.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=dish.id,
                    name=dish.name,
                    unit_price_inr=dish.price_inr,
                    qty=qty,
                    user_id=user_id,
                )
            )
        session.add(OrderEvent(order_id=order.id, status=OrderStatus.PLACED, at=current))
        confirmation.used_at = current
        if cart is not None:
            await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
            cart.restaurant_id = None
            cart.updated_at = current
        await session.flush()
        await session.commit()

        # Fire-and-forget webhook for order placed (never blocks)
        try:
            import asyncio

            _task = asyncio.ensure_future(
                webhooks.fire_and_forget(
                    settings,
                    "order.placed",
                    {
                        "order_id": str(order.id),
                        "user_id": str(user_id),
                        "restaurant_id": validated.restaurant.id,
                        "total_inr": confirmation.total_inr,
                        "eta_min": confirmation.eta_min,
                    },
                )
            )
            _ = _task
        except Exception:
            pass

        items = [
            {
                "dish_id": dish.id,
                "name": dish.name,
                "qty": qty,
                "unit_price_inr": dish.price_inr,
                "line_total_inr": dish.price_inr * qty,
                "user_id": user_id,
            }
            for dish, qty in validated.lines
        ]
        return {
            "id": order.id,
            "restaurant_id": validated.restaurant.id,
            "restaurant_name": validated.restaurant.name,
            "status": OrderStatus.PLACED.value,
            "total_inr": confirmation.total_inr,
            "eta_min": confirmation.eta_min,
            "eta_minutes_remaining": confirmation.eta_min,
            "delivery_address": delivery_address,
            "placed_at": current,
            "cancelled_at": None,
            "items": items,
            "history": [{"status": OrderStatus.PLACED.value, "at": current}],
            "group_order_id": None,
        }
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="place_order",
            code=exc.code,
            args={
                "confirmation_id": str(confirmation_id),
                "acknowledge_high_value": acknowledge_high_value,
            },
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def _build_order_payload(
    session: AsyncSession,
    order: Order,
    settings: Settings,
    *,
    now: datetime,
) -> dict[str, Any]:
    restaurant = await session.get(Restaurant, order.restaurant_id)
    restaurant_name = restaurant.name if restaurant is not None else order.restaurant_id
    confirmation = await session.get(Confirmation, order.confirmation_id)
    snapshot = (
        confirmation.snapshot
        if confirmation is not None and isinstance(confirmation.snapshot, dict)
        else {}
    )
    travel_raw = snapshot.get("travel_min", 0)
    travel_min = int(travel_raw) if isinstance(travel_raw, int | float) else 0
    timeline: OrderTimeline = build_order_timeline(
        order.placed_at,
        order.eta_min,
        travel_min,
        order.cancelled_at,
        now,
        settings.sim_speed,
    )
    for status, at in timeline.events:
        statement = (
            pg_insert(cast(Any, OrderEvent.__table__))
            .values(order_id=order.id, status=status, at=at)
            .on_conflict_do_nothing(index_elements=["order_id", "status"])
        )
        await session.execute(statement)
    await session.flush()
    history_rows = (
        await session.scalars(
            select(OrderEvent)
            .where(OrderEvent.order_id == order.id)
            .order_by(OrderEvent.at, OrderEvent.id)
        )
    ).all()
    item_rows = (
        await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.dish_id, OrderItem.id)
        )
    ).all()
    items = [
        {
            "dish_id": item.dish_id,
            "name": item.name,
            "qty": item.qty,
            "unit_price_inr": item.unit_price_inr,
            "line_total_inr": item.unit_price_inr * item.qty,
            "user_id": item.user_id,
        }
        for item in item_rows
    ]
    history = [{"status": event.status.value, "at": event.at} for event in history_rows]
    return {
        "id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": restaurant_name,
        "status": timeline.status.value,
        "total_inr": order.total_inr,
        "eta_min": order.eta_min,
        "eta_minutes_remaining": timeline.eta_minutes_remaining,
        "delivery_address": order.delivery_address,
        "placed_at": order.placed_at,
        "cancelled_at": order.cancelled_at,
        "items": items,
        "history": history,
        "group_order_id": order.group_order_id,
    }


async def get_order(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return one user-owned order, computing status and syncing events."""
    current = _as_utc(now)
    order = await session.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user_id)
    )
    if order is None:
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="track_order",
            code="NOT_FOUND",
            args={"order_id": str(order_id)},
        )
        raise errors.not_found("Order not found")
    payload = await _build_order_payload(session, order, settings, now=current)
    await session.commit()
    return payload


async def stream_order_events(
    database: Database,
    settings: Settings,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    *,
    is_disconnected: Callable[[], Awaitable[bool]],
    poll_interval: float = 0.25,
    heartbeat_interval: float = 15.0,
) -> AsyncIterator[str]:
    """Yield SSE status updates, heartbeats and terminal closure."""
    last_status: str | None = None
    last_emit = time.monotonic()
    while True:
        if await is_disconnected():
            break
        try:
            async with database.session_factory() as session:
                payload = await get_order(
                    session,
                    settings,
                    user_id,
                    order_id,
                    now=datetime.now(UTC),
                )
        except AppError as exc:
            data = {"code": exc.code, "message": exc.message}
            yield f"event: error\ndata: {json.dumps(data)}\n\n"
            break
        status = str(payload["status"])
        now_mono = time.monotonic()
        if status != last_status:
            last_status = status
            last_emit = now_mono
            update = {
                "order_id": str(order_id),
                "status": status,
                "eta_min": payload["eta_min"],
                "eta_minutes_remaining": payload["eta_minutes_remaining"],
                "restaurant_name": payload["restaurant_name"],
                "history": payload["history"],
            }
            yield f"event: order_update\ndata: {json.dumps(update, default=str)}\n\n"
        elif now_mono - last_emit >= heartbeat_interval:
            last_emit = now_mono
            yield ": heartbeat\n\n"
        if status in {"DELIVERED", "CANCELLED"}:
            break
        await asyncio.sleep(poll_interval)


async def track_order(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Alias for get_order matching the MCP tool name."""
    return await get_order(session, settings, user_id, order_id, now=now)


async def list_orders(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return user-owned order history with status computed on read."""
    current = _as_utc(now)
    orders = (
        await session.scalars(
            select(Order).where(Order.user_id == user_id).order_by(Order.placed_at.desc(), Order.id)
        )
    ).all()
    payloads: list[dict[str, Any]] = []
    for order in orders:
        payloads.append(await _build_order_payload(session, order, settings, now=current))
    if orders:
        await session.commit()
    return payloads


async def cancel_order(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Cancel a user-owned order only before OUT_FOR_DELIVERY."""
    current = _as_utc(now)
    try:
        order = await session.scalar(
            select(Order).where(Order.id == order_id, Order.user_id == user_id).with_for_update()
        )
        if order is None:
            raise errors.not_found("Order not found")
        confirmation = await session.get(Confirmation, order.confirmation_id)
        snapshot = (
            confirmation.snapshot
            if confirmation is not None and isinstance(confirmation.snapshot, dict)
            else {}
        )
        travel_raw = snapshot.get("travel_min", 0)
        travel_min = int(travel_raw) if isinstance(travel_raw, int | float) else 0
        timeline = build_order_timeline(
            order.placed_at,
            order.eta_min,
            travel_min,
            order.cancelled_at,
            current,
            settings.sim_speed,
        )
        if timeline.status not in {
            OrderStatus.PLACED,
            OrderStatus.ACCEPTED,
            OrderStatus.PREPARING,
        }:
            raise errors.order_not_cancellable()
        order.cancelled_at = current
        await session.flush()
        payload = await _build_order_payload(session, order, settings, now=current)
        await session.commit()

        # Fire-and-forget webhook for order cancelled (never blocks)
        try:
            import asyncio

            _task = asyncio.ensure_future(
                webhooks.fire_and_forget(
                    settings,
                    "order.cancelled",
                    {
                        "order_id": str(order_id),
                        "user_id": str(user_id),
                        "status": "CANCELLED",
                    },
                )
            )
            _ = _task
        except Exception:
            pass

        return payload
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="cancel_order",
            code=exc.code,
            args={"order_id": str(order_id)},
        )
        raise
    except Exception:
        await session.rollback()
        raise
