"""Preferences endpoint — derived from user's order history."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas import PreferencesResponse
from app.auth.dependencies import CurrentAuth
from app.dependencies import DbSession
from app.services import preferences as preference_service

router = APIRouter(tags=["preferences"])


@router.get("/api/preferences", response_model=PreferencesResponse)
async def get_preferences(
    session: DbSession,
    auth: CurrentAuth,
) -> PreferencesResponse:
    """Return frequently ordered dishes and restaurants for the authenticated user."""
    payload = await preference_service.get_preferences(session, auth.user_id)
    return PreferencesResponse.model_validate(payload)
