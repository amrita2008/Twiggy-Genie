"""Suggestion endpoint — time-of-day and weather-aware."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas import SuggestionResponse
from app.auth.dependencies import CurrentAuth
from app.dependencies import AppSettings, DbSession
from app.services import profiles as profile_service
from app.services import suggest as suggest_service

router = APIRouter(tags=["suggestions"])


@router.get("/api/suggestions", response_model=SuggestionResponse)
async def get_suggestions(
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> SuggestionResponse:
    """Return time-of-day and weather-aware dish suggestions."""
    profile = await profile_service.get_profile(session, auth.user_id)
    payload = await suggest_service.get_suggestions(
        session,
        settings,
        auth.user_id,
        diet=profile.diet.value if hasattr(profile.diet, "value") else str(profile.diet),
        allergens=list(profile.allergens or []),
        budget_inr=profile.default_budget_inr,
    )
    return SuggestionResponse.model_validate(payload)
