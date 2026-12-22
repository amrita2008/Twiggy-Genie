"""Order preview, placement, history, cancellation and SSE endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.api.commerce_schemas import (
    OrderResponse,
    PlaceOrderRequest,
    PreviewRequest,
    PreviewResponse,
)
from app.auth.dependencies import CurrentAuth
from app.db.session import Database
from app.dependencies import AppSettings, DbSession, get_database
from app.services import orders as order_service

router = APIRouter(tags=["orders"])


@router.post("/api/orders/preview", response_model=PreviewResponse)
async def preview_order(
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
    request: PreviewRequest | None = None,
) -> PreviewResponse:
    budget_inr = request.budget_inr if request is not None else None
    payload = await order_service.preview_order(
        session,
        settings,
        auth.user_id,
        budget_inr=budget_inr,
    )
    return PreviewResponse.model_validate(payload)


@router.post("/api/orders", response_model=OrderResponse)
async def place_order(
    request: PlaceOrderRequest,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> OrderResponse:
    payload = await order_service.place_order(
        session,
        settings,
        auth.user_id,
        request.confirmation_id,
        acknowledge_high_value=request.acknowledge_high_value,
    )
    return OrderResponse.model_validate(payload)


@router.get("/api/orders", response_model=list[OrderResponse])
async def list_orders(
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> list[OrderResponse]:
    payloads = await order_service.list_orders(session, settings, auth.user_id)
    return [OrderResponse.model_validate(payload) for payload in payloads]


@router.get("/api/orders/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> OrderResponse:
    payload = await order_service.get_order(session, settings, auth.user_id, order_id)
    return OrderResponse.model_validate(payload)


@router.post("/api/orders/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> OrderResponse:
    payload = await order_service.cancel_order(session, settings, auth.user_id, order_id)
    return OrderResponse.model_validate(payload)


@router.get("/api/orders/{order_id}/stream")
async def stream_order(
    order_id: uuid.UUID,
    request: Request,
    auth: CurrentAuth,
    settings: AppSettings,
    database: Annotated[Database, Depends(get_database)],
) -> StreamingResponse:
    async with database.session_factory() as session:
        await order_service.get_order(session, settings, auth.user_id, order_id)

    return StreamingResponse(
        order_service.stream_order_events(
            database,
            settings,
            auth.user_id,
            order_id,
            is_disconnected=request.is_disconnected,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
