"""Restaurant search and menu REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.commerce_schemas import MenuResponse, SearchResponse
from app.auth.dependencies import CurrentAuth
from app.dependencies import DbSession
from app.services import profiles as profile_service
from app.services import restaurants as restaurant_service

router = APIRouter(tags=["restaurants"])


@router.get("/api/restaurants", response_model=SearchResponse)
async def search_restaurants(
    session: DbSession,
    auth: CurrentAuth,
    query: str | None = Query(default=None, max_length=200),
    cuisine: str | None = Query(default=None, max_length=80),
    veg_only: bool = False,
    max_price_inr: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_min: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    include_closed: bool = False,
    city: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=10, ge=1, le=25),
    offset: int = Query(default=0, ge=0),
    page: int | None = Query(default=None, ge=1),
) -> SearchResponse:
    profile = await profile_service.get_profile(session, auth.user_id)
    effective_offset = (page - 1) * limit if page is not None else offset
    payload = await restaurant_service.search_restaurants(
        session,
        profile,
        query=query,
        cuisine=cuisine,
        veg_only=veg_only,
        max_price_inr=max_price_inr,
        min_rating=min_rating,
        max_eta_min=max_eta_min,
        min_spice=min_spice,
        max_spice=max_spice,
        include_closed=include_closed,
        limit=limit,
        offset=effective_offset,
        city=city,
    )
    return SearchResponse.model_validate(payload)


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
async def get_menu(
    restaurant_id: str,
    session: DbSession,
    auth: CurrentAuth,
) -> MenuResponse:
    profile = await profile_service.get_profile(session, auth.user_id)
    payload = await restaurant_service.get_menu(session, profile, restaurant_id)
    return MenuResponse.model_validate(payload)
