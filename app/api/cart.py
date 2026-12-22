"""Cart REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.commerce_schemas import CartItemRequest, CartQtyUpdate, CartResponse
from app.auth.dependencies import CurrentAuth
from app.dependencies import AppSettings, DbSession
from app.services import cart as cart_service

router = APIRouter(tags=["cart"])


@router.get("/api/cart", response_model=CartResponse)
async def get_cart(
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> CartResponse:
    payload = await cart_service.view_cart(session, settings, auth.user_id)
    return CartResponse.model_validate(payload)


@router.post("/api/cart/items", response_model=CartResponse)
async def add_cart_item(
    request: CartItemRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> CartResponse:
    payload = await cart_service.add_to_cart(
        session,
        settings,
        auth.user_id,
        dish_id=request.dish_id,
        qty=request.qty,
        mode=request.mode,
        replace_cart=request.replace_cart,
    )
    return CartResponse.model_validate(payload)


@router.patch("/api/cart/items/{dish_id}", response_model=CartResponse)
async def update_cart_item(
    dish_id: str,
    request: CartQtyUpdate,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> CartResponse:
    payload = await cart_service.add_to_cart(
        session,
        settings,
        auth.user_id,
        dish_id=dish_id,
        qty=request.qty,
        mode="set",
        replace_cart=False,
    )
    return CartResponse.model_validate(payload)


@router.delete("/api/cart/items/{dish_id}", response_model=CartResponse)
async def remove_cart_item(
    dish_id: str,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> CartResponse:
    payload = await cart_service.remove_cart_item(session, settings, auth.user_id, dish_id)
    return CartResponse.model_validate(payload)


@router.delete("/api/cart", response_model=CartResponse)
async def clear_cart(
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> CartResponse:
    payload = await cart_service.clear_cart(session, settings, auth.user_id)
    return CartResponse.model_validate(payload)
