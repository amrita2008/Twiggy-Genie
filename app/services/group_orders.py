"""Group ordering service with host/participant roles and safe final placement."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    Confirmation,
    Dish,
    GroupOrder,
    GroupOrderItem,
    GroupOrderParticipant,
    Order,
    OrderEvent,
    OrderItem,
    Profile,
    Restaurant,
)
from app.domain.cities import city_centroid
from app.domain.enums import OrderStatus
from app.errors import AppError
from app.rules.allergen import allergen_allowed
from app.rules.budget import (
    amount_over_budget,
    effective_budget,
    is_over_budget,
    requires_high_value_ack,
    valid_budget_limit,
)
from app.rules.diet import diet_allows_kind
from app.rules.eta import cart_eta_minutes, travel_minutes
from app.rules.group_hash import compute_group_hash
from app.rules.hours import is_restaurant_open
from app.services import audit, errors, profiles, webhooks
from app.services import orders as orders_service
from app.services.locations import delivery_address_for_profile, distance_to_restaurant

INSTRUCTIONS_FOR_ORGANIZER = (
    "Show this group summary to the organizer and obtain explicit approval before calling "
    "place_group_order. If requires_high_value_ack is true, ask again and include the exact "
    "total in a separate acknowledgement."
)


@dataclass(frozen=True, slots=True)
class _ValidatedGroup:
    restaurant: Restaurant
    lines: tuple[tuple[GroupOrderItem, Dish, Profile, uuid.UUID], ...]
    host_profile: Profile
    participants: tuple[GroupOrderParticipant, ...]
    subtotal_inr: int
    eta_min: int
    travel_min: int


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _get_group(session: AsyncSession, group_id: uuid.UUID) -> GroupOrder:
    group = await session.get(GroupOrder, group_id)
    if group is None:
        raise errors.not_found("Group order not found")
    return group


async def _lock_group(session: AsyncSession, group_id: uuid.UUID) -> GroupOrder:
    group = await session.scalar(
        select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
    )
    if group is None:
        raise errors.not_found("Group order not found")
    return group


async def _require_host(group: GroupOrder, user_id: uuid.UUID) -> None:
    if group.host_user_id != user_id:
        raise AppError("UNAUTHORIZED", "Only the host can perform this action", status_code=403)


async def _require_active(group: GroupOrder) -> None:
    if group.status != "active":
        raise errors.invalid_input("Group order is not active")


async def _require_participant(
    session: AsyncSession, group_id: uuid.UUID, user_id: uuid.UUID
) -> GroupOrderParticipant:
    participant = await session.scalar(
        select(GroupOrderParticipant).where(
            GroupOrderParticipant.group_order_id == group_id,
            GroupOrderParticipant.user_id == user_id,
            GroupOrderParticipant.left_at.is_(None),
        )
    )
    if participant is None:
        raise AppError(
            "UNAUTHORIZED", "You are not a participant in this group order", status_code=403
        )
    return participant


def _generate_token() -> str:
    return secrets.token_urlsafe(32)


def _invite_expiry(settings: Settings, now: datetime) -> datetime:
    return now + timedelta(hours=settings.group_invite_ttl_hours)


def _invite_url(settings: Settings, token: str) -> str:
    return f"{settings.frontend_base_url.rstrip('/')}/group-order/join/{token}"


def _invite_payload(group: GroupOrder, settings: Settings) -> dict[str, Any]:
    return {
        "token": group.token,
        "expires_at": group.token_expires_at,
        "revoked_at": group.token_revoked_at,
        "url": _invite_url(settings, group.token),
    }


def _restaurant_payload(
    restaurant: Restaurant | None, *, now: datetime
) -> dict[str, Any] | None:
    if restaurant is None:
        return None
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "is_open": is_restaurant_open(restaurant, now=now),
    }


def _participant_labels(
    participants: list[GroupOrderParticipant] | tuple[GroupOrderParticipant, ...],
    host_user_id: uuid.UUID,
) -> dict[uuid.UUID, str]:
    ordered = sorted(
        participants,
        key=lambda participant: (_as_utc(participant.joined_at), str(participant.id)),
    )
    labels: dict[uuid.UUID, str] = {}
    guest_number = 1
    for participant in ordered:
        if participant.user_id == host_user_id:
            labels[participant.user_id] = "Host"
        else:
            guest_number += 1
            labels[participant.user_id] = f"Participant {guest_number}"
    return labels


async def _participant_rows(
    session: AsyncSession, group_id: uuid.UUID
) -> list[GroupOrderParticipant]:
    return list(
        (
            await session.execute(
                select(GroupOrderParticipant)
                .where(
                    GroupOrderParticipant.group_order_id == group_id,
                    GroupOrderParticipant.left_at.is_(None),
                )
                .order_by(GroupOrderParticipant.joined_at, GroupOrderParticipant.id)
            )
        )
        .scalars()
        .all()
    )


async def _invalidate_group_confirmations(
    session: AsyncSession, group: GroupOrder
) -> None:
    """Invalidate every unused group confirmation after any cart change."""
    group.pending_confirmation_id = None
    await session.flush()
    await session.execute(
        delete(Confirmation).where(
            Confirmation.group_order_id == group.id,
            Confirmation.kind == "group",
            Confirmation.used_at.is_(None),
        )
    )


async def _validate_group(
    session: AsyncSession,
    group: GroupOrder,
    *,
    now: datetime,
) -> _ValidatedGroup:
    """Re-validate every group line against current dinner and participant state."""
    rows = (
        await session.execute(
            select(GroupOrderItem, Dish)
            .join(Dish, GroupOrderItem.dish_id == Dish.id)
            .where(GroupOrderItem.group_order_id == group.id)
            .order_by(GroupOrderItem.added_at, GroupOrderItem.id)
        )
    ).all()
    if not rows:
        raise errors.cart_empty()

    participants = tuple(await _participant_rows(session, group.id))
    active_by_user = {participant.user_id: participant for participant in participants}
    if group.host_user_id not in active_by_user:
        raise errors.invalid_input("Group host is not an active participant")

    restaurant_ids = {dish.restaurant_id for _item, dish in rows}
    if len(restaurant_ids) != 1:
        raise errors.cart_restaurant_mismatch()
    restaurant_id = next(iter(restaurant_ids))
    if group.restaurant_id is not None and group.restaurant_id != restaurant_id:
        raise errors.cart_restaurant_mismatch()
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise errors.not_found("Restaurant not found")
    if not is_restaurant_open(restaurant, now=now):
        raise errors.restaurant_closed()

    owner_ids: set[uuid.UUID] = set()
    for item, _dish in rows:
        if item.user_id is None or item.user_id not in active_by_user:
            raise errors.invalid_input("Group item has no active participant attribution")
        owner_ids.add(item.user_id)

    profile_rows = (
        (await session.execute(select(Profile).where(Profile.user_id.in_(owner_ids))))
        .scalars()
        .all()
    )
    profiles_by_user = {profile.user_id: profile for profile in profile_rows}
    if any(owner_id not in profiles_by_user for owner_id in owner_ids):
        raise errors.invalid_input("Participant profile is missing")
    host_profile = profiles_by_user.get(group.host_user_id)
    if host_profile is None:
        host_profile = await profiles.get_profile(session, group.host_user_id)

    validated_lines: list[tuple[GroupOrderItem, Dish, Profile, uuid.UUID]] = []
    for item, dish in rows:
        owner_id = item.user_id
        if owner_id is None or owner_id not in active_by_user:
            raise errors.invalid_input("Group item has no active participant attribution")
        if item.qty < 1 or item.qty > 20:
            raise errors.invalid_input("qty must be between 1 and 20")
        owner_profile = profiles_by_user[owner_id]
        if not diet_allows_kind(
            owner_profile.diet,
            dish.kind,
            jain_friendly=dish.jain_friendly,
            vegan_compatible=dish.vegan_compatible,
        ):
            raise errors.diet_conflict()
        allowed, reason = allergen_allowed(dish.allergens, owner_profile.allergens)
        if not allowed:
            raise errors.allergen_error(reason)
        validated_lines.append((item, dish, owner_profile, owner_id))

    subtotal = sum(dish.price_inr * item.qty for item, dish, _profile, _owner in validated_lines)
    distance_km = distance_to_restaurant(host_profile, restaurant.lat, restaurant.lng)
    travel = travel_minutes(distance_km)
    eta = cart_eta_minutes(
        (dish.prep_time_min for _item, dish, _profile, _owner in validated_lines), distance_km
    )
    return _ValidatedGroup(
        restaurant=restaurant,
        lines=tuple(validated_lines),
        host_profile=host_profile,
        participants=participants,
        subtotal_inr=subtotal,
        eta_min=eta,
        travel_min=travel,
    )


async def _existing_group_order(session: AsyncSession, group_id: uuid.UUID) -> Order | None:
    return await session.scalar(select(Order).where(Order.group_order_id == group_id))


async def _tracking_payload(
    session: AsyncSession,
    settings: Settings,
    group: GroupOrder,
    order: Order | None,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    if group.status != "placed" or order is None:
        return None
    payload = await orders_service._build_order_payload(
        session, order, settings, now=now
    )
    return {
        "order_id": order.id,
        "status": payload["status"],
        "eta_min": payload["eta_min"],
        "eta_minutes_remaining": payload["eta_minutes_remaining"],
        "history": payload["history"],
    }


async def _build_group_state(
    session: AsyncSession,
    settings: Settings,
    group: GroupOrder,
    user_id: uuid.UUID,
    *,
    now: datetime,
) -> dict[str, Any]:
    participants = await _participant_rows(session, group.id)
    labels = _participant_labels(participants, group.host_user_id)
    items = (
        await session.execute(
            select(GroupOrderItem, Dish)
            .join(Dish, GroupOrderItem.dish_id == Dish.id)
            .where(GroupOrderItem.group_order_id == group.id)
            .order_by(GroupOrderItem.added_at, GroupOrderItem.id)
        )
    ).all()
    item_list = []
    for item, dish in items:
        item_list.append(
            {
                "id": item.id,
                "dish_id": dish.id,
                "dish_name": dish.name,
                "qty": item.qty,
                "added_by_user_id": item.user_id,
                "added_by_label": (
                    labels.get(item.user_id) if item.user_id is not None else None
                ),
                "unit_price_inr": dish.price_inr,
                "line_total_inr": dish.price_inr * item.qty,
                "spice_level": dish.spice_level,
                "kind": dish.kind.value if hasattr(dish.kind, "value") else str(dish.kind),
            }
        )
    restaurant = (
        await session.get(Restaurant, group.restaurant_id)
        if group.restaurant_id is not None
        else None
    )
    existing_order = None
    if group.status == "placed":
        existing_order = await _existing_group_order(session, group.id)
    invite = _invite_payload(group, settings) if group.host_user_id == user_id else None
    tracking = await _tracking_payload(
        session, settings, group, existing_order, now=now
    )
    return {
        "group_order_id": group.id,
        "status": group.status,
        "host_user_id": group.host_user_id,
        "is_host": group.host_user_id == user_id,
        "participants": [
            {
                "user_id": participant.user_id,
                "role": participant.role,
                "label": labels.get(participant.user_id, "Participant"),
                "joined_at": participant.joined_at,
            }
            for participant in participants
        ],
        "items": item_list,
        "total_inr": sum(item["line_total_inr"] for item in item_list),
        "restaurant": _restaurant_payload(restaurant, now=now),
        "invite": invite,
        "tracking": tracking,
        "created_at": group.created_at,
        "order_id": existing_order.id if existing_order is not None else None,
    }


async def create_group_order(
    session: AsyncSession,
    settings: Settings,
    host_user_id: uuid.UUID,
    *,
    restaurant_id: str | None = None,
    city: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create a new group order with a secure, expiring invitation token."""
    current = _as_utc(now)
    if city is not None and city_centroid(city) is None:
        raise errors.invalid_input("Unsupported city")
    restaurant: Restaurant | None = None
    if restaurant_id is not None:
        restaurant = await session.get(Restaurant, restaurant_id)
        if restaurant is None:
            raise errors.not_found("Restaurant not found")
        if city is not None and restaurant.city.strip().casefold() != city.strip().casefold():
            raise errors.invalid_input("Restaurant is not in the selected city")
        if not is_restaurant_open(restaurant, now=current):
            raise errors.restaurant_closed()
    elif city is not None:
        raise errors.invalid_input("Select a restaurant for the group order")

    group = GroupOrder(
        host_user_id=host_user_id,
        restaurant_id=restaurant.id if restaurant is not None else None,
        token=_generate_token(),
        token_expires_at=_invite_expiry(settings, current),
        status="active",
    )
    session.add(group)
    await session.flush()

    host_participant = GroupOrderParticipant(
        group_order_id=group.id,
        user_id=host_user_id,
        role="host",
    )
    session.add(host_participant)
    await session.commit()

    return {
        "group_order_id": group.id,
        "token": group.token,
        "status": group.status,
        "host_user_id": group.host_user_id,
        "created_at": group.created_at,
        "token_expires_at": group.token_expires_at,
        "invite_url": _invite_url(settings, group.token),
        "restaurant": _restaurant_payload(restaurant, now=current),
    }


