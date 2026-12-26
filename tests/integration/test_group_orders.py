"""Integration tests for group orders, confirmations and final placement."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import Settings
from app.db.models import (
    Confirmation,
    GroupOrder,
    GroupOrderItem,
    Order,
    OrderItem,
    Profile,
    Restaurant,
)
from app.db.session import Database
from app.domain.enums import Diet, DishKind
from app.services import group_orders as group_order_service
from app.services.group_orders import stream_group_events
from tests.integration.commerce_support import (
    execute_update,
    fetch_audit_rows,
    insert_rows,
    issue_bearer_token,
    make_dish,
    make_restaurant,
    phase2_cleanup,  # noqa: F401
    set_confirmation_expired,
    set_dish_price,
    set_restaurant_closed,
    signup_user,
    unique_prefix,
)

pytestmark = pytest.mark.asyncio


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup_with_token(client: AsyncClient, **kwargs: Any) -> tuple[str, str]:
    response = await signup_user(client, **kwargs)
    user_id = str(response.json()["user_id"])
    token = await issue_bearer_token(client)
    return user_id, token


async def _create_group(client: AsyncClient, token: str) -> dict[str, Any]:
    response = await client.post("/api/group-orders", headers=_auth(token))
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _join_group(client: AsyncClient, token: str, invite: str) -> None:
    response = await client.post(
        "/api/group-orders/join", json={"token": invite}, headers=_auth(token)
    )
    assert response.status_code == 200, response.text


async def _add_item(
    client: AsyncClient, token: str, group_id: str, dish_id: str, qty: int = 1
) -> str:
    response = await client.post(
        f"/api/group-orders/{group_id}/items",
        json={"dish_id": dish_id, "qty": qty},
        headers=_auth(token),
    )
    assert response.status_code == 200, response.text
    item_id: str = response.json()["item_id"]
    return item_id


async def _close_group(client: AsyncClient, token: str, group_id: str) -> None:
    response = await client.post(f"/api/group-orders/{group_id}/close", headers=_auth(token))
    assert response.status_code == 200, response.text


async def _preview(client: AsyncClient, token: str, group_id: str, **body: Any) -> dict[str, Any]:
    response = await client.post(
        f"/api/group-orders/{group_id}/preview", json=body, headers=_auth(token)
    )
    assert response.status_code == 200, response.text
    preview: dict[str, Any] = response.json()
    return preview


async def _place(
    client: AsyncClient,
    token: str,
    group_id: str,
    confirmation_id: str,
    *,
    approve: bool = True,
    high_value_total: int | None = None,
) -> Any:
    body: dict[str, Any] = {"confirmation_id": confirmation_id, "approve": approve}
    if high_value_total is not None:
        body["acknowledge_high_value_total_inr"] = high_value_total
    return await client.post(f"/api/group-orders/{group_id}/place", json=body, headers=_auth(token))


async def _fetch_values(postgres_url: str, statement: Any) -> list[Any]:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            return list((await session.execute(statement)).scalars().all())
    finally:
        await engine.dispose()


async def _setup_two_member_group(
    client: AsyncClient,
    postgres_url: str,
    *,
    price: int = 200,
    allergens: list[str] | None = None,
) -> dict[str, Any]:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Group Kitchen", lat=12.96801, lng=77.5871),
        make_dish(
            dish_id,
            rid,
            name="Group Dosa",
            allergens=[] if allergens is None else allergens,
            price_inr=price,
            prep_time_min=10,
        ),
    )
    host_id, host_token = await _signup_with_token(client, diet="veg", budget=500)
    guest_id, guest_token = await _signup_with_token(client, diet="veg", budget=500)
    created = await _create_group(client, host_token)
    group_id = str(created["group_order_id"])
    await _join_group(client, guest_token, created["token"])
    return {
        "prefix": prefix,
        "restaurant_id": rid,
        "dish_id": dish_id,
        "host_id": host_id,
        "host_token": host_token,
        "guest_id": guest_id,
        "guest_token": guest_token,
        "group_id": group_id,
        "token": created["token"],
    }


async def test_valid_group_placement_preserves_attribution_and_is_single_use(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=200)
    host_item = await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 2)
    guest_item = await _add_item(app_client, env["guest_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])
    assert preview["subtotal_inr"] == 600
    assert preview["total_inr"] == 600
    assert preview["item_count"] == 2
    assert preview["participants"] == 2
    assert preview["requires_high_value_ack"] is False
    assert preview["confirmation_id"]

    placed = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert placed.status_code == 200, placed.text
    order = placed.json()
    assert order["status"] == "PLACED"
    assert order["total_inr"] == 600
    assert order["group_order_id"] == env["group_id"]
    assert order["restaurant_name"] == "Group Kitchen"
    attributions = [(item["dish_id"], item["qty"], item["user_id"]) for item in order["items"]]
    assert attributions == [
        (env["dish_id"], 2, env["host_id"]),
        (env["dish_id"], 1, env["guest_id"]),
    ]

    detail = await app_client.get(f"/api/orders/{order['id']}", headers=_auth(env["host_token"]))
    assert detail.status_code == 200, detail.text
    detail_items = detail.json()["items"]
    assert sorted((item["qty"], item["user_id"]) for item in detail_items) == sorted(
        [(2, env["host_id"]), (1, env["guest_id"])]
    )

    group_view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    assert group_view.status_code == 200
    assert group_view.json()["status"] == "placed"
    assert group_view.json()["order_id"] == order["id"]

    order_ids = await _fetch_values(
        postgres_url,
        select(Order.id).where(Order.group_order_id == uuid.UUID(env["group_id"])),
    )
    assert len(order_ids) == 1
    stored_items = await _fetch_values(
        postgres_url,
        select(OrderItem.user_id).where(OrderItem.order_id == uuid.UUID(order["id"])),
    )
    assert sorted(str(uid) for uid in stored_items) == sorted([env["host_id"], env["guest_id"]])
    assert host_item != guest_item

    reused = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert reused.status_code == 409
    reused_body = reused.json()
    assert reused_body["error"]["code"] == "CONFIRMATION_USED"
    assert reused_body["error"]["details"]["existing_order_id"] == order["id"]

    retry = await _place(app_client, env["host_token"], env["group_id"], str(uuid.uuid4()))
    assert retry.status_code == 409
    retry_body = retry.json()
    assert retry_body["error"]["code"] == "GROUP_ORDER_ALREADY_PLACED"
    assert retry_body["error"]["details"]["existing_order_id"] == order["id"]


async def test_unauthorized_participant_cannot_preview_or_place(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])

    guest_preview = await app_client.post(
        f"/api/group-orders/{env['group_id']}/preview",
        json={},
        headers=_auth(env["guest_token"]),
    )
    assert guest_preview.status_code == 403
    assert guest_preview.json()["error"]["code"] == "UNAUTHORIZED"
    guest_place = await _place(
        app_client, env["guest_token"], env["group_id"], preview["confirmation_id"]
    )
    assert guest_place.status_code == 403
    assert guest_place.json()["error"]["code"] == "UNAUTHORIZED"

    outsider_id, outsider_token = await _signup_with_token(app_client, diet="veg")
    outsider_place = await _place(
        app_client, outsider_token, env["group_id"], preview["confirmation_id"]
    )
    assert outsider_place.status_code == 403
    assert outsider_place.json()["error"]["code"] == "UNAUTHORIZED"
    outsider_view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(outsider_token)
    )
    assert outsider_view.status_code == 403
    assert outsider_view.json()["error"]["code"] == "UNAUTHORIZED"

    guest_rows = await fetch_audit_rows(postgres_url, env["guest_id"])
    assert any(
        row["tool"] == "place_group_order" and row["outcome"] == "blocked:UNAUTHORIZED"
        for row in guest_rows
    )
    outsider_rows = await fetch_audit_rows(postgres_url, outsider_id)
    assert any(
        row["tool"] == "place_group_order" and row["outcome"] == "blocked:UNAUTHORIZED"
        for row in outsider_rows
    )
    orders = await app_client.get("/api/orders", headers=_auth(env["host_token"]))
    assert orders.json() == []


async def test_invalid_group_state_and_empty_group(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)

    active_preview = await app_client.post(
        f"/api/group-orders/{env['group_id']}/preview",
        json={},
        headers=_auth(env["host_token"]),
    )
    assert active_preview.status_code == 400
    assert active_preview.json()["error"]["code"] == "INVALID_INPUT"
    active_place = await _place(app_client, env["host_token"], env["group_id"], str(uuid.uuid4()))
    assert active_place.status_code == 400
    assert active_place.json()["error"]["code"] == "INVALID_INPUT"

    # Remove the only item and close -> preview fails with CART_EMPTY.
    group = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    item_id = group.json()["items"][0]["id"]
    removed = await app_client.delete(
        f"/api/group-orders/{env['group_id']}/items/{item_id}",
        headers=_auth(env["host_token"]),
    )
    assert removed.status_code == 200
    await _close_group(app_client, env["host_token"], env["group_id"])
    empty_preview = await app_client.post(
        f"/api/group-orders/{env['group_id']}/preview",
        json={},
        headers=_auth(env["host_token"]),
    )
    assert empty_preview.status_code == 409
    assert empty_preview.json()["error"]["code"] == "CART_EMPTY"


async def test_confirmation_missing_expired_approval_and_foreign_rejected(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])

    missing = await _place(app_client, env["host_token"], env["group_id"], str(uuid.uuid4()))
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"

    no_approval = await _place(
        app_client,
        env["host_token"],
        env["group_id"],
        preview["confirmation_id"],
        approve=False,
    )
    assert no_approval.status_code == 403
    assert no_approval.json()["error"]["code"] == "APPROVAL_REQUIRED"

    await set_confirmation_expired(postgres_url, preview["confirmation_id"])
    expired = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

    fresh = await _preview(app_client, env["host_token"], env["group_id"])
    second_guest_id, second_guest_token = await _signup_with_token(app_client, diet="veg")
    foreign = await _place(
        app_client, second_guest_token, env["group_id"], fresh["confirmation_id"]
    )
    assert foreign.status_code == 403
    assert foreign.json()["error"]["code"] == "UNAUTHORIZED"

    host_rows = await fetch_audit_rows(postgres_url, env["host_id"])
    outcomes = {(row["tool"], row["outcome"]) for row in host_rows}
    assert ("place_group_order", "blocked:CONFIRMATION_NOT_FOUND") in outcomes
    assert ("place_group_order", "blocked:APPROVAL_REQUIRED") in outcomes
    assert ("place_group_order", "blocked:CONFIRMATION_EXPIRED") in outcomes
    assert second_guest_id


async def test_group_and_ordinary_confirmations_cannot_cross_use(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    group_preview = await _preview(app_client, env["host_token"], env["group_id"])

    # Ordinary cart confirmation created by the same host.
    added = await app_client.post(
        "/api/cart/items",
        json={"dish_id": env["dish_id"]},
        headers=_auth(env["host_token"]),
    )
    assert added.status_code == 200, added.text
    ordinary_preview = await app_client.post(
        "/api/orders/preview", json={}, headers=_auth(env["host_token"])
    )
    assert ordinary_preview.status_code == 200, ordinary_preview.text
    ordinary_confirmation = ordinary_preview.json()["confirmation_id"]

    cross_group = await _place(
        app_client, env["host_token"], env["group_id"], ordinary_confirmation
    )
    assert cross_group.status_code == 404
    assert cross_group.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"

    cross_ordinary = await app_client.post(
        "/api/orders",
        json={"confirmation_id": group_preview["confirmation_id"]},
        headers=_auth(env["host_token"]),
    )
    assert cross_ordinary.status_code == 404
    assert cross_ordinary.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"

    # A second group's confirmation cannot be consumed by another group's host.
    other_host_id, other_host_token = await _signup_with_token(app_client, diet="veg")
    other = await _create_group(app_client, other_host_token)
    other_group_id = str(other["group_order_id"])
    await _add_item(app_client, other_host_token, other_group_id, env["dish_id"], 1)
    await _close_group(app_client, other_host_token, other_group_id)
    other_preview = await _preview(app_client, other_host_token, other_group_id)
    cross_owner = await _place(
        app_client, env["host_token"], env["group_id"], other_preview["confirmation_id"]
    )
    assert cross_owner.status_code == 404
    assert cross_owner.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"
    assert other_host_id


async def test_modified_group_and_changed_price_invalidate_confirmation(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=100)
    item_id = await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])

    # Change quantity after preview directly in the database.
    preview_qty = await _preview(app_client, env["host_token"], env["group_id"])
    await execute_update(
        postgres_url,
        update(GroupOrderItem).where(GroupOrderItem.id == uuid.UUID(item_id)).values(qty=2),
    )
    changed = await _place(
        app_client, env["host_token"], env["group_id"], preview_qty["confirmation_id"]
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"

    # Change item price after preview.
    preview_price = await _preview(app_client, env["host_token"], env["group_id"])
    await set_dish_price(postgres_url, env["dish_id"], 140)
    price_changed = await _place(
        app_client, env["host_token"], env["group_id"], preview_price["confirmation_id"]
    )
    assert price_changed.status_code == 409
    assert price_changed.json()["error"]["code"] == "CONFIRMATION_CART_CHANGED"

    # Remove the item row (unavailable item) after preview.
    preview_remove = await _preview(app_client, env["host_token"], env["group_id"])
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(
                delete(GroupOrderItem).where(GroupOrderItem.id == uuid.UUID(item_id))
            )
            await session.commit()
    finally:
        await engine.dispose()
    removed = await _place(
        app_client, env["host_token"], env["group_id"], preview_remove["confirmation_id"]
    )
    assert removed.status_code == 409
    assert removed.json()["error"]["code"] == "CART_EMPTY"

    orders = await _fetch_values(
        postgres_url,
        select(func.count()).select_from(Order).where(Order.user_id == uuid.UUID(env["host_id"])),
    )
    assert orders == [0]


async def test_restaurant_closed_diet_and_allergen_revalidated_at_placement(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=150, allergens=["peanut"])
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])

    await set_restaurant_closed(postgres_url, env["restaurant_id"])
    closed = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert closed.status_code == 403
    assert closed.json()["error"]["code"] == "RESTAURANT_CLOSED"

    # Reopen and change the owner's diet to vegan; the dish is not vegan-compatible.
    await execute_update(
        postgres_url,
        update(Restaurant).where(Restaurant.id == env["restaurant_id"]).values(is_open=True),
    )
    await execute_update(
        postgres_url,
        update(Profile).where(Profile.user_id == uuid.UUID(env["host_id"])).values(diet=Diet.vegan),
    )
    diet = await _place(app_client, env["host_token"], env["group_id"], preview["confirmation_id"])
    assert diet.status_code == 403
    assert diet.json()["error"]["code"] == "DIET_CONFLICT"

    # Restore diet and add a peanut allergy to the host.
    await execute_update(
        postgres_url,
        update(Profile)
        .where(Profile.user_id == uuid.UUID(env["host_id"]))
        .values(diet=Diet.veg, allergens=["peanut"]),
    )
    allergen = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert allergen.status_code == 403
    assert allergen.json()["error"]["code"] == "ALLERGEN_CONFLICT"

    # The failed attempts did not consume the confirmation, lose items or create orders.
    group_view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    assert group_view.json()["status"] == "closed"
    assert len(group_view.json()["items"]) == 1
    confirmation_values = await _fetch_values(
        postgres_url,
        select(Confirmation.used_at).where(
            Confirmation.id == uuid.UUID(preview["confirmation_id"])
        ),
    )
    assert confirmation_values == [None]
    order_count = await _fetch_values(
        postgres_url,
        select(func.count())
        .select_from(Order)
        .where(Order.group_order_id == uuid.UUID(env["group_id"])),
    )
    assert order_count == [0]


async def test_high_value_boundaries_and_exact_total_acknowledgement(
    app_client: AsyncClient, postgres_url: str
) -> None:
    # Exactly ₹2,000 does not require a high-value acknowledgement.
    exact_env = await _setup_two_member_group(app_client, postgres_url, price=2000)
    await _add_item(
        app_client,
        exact_env["host_token"],
        exact_env["group_id"],
        exact_env["dish_id"],
        1,
    )
    await _close_group(app_client, exact_env["host_token"], exact_env["group_id"])
    exact_preview = await _preview(app_client, exact_env["host_token"], exact_env["group_id"])
    assert exact_preview["total_inr"] == 2000
    assert exact_preview["requires_high_value_ack"] is False
    exact_place = await _place(
        app_client, exact_env["host_token"], exact_env["group_id"], exact_preview["confirmation_id"]
    )
    assert exact_place.status_code == 200, exact_place.text
    assert exact_place.json()["total_inr"] == 2000

    # ₹2,001 requires a separate acknowledgement containing the exact total.
    over_env = await _setup_two_member_group(app_client, postgres_url, price=2001)
    await _add_item(
        app_client,
        over_env["host_token"],
        over_env["group_id"],
        over_env["dish_id"],
        1,
    )
    await _close_group(app_client, over_env["host_token"], over_env["group_id"])
    over_preview = await _preview(app_client, over_env["host_token"], over_env["group_id"])
    assert over_preview["total_inr"] == 2001
    assert over_preview["requires_high_value_ack"] is True
    assert any("2001" in warning or "2000" in warning for warning in over_preview["warnings"])

    # Ordinary approval alone is not a high-value acknowledgement.
    missing_ack = await _place(
        app_client, over_env["host_token"], over_env["group_id"], over_preview["confirmation_id"]
    )
    assert missing_ack.status_code == 403
    assert missing_ack.json()["error"]["code"] == "HIGH_VALUE_ACK_REQUIRED"

    wrong_total = await _place(
        app_client,
        over_env["host_token"],
        over_env["group_id"],
        over_preview["confirmation_id"],
        high_value_total=2000,
    )
    assert wrong_total.status_code == 403
    assert wrong_total.json()["error"]["code"] == "HIGH_VALUE_ACK_MISMATCH"

    # The confirmation remains usable after failed acknowledgement attempts.
    accepted = await _place(
        app_client,
        over_env["host_token"],
        over_env["group_id"],
        over_preview["confirmation_id"],
        high_value_total=2001,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["total_inr"] == 2001


async def test_simultaneous_group_placements_create_exactly_one_order(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=200)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])

    first, second = await asyncio.gather(
        _place(app_client, env["host_token"], env["group_id"], preview["confirmation_id"]),
        _place(app_client, env["host_token"], env["group_id"], preview["confirmation_id"]),
    )
    responses = [first, second]
    success = [response for response in responses if response.status_code == 200]
    conflicts = [response for response in responses if response.status_code == 409]
    assert len(success) == 1, [response.text for response in responses]
    assert len(conflicts) == 1
    winner_id = success[0].json()["id"]
    conflict_body = conflicts[0].json()
    assert conflict_body["error"]["code"] in {"CONFIRMATION_USED", "GROUP_ORDER_ALREADY_PLACED"}
    assert conflict_body["error"]["details"]["existing_order_id"] == winner_id

    order_ids = await _fetch_values(
        postgres_url,
        select(Order.id).where(Order.group_order_id == uuid.UUID(env["group_id"])),
    )
    assert order_ids == [uuid.UUID(winner_id)]


async def test_cross_group_isolation_for_confirmation_and_order_access(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=100)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])
    placed = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["id"]

    # The guest participant cannot read the host-owned order.
    guest_order = await app_client.get(f"/api/orders/{order_id}", headers=_auth(env["guest_token"]))
    assert guest_order.status_code == 404
    assert guest_order.json()["error"]["code"] == "NOT_FOUND"

    # Another host cannot read or place the group, even with a valid confirmation id.
    other_id, other_token = await _signup_with_token(app_client, diet="veg")
    other_view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(other_token)
    )
    assert other_view.status_code == 403
    other_preview = await app_client.post(
        f"/api/group-orders/{env['group_id']}/preview",
        json={},
        headers=_auth(other_token),
    )
    assert other_preview.status_code == 403
    assert other_id


async def test_sse_group_update_emitted_only_after_successful_commit(
    app_client: AsyncClient,
    postgres_url: str,
    settings_factory: Any,
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=200)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])

    settings: Settings = settings_factory(database_url=postgres_url, sim_speed=1)
    database = Database(postgres_url)

    async def collect_chunks() -> list[str]:
        checks = 0

        async def is_disconnected() -> bool:
            nonlocal checks
            checks += 1
            return checks > 1

        chunks: list[str] = []
        async for chunk in stream_group_events(
            database,
            settings,
            uuid.UUID(env["group_id"]),
            uuid.UUID(env["host_id"]),
            is_disconnected=is_disconnected,
            poll_interval=0.01,
            heartbeat_interval=0.0,
        ):
            chunks.append(chunk)
        return chunks

    # Failed placement must not change group state or emit a placed event.
    await set_restaurant_closed(postgres_url, env["restaurant_id"])
    failed = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert failed.status_code == 403
    before_commit = await collect_chunks()
    assert before_commit
    assert all('"status": "closed"' in chunk for chunk in before_commit)
    assert all('"status": "placed"' not in chunk for chunk in before_commit)
    assert all('"order_id": null' in chunk for chunk in before_commit)

    # Reopen and place successfully; the stream now reflects the committed result.
    await execute_update(
        postgres_url,
        update(Restaurant).where(Restaurant.id == env["restaurant_id"]).values(is_open=True),
    )
    placed = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["id"]
    after_commit = await collect_chunks()
    assert after_commit
    assert any('"status": "placed"' in chunk for chunk in after_commit)
    assert any(order_id in chunk for chunk in after_commit)
    await database.dispose()


async def test_transaction_failure_rolls_back_order_and_keeps_confirmation_usable(
    app_client: AsyncClient, postgres_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=120)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])

    class _FailingOrderEvent:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError("forced transaction failure")

    with monkeypatch.context() as patch:
        patch.setattr(group_order_service, "OrderEvent", _FailingOrderEvent)
        failed = await _place(
            app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
        )
    assert failed.status_code == 500
    assert failed.json()["error"]["code"] == "INTERNAL"

    group_view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    assert group_view.json()["status"] == "closed"
    assert len(group_view.json()["items"]) == 1
    order_count = await _fetch_values(
        postgres_url,
        select(func.count())
        .select_from(Order)
        .where(Order.group_order_id == uuid.UUID(env["group_id"])),
    )
    assert order_count == [0]
    used_values = await _fetch_values(
        postgres_url,
        select(Confirmation.used_at).where(
            Confirmation.id == uuid.UUID(preview["confirmation_id"])
        ),
    )
    assert used_values == [None]

    # The same confirmation still works after the rollback.
    recovered = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert recovered.status_code == 200, recovered.text


async def test_group_item_restaurant_mismatch_and_budget_enforcement(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=500)
    other_rid = f"{env['prefix']}R2"
    other_dish = f"{env['prefix']}D2"
    await insert_rows(
        postgres_url,
        make_restaurant(other_rid, name="Other Kitchen"),
        make_dish(other_dish, other_rid, name="Other Dish", allergens=[], price_inr=100),
    )
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 1)
    mismatch = await app_client.post(
        f"/api/group-orders/{env['group_id']}/items",
        json={"dish_id": other_dish, "qty": 1},
        headers=_auth(env["guest_token"]),
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "CART_RESTAURANT_MISMATCH"

    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"], budget_inr=400)
    assert preview["budget_inr"] == 400
    assert preview["over_budget"] is True
    assert preview["amount_over_inr"] == 100
    # Explicit preview budget is enforced at placement.
    budget_blocked = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert budget_blocked.status_code == 409
    assert budget_blocked.json()["error"]["code"] == "BUDGET_EXCEEDED"


async def test_create_group_with_restaurant_city_and_expiring_invite(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    dish_id = f"{prefix}D1"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Collab Kitchen", city="Bengaluru"),
        make_dish(dish_id, rid, name="Collab Dosa", allergens=[], price_inr=120),
    )
    host_id, host_token = await _signup_with_token(app_client, diet="veg")

    mismatch = await app_client.post(
        "/api/group-orders",
        json={"restaurant_id": rid, "city": "Mumbai"},
        headers=_auth(host_token),
    )
    assert mismatch.status_code == 400

    created = await app_client.post(
        "/api/group-orders",
        json={"restaurant_id": rid, "city": "Bengaluru"},
        headers=_auth(host_token),
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["token"] != body["group_order_id"]
    assert body["invite_url"].endswith(f"/group-order/join/{body['token']}")
    assert body["token_expires_at"] is not None
    assert body["restaurant"]["id"] == rid
    assert body["restaurant"]["city"] == "Bengaluru"
    assert body["host_user_id"] == host_id

    view = await app_client.get(
        f"/api/group-orders/{body['group_order_id']}", headers=_auth(host_token)
    )
    assert view.status_code == 200, view.text
    view_body = view.json()
    assert view_body["invite"]["token"] == body["token"]
    assert view_body["invite"]["expires_at"] is not None
    assert view_body["invite"]["revoked_at"] is None
    assert view_body["restaurant"]["name"] == "Collab Kitchen"
    assert view_body["participants"] == [
        {
            "user_id": host_id,
            "role": "host",
            "label": "Host",
            "joined_at": view_body["participants"][0]["joined_at"],
        }
    ]

    await set_restaurant_closed(postgres_url, rid)
    closed = await app_client.post(
        "/api/group-orders",
        json={"restaurant_id": rid, "city": "Bengaluru"},
        headers=_auth(host_token),
    )
    assert closed.status_code == 403
    assert closed.json()["error"]["code"] == "RESTAURANT_CLOSED"
    assert dish_id


async def test_invite_rotation_revocation_and_expiry(
    app_client: AsyncClient, postgres_url: str
) -> None:
    host_id, host_token = await _signup_with_token(app_client, diet="veg")
    user2_id, user2_token = await _signup_with_token(app_client, diet="veg")
    user3_id, user3_token = await _signup_with_token(app_client, diet="veg")
    created = await _create_group(app_client, host_token)
    group_id = str(created["group_order_id"])
    original_token = created["token"]

    await _join_group(app_client, user2_token, original_token)
    invalid = await app_client.post(
        "/api/group-orders/join", json={"token": "not-a-real-token"}, headers=_auth(user3_token)
    )
    assert invalid.status_code == 404
    assert invalid.json()["error"]["code"] == "INVITATION_INVALID"

    rotated = await app_client.post(
        f"/api/group-orders/{group_id}/invite", headers=_auth(host_token)
    )
    assert rotated.status_code == 200, rotated.text
    new_token = rotated.json()["token"]
    assert new_token != original_token
    assert rotated.json()["url"].endswith(f"/group-order/join/{new_token}")

    stale = await app_client.post(
        "/api/group-orders/join", json={"token": original_token}, headers=_auth(user3_token)
    )
    assert stale.status_code == 404
    assert stale.json()["error"]["code"] == "INVITATION_INVALID"

    guest_rotate = await app_client.post(
        f"/api/group-orders/{group_id}/invite", headers=_auth(user2_token)
    )
    assert guest_rotate.status_code == 403
    guest_revoke = await app_client.delete(
        f"/api/group-orders/{group_id}/invite", headers=_auth(user2_token)
    )
    assert guest_revoke.status_code == 403

    revoked = await app_client.delete(
        f"/api/group-orders/{group_id}/invite", headers=_auth(host_token)
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked"] is True
    join_revoked = await app_client.post(
        "/api/group-orders/join", json={"token": new_token}, headers=_auth(user3_token)
    )
    assert join_revoked.status_code == 410
    assert join_revoked.json()["error"]["code"] == "INVITATION_REVOKED"

    fresh = await app_client.post(
        f"/api/group-orders/{group_id}/invite", headers=_auth(host_token)
    )
    assert fresh.status_code == 200, fresh.text
    fresh_token = fresh.json()["token"]
    await execute_update(
        postgres_url,
        update(GroupOrder)
        .where(GroupOrder.id == uuid.UUID(group_id))
        .values(token_expires_at=datetime.now(UTC) - timedelta(days=1)),
    )
    join_expired = await app_client.post(
        "/api/group-orders/join", json={"token": fresh_token}, headers=_auth(user3_token)
    )
    assert join_expired.status_code == 410
    assert join_expired.json()["error"]["code"] == "INVITATION_EXPIRED"

    final = await app_client.post(
        f"/api/group-orders/{group_id}/invite", headers=_auth(host_token)
    )
    assert final.status_code == 200
    final_token = final.json()["token"]
    await _close_group(app_client, host_token, group_id)
    join_closed = await app_client.post(
        "/api/group-orders/join", json={"token": final_token}, headers=_auth(user3_token)
    )
    assert join_closed.status_code == 400
    assert join_closed.json()["error"]["code"] == "INVALID_INPUT"
    assert host_id and user2_id and user3_id


async def test_participant_attribution_and_host_removal_authorization(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=120)
    host_item = await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 2)
    guest_item = await _add_item(
        app_client, env["guest_token"], env["group_id"], env["dish_id"], 1
    )

    view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["guest_token"])
    )
    assert view.status_code == 200, view.text
    group = view.json()
    labels = [participant["label"] for participant in group["participants"]]
    assert labels == ["Host", "Participant 2"]
    attributed = {item["id"]: item["added_by_label"] for item in group["items"]}
    assert attributed[host_item] == "Host"
    assert attributed[guest_item] == "Participant 2"
    assert group["total_inr"] == 360

    guest_patch = await app_client.patch(
        f"/api/group-orders/{env['group_id']}/items/{host_item}",
        json={"qty": 3},
        headers=_auth(env["guest_token"]),
    )
    assert guest_patch.status_code == 403
    assert guest_patch.json()["error"]["code"] == "UNAUTHORIZED"
    guest_remove = await app_client.delete(
        f"/api/group-orders/{env['group_id']}/items/{host_item}",
        headers=_auth(env["guest_token"]),
    )
    assert guest_remove.status_code == 403
    guest_close = await app_client.post(
        f"/api/group-orders/{env['group_id']}/close", headers=_auth(env["guest_token"])
    )
    assert guest_close.status_code == 403

    _, outsider_token = await _signup_with_token(app_client, diet="veg")
    outsider = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(outsider_token)
    )
    assert outsider.status_code == 403

    host_removed = await app_client.delete(
        f"/api/group-orders/{env['group_id']}/items/{guest_item}",
        headers=_auth(env["host_token"]),
    )
    assert host_removed.status_code == 200, host_removed.text
    after = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    assert [item["id"] for item in after.json()["items"]] == [host_item]
    assert after.json()["total_inr"] == 240


async def test_group_add_enforces_diet_allergen_and_unknown_allergen(
    app_client: AsyncClient, postgres_url: str
) -> None:
    prefix = unique_prefix()
    rid = f"{prefix}R1"
    peanut_dish = f"{prefix}D1"
    unknown_dish = f"{prefix}D2"
    animal_dish = f"{prefix}D3"
    await insert_rows(
        postgres_url,
        make_restaurant(rid, name="Safety Kitchen"),
        make_dish(peanut_dish, rid, name="Peanut Chaat", allergens=["peanut"]),
        make_dish(unknown_dish, rid, name="Mystery Chaat", allergens=None),
        make_dish(
            animal_dish,
            rid,
            name="Chicken Chaat",
            kind=DishKind.nonveg,
            allergens=[],
            vegan_compatible=False,
        ),
    )

    _, allergic_token = await _signup_with_token(
        app_client, diet="veg", allergens=["peanut"]
    )
    allergic_group = await _create_group(app_client, allergic_token)
    allergic_id = str(allergic_group["group_order_id"])
    peanut = await app_client.post(
        f"/api/group-orders/{allergic_id}/items",
        json={"dish_id": peanut_dish, "qty": 1},
        headers=_auth(allergic_token),
    )
    assert peanut.status_code == 403
    assert peanut.json()["error"]["code"] == "ALLERGEN_CONFLICT"
    unknown = await app_client.post(
        f"/api/group-orders/{allergic_id}/items",
        json={"dish_id": unknown_dish, "qty": 1},
        headers=_auth(allergic_token),
    )
    assert unknown.status_code == 403
    assert unknown.json()["error"]["code"] == "ALLERGEN_DATA_UNVERIFIED"

    _, vegan_token = await _signup_with_token(app_client, diet="vegan")
    vegan_group = await _create_group(app_client, vegan_token)
    vegan_id = str(vegan_group["group_order_id"])
    animal = await app_client.post(
        f"/api/group-orders/{vegan_id}/items",
        json={"dish_id": animal_dish, "qty": 1},
        headers=_auth(vegan_token),
    )
    assert animal.status_code == 403
    assert animal.json()["error"]["code"] == "DIET_CONFLICT"

    await set_restaurant_closed(postgres_url, rid)
    closed = await app_client.post(
        f"/api/group-orders/{vegan_id}/items",
        json={"dish_id": animal_dish, "qty": 1},
        headers=_auth(vegan_token),
    )
    assert closed.status_code == 403
    assert closed.json()["error"]["code"] == "RESTAURANT_CLOSED"


async def test_cart_change_after_approval_invalidates_confirmation(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=100)
    first_item = await _add_item(
        app_client, env["host_token"], env["group_id"], env["dish_id"], 1
    )
    second_item = await _add_item(
        app_client, env["host_token"], env["group_id"], env["dish_id"], 1
    )
    assert first_item != second_item
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])
    assert preview["total_inr"] == 200

    # The host can still remove an unwanted item after closing.
    removed = await app_client.delete(
        f"/api/group-orders/{env['group_id']}/items/{second_item}",
        headers=_auth(env["host_token"]),
    )
    assert removed.status_code == 200, removed.text

    invalidated = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert invalidated.status_code in {404, 409}
    assert invalidated.json()["error"]["code"] in {
        "CONFIRMATION_NOT_FOUND",
        "CONFIRMATION_CART_CHANGED",
    }
    orders = await _fetch_values(
        postgres_url,
        select(func.count())
        .select_from(Order)
        .where(Order.group_order_id == uuid.UUID(env["group_id"])),
    )
    assert orders == [0]

    fresh = await _preview(app_client, env["host_token"], env["group_id"])
    assert fresh["confirmation_id"] != preview["confirmation_id"]
    assert fresh["total_inr"] == 100
    placed = await _place(
        app_client, env["host_token"], env["group_id"], fresh["confirmation_id"]
    )
    assert placed.status_code == 200, placed.text
    assert placed.json()["total_inr"] == 100
    assert len(placed.json()["items"]) == 1


async def test_concurrent_group_cart_updates_do_not_overwrite(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=100)
    tokens = [env["host_token"], env["guest_token"], env["host_token"], env["guest_token"]]
    item_ids = await asyncio.gather(
        *[
            _add_item(app_client, token, env["group_id"], env["dish_id"], 1)
            for token in tokens
        ]
    )
    assert len(set(item_ids)) == 4
    group = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    assert group.status_code == 200
    assert len(group.json()["items"]) == 4
    assert group.json()["total_inr"] == 400

    guest_item = item_ids[1]
    first, second = await asyncio.gather(
        app_client.patch(
            f"/api/group-orders/{env['group_id']}/items/{guest_item}",
            json={"qty": 4},
            headers=_auth(env["guest_token"]),
        ),
        app_client.patch(
            f"/api/group-orders/{env['group_id']}/items/{guest_item}",
            json={"qty": 5},
            headers=_auth(env["guest_token"]),
        ),
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    updated = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["host_token"])
    )
    items = {item["id"]: item for item in updated.json()["items"]}
    assert len(items) == 4
    assert items[guest_item]["qty"] in {4, 5}


async def test_group_tracking_visible_to_participant_after_placement(
    app_client: AsyncClient, postgres_url: str
) -> None:
    env = await _setup_two_member_group(app_client, postgres_url, price=150)
    await _add_item(app_client, env["host_token"], env["group_id"], env["dish_id"], 2)
    await _close_group(app_client, env["host_token"], env["group_id"])
    preview = await _preview(app_client, env["host_token"], env["group_id"])
    placed = await _place(
        app_client, env["host_token"], env["group_id"], preview["confirmation_id"]
    )
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["id"]

    view = await app_client.get(
        f"/api/group-orders/{env['group_id']}", headers=_auth(env["guest_token"])
    )
    assert view.status_code == 200, view.text
    body = view.json()
    assert body["status"] == "placed"
    assert body["order_id"] == order_id
    assert body["tracking"]["order_id"] == order_id
    assert body["tracking"]["status"]
    assert body["tracking"]["eta_minutes_remaining"] >= 0
    assert body["tracking"]["history"]
