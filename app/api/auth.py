"""Signup, login and logout endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response
from fastapi import status as http_status

from app.api.schemas import (
    CurrentUserResponse,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    PasswordResetRequestResponse,
    ProfileResponse,
    ResetPasswordRequest,
    SignupRequest,
    SignupResponse,
    StatusResponse,
)
from app.auth import service as auth_service
from app.auth.dependencies import SESSION_COOKIE_NAME, CurrentAuth
from app.config import Settings
from app.db.models import User
from app.dependencies import AppSettings, DbSession
from app.errors import AppError
from app.services import password_reset as password_reset_service
from app.services import profiles as profile_service

router = APIRouter(tags=["auth"])


def _use_partitioned_cookie(settings: Settings) -> bool:
    # Cross-site deployments (Vercel frontend, Render API) need a cookie that
    # browsers accept when third-party cookies are blocked (for example Chrome
    # Incognito). Partitioned cookies (CHIPS) stay HttpOnly and Secure.
    return settings.is_prod and settings.cookie_samesite == "none"


def _append_partitioned(response: Response) -> None:
    # Starlette rejects its partitioned flag below Python 3.14. Add the CHIPS
    # attribute to the Set-Cookie header directly; Secure and SameSite=None are
    # already present in production.
    for index, (name, value) in enumerate(response.raw_headers):
        if name == b"set-cookie" and b"partitioned" not in value.lower():
            response.raw_headers[index] = (name, value + b"; Partitioned")


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.is_prod,
        samesite=settings.cookie_samesite,
        path="/",
    )
    if _use_partitioned_cookie(settings):
        _append_partitioned(response)


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.is_prod,
        samesite=settings.cookie_samesite,
    )
    if _use_partitioned_cookie(settings):
        _append_partitioned(response)


@router.post(
    "/api/auth/signup", status_code=http_status.HTTP_201_CREATED, response_model=SignupResponse
)
async def signup(
    payload: SignupRequest,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> SignupResponse:
    profile_in = payload.profile
    user, issued = await auth_service.signup(
        session,
        settings,
        email=str(payload.email),
        password=payload.password,
        address=profile_in.address,
        city=profile_in.city,
        lat=profile_in.lat,
        lng=profile_in.lng,
        diet=profile_in.diet,
        allergens=profile_in.allergens,
        default_budget_inr=profile_in.default_budget_inr,
    )
    set_session_cookie(response, issued.token, settings)
    profile = await profile_service.get_profile(session, user.id)
    return SignupResponse(
        user_id=user.id,
        email=user.email,
        profile=ProfileResponse.model_validate(profile),
    )


@router.post("/api/auth/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> LoginResponse:
    user, issued = await auth_service.login(
        session, settings, email=str(payload.email), password=payload.password
    )
    set_session_cookie(response, issued.token, settings)
    return LoginResponse(user_id=user.id, email=user.email)


@router.get("/api/auth/me", response_model=CurrentUserResponse)
async def current_user(session: DbSession, auth: CurrentAuth) -> CurrentUserResponse:
    user = await session.get(User, auth.user_id)
    if user is None:
        raise AppError("NOT_FOUND", "User not found", status_code=404)
    return CurrentUserResponse(user_id=user.id, email=user.email)


@router.post("/api/auth/logout", response_model=StatusResponse)
async def logout(
    response: Response,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> StatusResponse:
    await auth_service.logout(session, auth)
    clear_session_cookie(response, settings)
    return StatusResponse(status="ok")


@router.post("/api/auth/forgot-password", response_model=PasswordResetRequestResponse)
async def forgot_password(
    payload: ForgotPasswordRequest,
    session: DbSession,
    settings: AppSettings,
) -> PasswordResetRequestResponse:
    await password_reset_service.request_password_reset(
        session, settings, email=str(payload.email)
    )
    return PasswordResetRequestResponse(
        status="ok", message=password_reset_service.GENERIC_RESET_MESSAGE
    )


@router.post("/api/auth/reset-password", response_model=StatusResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> StatusResponse:
    await password_reset_service.reset_password(
        session, token=payload.token, new_password=payload.new_password
    )
    clear_session_cookie(response, settings)
    return StatusResponse(status="ok")
