"""Profile read and update endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas import ProfileResponse, ProfileUpdate
from app.auth.dependencies import CurrentAuth
from app.dependencies import DbSession
from app.services import profiles as profile_service

router = APIRouter(tags=["profile"])


@router.get("/api/profile", response_model=ProfileResponse)
async def get_profile(session: DbSession, auth: CurrentAuth) -> ProfileResponse:
    profile = await profile_service.get_profile(session, auth.user_id)
    return ProfileResponse.model_validate(profile)


@router.put("/api/profile", response_model=ProfileResponse)
async def update_profile(
    payload: ProfileUpdate, session: DbSession, auth: CurrentAuth
) -> ProfileResponse:
    updates = payload.model_dump(exclude_unset=True)
    profile = await profile_service.update_profile(session, auth.user_id, updates)
    return ProfileResponse.model_validate(profile)
