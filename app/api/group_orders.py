"""Group ordering REST endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.commerce_schemas import OrderResponse
from app.auth.dependencies import CurrentAuth
from app.db.session import Database
from app.dependencies import AppSettings, DbSession, get_database
from app.services import group_orders as group_order_service

router = APIRouter(tags=["group_orders"])


class GroupOrderRestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    is_open: bool


class GroupOrderInviteResponse(BaseModel):
    token: str
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    url: str


class CreateGroupOrderRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, min_length=1, max_length=64)
    city: str | None = Field(default=None, min_length=1, max_length=80)


class CreateGroupOrderResponse(BaseModel):
    group_order_id: uuid.UUID
    token: str
    status: str
    host_user_id: uuid.UUID
    created_at: datetime
    token_expires_at: datetime | None = None
    invite_url: str
    restaurant: GroupOrderRestaurantResponse | None = None


class JoinGroupOrderRequest(BaseModel):
    token: str = Field(min_length=1)


class JoinGroupOrderResponse(BaseModel):
    group_order_id: uuid.UUID
    joined: bool = False
    rejoined: bool = False
    already_joined: bool = False


class GroupOrderItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    qty: int
    added_by_user_id: uuid.UUID | None
    added_by_label: str | None = None
    unit_price_inr: int
    line_total_inr: int
    spice_level: int
    kind: str


class GroupOrderParticipantResponse(BaseModel):
    user_id: uuid.UUID
    role: str
    label: str
    joined_at: datetime


class GroupOrderTrackingEventResponse(BaseModel):
    status: str
    at: datetime


class GroupOrderTrackingResponse(BaseModel):
    order_id: uuid.UUID
    status: str
    eta_min: int
    eta_minutes_remaining: int
    history: list[GroupOrderTrackingEventResponse]


class GroupOrderResponse(BaseModel):
    group_order_id: uuid.UUID
    status: str
    host_user_id: uuid.UUID
    is_host: bool
    participants: list[GroupOrderParticipantResponse]
    items: list[GroupOrderItemResponse]
    total_inr: int
    restaurant: GroupOrderRestaurantResponse | None = None
    invite: GroupOrderInviteResponse | None = None
    tracking: GroupOrderTrackingResponse | None = None
    created_at: datetime
    order_id: uuid.UUID | None = None


class UpdateGroupRestaurantRequest(BaseModel):
    restaurant_id: str = Field(min_length=1, max_length=64)
    city: str | None = Field(default=None, min_length=1, max_length=80)


class UpdateGroupRestaurantResponse(BaseModel):
    group_order_id: uuid.UUID
    restaurant: GroupOrderRestaurantResponse


class AddGroupItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=64)
    qty: int = Field(default=1, ge=1, le=20)


class UpdateGroupItemRequest(BaseModel):
    qty: int = Field(ge=1, le=20)


class PreviewGroupOrderRequest(BaseModel):
    budget_inr: int | None = Field(default=None, ge=1, le=100000)


class PreviewGroupOrderResponse(BaseModel):
    group_order_id: uuid.UUID
    confirmation_id: uuid.UUID
    expires_at: datetime
    summary: str
    subtotal_inr: int
    total_inr: int
    eta_min: int
    delivery_address: str
    budget_inr: int
    over_budget: bool
    amount_over_inr: int
    requires_high_value_ack: bool
    warnings: list[str]
    item_count: int
    participants: int
    instructions_for_assistant: str


class PlaceGroupOrderRequest(BaseModel):
    confirmation_id: uuid.UUID
    approve: bool = False
    acknowledge_high_value_total_inr: int | None = Field(default=None, ge=1)


@router.post("/api/group-orders", response_model=CreateGroupOrderResponse)
async def create_group_order(
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
    request: CreateGroupOrderRequest | None = None,
) -> CreateGroupOrderResponse:
    result = await group_order_service.create_group_order(
        session,
        settings,
        auth.user_id,
        restaurant_id=request.restaurant_id if request is not None else None,
        city=request.city if request is not None else None,
    )
    return CreateGroupOrderResponse(**result)


@router.post("/api/group-orders/join", response_model=JoinGroupOrderResponse)
async def join_group_order(
    request: JoinGroupOrderRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> JoinGroupOrderResponse:
    result = await group_order_service.join_group_order(
        session, settings, request.token, auth.user_id
    )
    return JoinGroupOrderResponse(**result)


@router.get("/api/group-orders/{group_id}", response_model=GroupOrderResponse)
async def get_group_order(
    group_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> GroupOrderResponse:
    result = await group_order_service.get_group_order(session, settings, group_id, auth.user_id)
    return GroupOrderResponse(**result)


@router.patch("/api/group-orders/{group_id}", response_model=UpdateGroupRestaurantResponse)
async def update_group_restaurant(
    group_id: uuid.UUID,
    request: UpdateGroupRestaurantRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> UpdateGroupRestaurantResponse:
    result = await group_order_service.set_group_restaurant(
        session,
        settings,
        group_id,
        auth.user_id,
        request.restaurant_id,
        city=request.city,
    )
    return UpdateGroupRestaurantResponse(**result)


@router.post("/api/group-orders/{group_id}/invite", response_model=GroupOrderInviteResponse)
async def rotate_group_invite(
    group_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> GroupOrderInviteResponse:
    result = await group_order_service.rotate_group_invite(
        session, settings, group_id, auth.user_id
    )
    return GroupOrderInviteResponse(**result)


@router.delete("/api/group-orders/{group_id}/invite", response_model=dict)
async def revoke_group_invite(
    group_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> dict[str, Any]:
    return await group_order_service.revoke_group_invite(
        session, settings, group_id, auth.user_id
    )


@router.post("/api/group-orders/{group_id}/items", response_model=dict)
async def add_group_item(
    group_id: uuid.UUID,
    request: AddGroupItemRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> dict[str, Any]:
    return await group_order_service.add_group_item(
        session, settings, group_id, auth.user_id, request.dish_id, request.qty
    )


@router.patch("/api/group-orders/{group_id}/items/{item_id}", response_model=dict)
async def update_group_item(
    group_id: uuid.UUID,
    item_id: uuid.UUID,
    request: UpdateGroupItemRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> dict[str, Any]:
    return await group_order_service.update_group_item(
        session, settings, group_id, auth.user_id, item_id, request.qty
    )


@router.delete("/api/group-orders/{group_id}/items/{item_id}", response_model=dict)
async def remove_group_item(
    group_id: uuid.UUID,
    item_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> dict[str, Any]:
    return await group_order_service.remove_group_item(
        session, settings, group_id, auth.user_id, item_id
    )


@router.post("/api/group-orders/{group_id}/close", response_model=dict)
async def close_group_order(
    group_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> dict[str, Any]:
    return await group_order_service.close_group_order(session, settings, group_id, auth.user_id)


@router.post("/api/group-orders/{group_id}/preview", response_model=PreviewGroupOrderResponse)
async def preview_group_order(
    group_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
    request: PreviewGroupOrderRequest | None = None,
) -> PreviewGroupOrderResponse:
    budget_inr = request.budget_inr if request is not None else None
    result = await group_order_service.preview_group_order(
        session, settings, group_id, auth.user_id, budget_inr
    )
    return PreviewGroupOrderResponse(**result)


@router.post("/api/group-orders/{group_id}/place", response_model=OrderResponse)
async def place_group_order(
    group_id: uuid.UUID,
    request: PlaceGroupOrderRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> OrderResponse:
    result = await group_order_service.place_group_order(
        session,
        settings,
        group_id,
        auth.user_id,
        request.confirmation_id,
        approve=request.approve,
        acknowledge_high_value_total_inr=request.acknowledge_high_value_total_inr,
    )
    return OrderResponse.model_validate(result)


@router.get("/api/group-orders/{group_id}/stream")
async def stream_group_order(
    group_id: uuid.UUID,
    request: Request,
    auth: CurrentAuth,
    settings: AppSettings,
    database: Annotated[Database, Depends(get_database)],
) -> StreamingResponse:
    async with database.session_factory() as session:
        await group_order_service.track_group_order(session, settings, group_id, auth.user_id)

    return StreamingResponse(
        group_order_service.stream_group_events(
            database,
            settings,
            group_id,
            auth.user_id,
            is_disconnected=request.is_disconnected,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