async def join_group_order(
    session: AsyncSession,
    settings: Settings,
    token: str,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Join a group order via an invitation token."""
    current = _as_utc(now)
    group = await session.scalar(
        select(GroupOrder).where(GroupOrder.token == token).with_for_update()
    )
    if group is None:
        raise errors.invitation_invalid()
    if group.token_revoked_at is not None:
        raise errors.invitation_revoked()
    if group.token_expires_at is None or _as_utc(group.token_expires_at) <= current:
        raise errors.invitation_expired()
    if group.status != "active":
        raise errors.invalid_input("Group order is closed")

    existing = await session.scalar(
        select(GroupOrderParticipant).where(
            GroupOrderParticipant.group_order_id == group.id,
            GroupOrderParticipant.user_id == user_id,
        )
    )
    if existing is not None:
        if existing.left_at is None:
            return {"group_order_id": group.id, "already_joined": True}
        existing.left_at = None
        await session.commit()
        return {"group_order_id": group.id, "rejoined": True}

    participant = GroupOrderParticipant(
        group_order_id=group.id,
        user_id=user_id,
        role="participant",
    )
    session.add(participant)
    await session.commit()

    return {"group_order_id": group.id, "joined": True}


async def get_group_order(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Get group order details for a participant."""
    group = await _get_group(session, group_id)
    await _require_participant(session, group_id, user_id)
    state = await _build_group_state(
        session, settings, group, user_id, now=_as_utc(now)
    )
    if state.get("tracking") is not None:
        await session.commit()
    return state


async def track_group_order(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return current group order state and tracking for a participant."""
    group = await session.get(GroupOrder, group_id)
    if group is None:
        raise errors.not_found("Group order not found")
    await _require_participant(session, group_id, user_id)
    state = await _build_group_state(
        session, settings, group, user_id, now=_as_utc(now)
    )
    if state.get("tracking") is not None:
        await session.commit()
    return state


async def rotate_group_invite(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Generate a new invitation token and revoke the previous link."""
    current = _as_utc(now)
    try:
        group = await _lock_group(session, group_id)
        await _require_host(group, user_id)
        await _require_active(group)
        group.token = _generate_token()
        group.token_expires_at = _invite_expiry(settings, current)
        group.token_revoked_at = None
        await session.commit()
        return _invite_payload(group, settings)
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="rotate_group_invite",
            code=exc.code,
            args={"group_order_id": str(group_id)},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def revoke_group_invite(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Revoke the current invitation link so it cannot be used again."""
    current = _as_utc(now)
    try:
        group = await _lock_group(session, group_id)
        await _require_host(group, user_id)
        group.token_revoked_at = current
        await session.commit()
        return {"group_order_id": group.id, "revoked": True}
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="revoke_group_invite",
            code=exc.code,
            args={"group_order_id": str(group_id)},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def set_group_restaurant(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    restaurant_id: str,
    *,
    city: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bind a restaurant to a group before any items are added (host only)."""
    current = _as_utc(now)
    try:
        group = await _lock_group(session, group_id)
        await _require_host(group, user_id)
        await _require_active(group)
        item_count = await session.scalar(
            select(func.count())
            .select_from(GroupOrderItem)
            .where(GroupOrderItem.group_order_id == group_id)
        )
        if item_count:
            raise errors.invalid_input("Restaurant cannot change after items are added")
        if city is not None and city_centroid(city) is None:
            raise errors.invalid_input("Unsupported city")
        restaurant = await session.get(Restaurant, restaurant_id)
        if restaurant is None:
            raise errors.not_found("Restaurant not found")
        if city is not None and restaurant.city.strip().casefold() != city.strip().casefold():
            raise errors.invalid_input("Restaurant is not in the selected city")
        if not is_restaurant_open(restaurant, now=current):
            raise errors.restaurant_closed()
        group.restaurant_id = restaurant.id
        await session.commit()
        return {
            "group_order_id": group.id,
            "restaurant": _restaurant_payload(restaurant, now=current),
        }
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="set_group_restaurant",
            code=exc.code,
            args={"group_order_id": str(group_id), "restaurant_id": restaurant_id},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def add_group_item(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    dish_id: str,
    qty: int = 1,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Add an item to the group cart."""
    current = _as_utc(now)
    try:
        group = await _lock_group(session, group_id)
        await _require_active(group)
        await _require_participant(session, group_id, user_id)

        dish = await session.get(Dish, dish_id)
        if dish is None:
            raise errors.not_found("Dish not found")

        restaurant = await session.get(Restaurant, dish.restaurant_id)
        if restaurant is None:
            raise errors.not_found("Restaurant not found")

        if not is_restaurant_open(restaurant, now=current):
            raise errors.restaurant_closed()

        existing_restaurant_id = await session.scalar(
            select(Dish.restaurant_id)
            .join(GroupOrderItem, GroupOrderItem.dish_id == Dish.id)
            .where(GroupOrderItem.group_order_id == group_id)
            .limit(1)
        )
        bound_restaurant_id = group.restaurant_id or existing_restaurant_id
        if bound_restaurant_id is not None and bound_restaurant_id != dish.restaurant_id:
            raise errors.cart_restaurant_mismatch()
        if group.restaurant_id is None:
            group.restaurant_id = dish.restaurant_id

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

        if qty < 1 or qty > 20:
            raise errors.invalid_input("qty must be between 1 and 20")

        item = GroupOrderItem(
            group_order_id=group_id,
            dish_id=dish_id,
            user_id=user_id,
            qty=qty,
        )
        session.add(item)
        await _invalidate_group_confirmations(session, group)
        await session.commit()
        return {
            "group_order_id": group_id,
            "item_id": item.id,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "qty": qty,
            "added": True,
        }
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="add_group_item",
            code=exc.code,
            args={"group_order_id": str(group_id), "dish_id": dish_id, "qty": qty},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def update_group_item(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    qty: int,
) -> dict[str, Any]:
    """Update quantity of a group cart item (only owner can modify)."""
    try:
        group = await _lock_group(session, group_id)
        await _require_active(group)
        await _require_participant(session, group_id, user_id)

        item = await session.get(GroupOrderItem, item_id)
        if item is None or item.group_order_id != group_id:
            raise errors.not_found("Item not found")

        if item.user_id != user_id:
            raise AppError(
                "UNAUTHORIZED", "You can only modify your own contributions", status_code=403
            )

        if qty < 1 or qty > 20:
            raise errors.invalid_input("qty must be between 1 and 20")

        dish = await session.get(Dish, item.dish_id)
        if dish is None:
            raise errors.not_found("Dish not found")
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

        item.qty = qty
        await _invalidate_group_confirmations(session, group)
        await session.commit()
        return {"item_id": item.id, "qty": qty, "updated": True}
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="update_group_item",
            code=exc.code,
            args={"group_order_id": str(group_id), "item_id": str(item_id), "qty": qty},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def remove_group_item(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
) -> dict[str, Any]:
    """Remove a group cart item. Owners remove their own; hosts can remove any."""
    try:
        group = await _lock_group(session, group_id)
        is_host = group.host_user_id == user_id
        if group.status not in {"active", "closed"}:
            raise errors.invalid_input("Group order is not active")
        if group.status == "closed" and not is_host:
            raise errors.invalid_input("Group order is closed")

        item = await session.get(GroupOrderItem, item_id)
        if item is None or item.group_order_id != group_id:
            raise errors.not_found("Item not found")

        if item.user_id != user_id and not is_host:
            raise AppError(
                "UNAUTHORIZED", "You can only remove your own contributions", status_code=403
            )
        await _require_participant(session, group_id, user_id)

        await session.delete(item)
        await _invalidate_group_confirmations(session, group)
        await session.commit()
        return {"removed": True}
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="remove_group_item",
            code=exc.code,
            args={"group_order_id": str(group_id), "item_id": str(item_id)},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def close_group_order(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Close group ordering (host only)."""
    current = _as_utc(now)
    try:
        group = await _lock_group(session, group_id)
        await _require_host(group, user_id)
        await _require_active(group)

        group.status = "closed"
        group.closed_at = current
        await session.commit()
        return {"group_order_id": group.id, "status": "closed"}
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="close_group_order",
            code=exc.code,
            args={"group_order_id": str(group_id)},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def preview_group_order(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    budget_inr: int | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate the closed group and create a single-use group confirmation."""
    current = _as_utc(now)
    try:
        if not valid_budget_limit(budget_inr):
            raise errors.invalid_input("budget_inr must be between 1 and 100000")
        if budget_inr is not None and budget_inr > 100000:
            raise errors.invalid_input("budget_inr must be between 1 and 100000")
        group = await _lock_group(session, group_id)
        await _require_host(group, user_id)
        if group.status != "closed":
            raise errors.invalid_input("Group order must be closed before preview")

        validated = await _validate_group(session, group, now=current)
        host_profile = validated.host_profile
        budget = effective_budget(budget_inr, host_profile.default_budget_inr)
        over_budget = is_over_budget(validated.subtotal_inr, budget)
        amount_over = amount_over_budget(validated.subtotal_inr, budget)
        high_value = requires_high_value_ack(
            validated.subtotal_inr, settings.high_value_threshold_inr
        )
        address = delivery_address_for_profile(host_profile)
        warnings: list[str] = []
        if over_budget:
            warnings.append(f"Total exceeds the group budget of ₹{budget} by ₹{amount_over}.")
        if high_value:
            warnings.append(
                f"Total is above ₹{settings.high_value_threshold_inr}; a separate explicit "
                "high-value acknowledgement with the exact total is required."
            )
        if any(dish.allergens is None for _item, dish, _profile, _owner in validated.lines):
            warnings.append("Some dishes have unverified allergen data.")

        labels = _participant_labels(validated.participants, group.host_user_id)
        summary = [f"Restaurant: {validated.restaurant.name}"]
        for _item, dish, _profile, owner_id in validated.lines:
            label = labels.get(owner_id, "Participant")
            summary.append(f"{label}: {_item.qty} x {dish.name} — ₹{dish.price_inr * _item.qty}")
        summary.append(f"Total: ₹{validated.subtotal_inr}")
        summary.append(f"ETA: {validated.eta_min} min")
        summary.append(f"Deliver to: {address}")
        for warning in warnings:
            summary.append(f"Warning: {warning}")
        summary_text = "\n".join(summary)

        group_hash = compute_group_hash(
            group.id,
            group.host_user_id,
            validated.restaurant.id,
            [
                (item.id, owner_id, dish.id, item.qty, dish.price_inr)
                for item, dish, _profile, owner_id in validated.lines
            ],
        )
        expires_at = current + timedelta(minutes=settings.confirmation_ttl_min)

        group.pending_confirmation_id = None
        await session.flush()
        await session.execute(
            delete(Confirmation).where(
                Confirmation.group_order_id == group.id,
                Confirmation.kind == "group",
                Confirmation.used_at.is_(None),
            )
        )
        snapshot: dict[str, Any] = {
            "kind": "group",
            "group_order_id": str(group.id),
            "host_user_id": str(group.host_user_id),
            "restaurant": {
                "id": validated.restaurant.id,
                "name": validated.restaurant.name,
            },
            "items": [
                {
                    "item_id": str(item.id),
                    "dish_id": dish.id,
                    "name": dish.name,
                    "qty": item.qty,
                    "unit_price_inr": dish.price_inr,
                    "line_total_inr": dish.price_inr * item.qty,
                    "user_id": str(owner_id),
                    "label": labels.get(owner_id, "Participant"),
                }
                for item, dish, _profile, owner_id in validated.lines
            ],
            "participants": [
                {
                    "user_id": str(participant.user_id),
                    "role": participant.role,
                    "label": labels.get(participant.user_id, "Participant"),
                }
                for participant in validated.participants
            ],
            "subtotal_inr": validated.subtotal_inr,
            "total_inr": validated.subtotal_inr,
            "eta_min": validated.eta_min,
            "travel_min": validated.travel_min,
            "prep_end_min": validated.eta_min - validated.travel_min,
            "delivery_address": address,
            "budget_inr": budget,
            "budget_enforced": budget_inr is not None,
            "over_budget": over_budget,
            "amount_over_inr": amount_over,
            "requires_high_value_ack": high_value,
            "warnings": warnings,
            "summary": summary_text,
        }
        confirmation = Confirmation(
            id=uuid.uuid4(),
            user_id=user_id,
            cart_hash=group_hash,
            total_inr=validated.subtotal_inr,
            eta_min=validated.eta_min,
            requires_high_value_ack=high_value,
            snapshot=snapshot,
            expires_at=expires_at,
            used_at=None,
            kind="group",
            group_order_id=group.id,
        )
        session.add(confirmation)
        await session.flush()
        group.pending_confirmation_id = confirmation.id
        await session.commit()
        return {
            "group_order_id": group.id,
            "confirmation_id": confirmation.id,
            "expires_at": expires_at,
            "summary": summary_text,
            "subtotal_inr": validated.subtotal_inr,
            "total_inr": validated.subtotal_inr,
            "eta_min": validated.eta_min,
            "delivery_address": address,
            "budget_inr": budget,
            "over_budget": over_budget,
            "amount_over_inr": amount_over,
            "requires_high_value_ack": high_value,
            "warnings": warnings,
            "item_count": len(validated.lines),
            "participants": len(validated.participants),
            "instructions_for_assistant": INSTRUCTIONS_FOR_ORGANIZER,
        }
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="preview_group_order",
            code=exc.code,
            args={"group_order_id": str(group_id), "budget_inr": budget_inr},
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def place_group_order(
    session: AsyncSession,
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    *,
    approve: bool = False,
    acknowledge_high_value_total_inr: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically place a closed group order after explicit organizer approval."""
    current = _as_utc(now)
    try:
        group = await _lock_group(session, group_id)
        await _require_host(group, user_id)

        if group.status == "placed":
            existing = await _existing_group_order(session, group.id)
            if existing is not None:
                if existing.confirmation_id == confirmation_id:
                    raise errors.confirmation_used({"existing_order_id": str(existing.id)})
                raise errors.group_already_placed(str(existing.id))
            raise errors.invalid_input("Group order cannot be placed in current state")
        if group.status != "closed":
            raise errors.invalid_input("Group order must be closed before placement")

        if approve is not True:
            raise errors.approval_required()

        confirmation = await session.scalar(
            select(Confirmation)
            .where(
                Confirmation.id == confirmation_id,
                Confirmation.user_id == user_id,
                Confirmation.kind == "group",
                Confirmation.group_order_id == group.id,
            )
            .with_for_update()
        )
        if confirmation is None:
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

        validated = await _validate_group(session, group, now=current)
        current_hash = compute_group_hash(
            group.id,
            group.host_user_id,
            validated.restaurant.id,
            [
                (item.id, owner_id, dish.id, item.qty, dish.price_inr)
                for item, dish, _profile, owner_id in validated.lines
            ],
        )
        if current_hash != confirmation.cart_hash:
            raise errors.confirmation_cart_changed()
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

        needs_high_value = confirmation.requires_high_value_ack or requires_high_value_ack(
            validated.subtotal_inr, settings.high_value_threshold_inr
        )
        if needs_high_value:
            if acknowledge_high_value_total_inr is None:
                raise errors.high_value_ack_required()
            if acknowledge_high_value_total_inr != validated.subtotal_inr:
                raise errors.high_value_ack_mismatch(validated.subtotal_inr)

        snapshot_address = snapshot.get("delivery_address")
        if isinstance(snapshot_address, str) and snapshot_address.strip():
            delivery_address = snapshot_address
        else:
            delivery_address = delivery_address_for_profile(validated.host_profile)

        order = Order(
            id=uuid.uuid4(),
            user_id=user_id,
            restaurant_id=validated.restaurant.id,
            total_inr=validated.subtotal_inr,
            eta_min=validated.eta_min,
            delivery_address=delivery_address,
            placed_at=current,
            cancelled_at=None,
            confirmation_id=confirmation.id,
            group_order_id=group.id,
        )
        session.add(order)
        for item, dish, _profile, owner_id in validated.lines:
            session.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=dish.id,
                    name=dish.name,
                    unit_price_inr=dish.price_inr,
                    qty=item.qty,
                    user_id=owner_id,
                )
            )
        session.add(OrderEvent(order_id=order.id, status=OrderStatus.PLACED, at=current))
        confirmation.used_at = current
        group.status = "placed"
        group.total_inr = validated.subtotal_inr
        group.pending_confirmation_id = confirmation.id
        await session.flush()
        await session.commit()

        try:
            _task = asyncio.ensure_future(
                webhooks.fire_and_forget(
                    settings,
                    "order.placed",
                    {
                        "order_id": str(order.id),
                        "group_order_id": str(group.id),
                        "user_id": str(user_id),
                        "restaurant_id": validated.restaurant.id,
                        "total_inr": validated.subtotal_inr,
                        "eta_min": validated.eta_min,
                    },
                )
            )
            _ = _task
        except Exception:
            pass

        return {
            "id": order.id,
            "restaurant_id": validated.restaurant.id,
            "restaurant_name": validated.restaurant.name,
            "status": OrderStatus.PLACED.value,
            "total_inr": validated.subtotal_inr,
            "eta_min": validated.eta_min,
            "eta_minutes_remaining": validated.eta_min,
            "delivery_address": delivery_address,
            "placed_at": current,
            "cancelled_at": None,
            "items": [
                {
                    "dish_id": dish.id,
                    "name": dish.name,
                    "qty": item.qty,
                    "unit_price_inr": dish.price_inr,
                    "line_total_inr": dish.price_inr * item.qty,
                    "user_id": owner_id,
                }
                for item, dish, _profile, owner_id in validated.lines
            ],
            "history": [{"status": OrderStatus.PLACED.value, "at": current}],
            "group_order_id": group.id,
        }
    except AppError as exc:
        await session.rollback()
        await audit.record_blocked(
            session,
            user_id=user_id,
            tool="place_group_order",
            code=exc.code,
            args={
                "group_order_id": str(group_id),
                "confirmation_id": str(confirmation_id),
                "approve": approve,
                "acknowledge_high_value_total_inr": acknowledge_high_value_total_inr,
            },
        )
        raise
    except Exception:
        await session.rollback()
        raise


async def stream_group_events(
    database: Any,  # Database dependency
    settings: Settings,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    is_disconnected: Any,  # Callable[[], Awaitable[bool]]
    poll_interval: float = 0.5,
    heartbeat_interval: float = 15.0,
) -> AsyncIterator[str]:
    """Yield SSE group order events for participants."""
    last_status: str | None = None
    last_emit = time.monotonic()

    while True:
        if await is_disconnected():
            break
        try:
            async with database.session_factory() as session:
                group = await session.get(GroupOrder, group_id)
                if group is None or group.status not in ("active", "closed", "placed"):
                    break

                participants = await _participant_rows(session, group_id)
                if not any(participant.user_id == user_id for participant in participants):
                    break
                labels = _participant_labels(participants, group.host_user_id)

                items = (
                    await session.execute(
                        select(GroupOrderItem, Dish)
                        .join(Dish, GroupOrderItem.dish_id == Dish.id)
                        .where(GroupOrderItem.group_order_id == group_id)
                        .order_by(GroupOrderItem.added_at, GroupOrderItem.id)
                    )
                ).all()

                item_summaries = []
                for item, dish in items:
                    item_summaries.append(
                        {
                            "id": item.id,
                            "dish_id": item.dish_id,
                            "name": dish.name,
                            "qty": item.qty,
                            "user_id": str(item.user_id) if item.user_id else None,
                            "added_by_label": (
                                labels.get(item.user_id) if item.user_id else None
                            ),
                            "unit_price_inr": dish.price_inr,
                            "line_total_inr": dish.price_inr * item.qty,
                        }
                    )

                order_row = None
                if group.status == "placed":
                    order_row = await session.scalar(
                        select(Order.id).where(Order.group_order_id == group.id)
                    )

                payload = {
                    "group_id": str(group_id),
                    "group_order_id": str(group_id),
                    "status": group.status,
                    "host_user_id": str(group.host_user_id),
                    "is_host": group.host_user_id == user_id,
                    "order_id": str(order_row) if order_row is not None else None,
                    "participant_count": len(participants),
                    "items": item_summaries,
                    "total_inr": sum(i["line_total_inr"] for i in item_summaries),
                }

                signature = json.dumps(payload, sort_keys=True, default=str)
                now_mono = time.monotonic()
                if signature != last_status:
                    last_status = signature
                    last_emit = now_mono
                    yield f"event: group_update\ndata: {json.dumps(payload, default=str)}\n\n"
                elif now_mono - last_emit >= heartbeat_interval:
                    last_emit = now_mono
                    yield ": heartbeat\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'code': str(exc)})}\n\n"
            break
        await asyncio.sleep(poll_interval)
