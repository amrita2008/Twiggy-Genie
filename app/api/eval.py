"""Evaluation token contract endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas import EvalTokenRequest, EvalTokenResponse
from app.auth import service as auth_service
from app.dependencies import AppSettings, DbSession
from app.errors import AppError

router = APIRouter(tags=["eval"])


@router.post("/api/eval/token", response_model=EvalTokenResponse)
async def create_eval_token(
    payload: EvalTokenRequest,
    session: DbSession,
    settings: AppSettings,
) -> EvalTokenResponse:
    if not settings.eval_token_enabled:
        raise AppError("NOT_FOUND", "Not found", status_code=404)
    issued = await auth_service.create_eval_token(
        session,
        settings,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
    )
    return EvalTokenResponse(token=issued.token)
