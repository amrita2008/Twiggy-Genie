"""Authentication and token business logic."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthContext
from app.auth.passwords import hash_password, password_policy_error, verify_password
from app.auth.tokens import generate_token, hash_token
from app.config import Settings
from app.db.models import ApiToken, Profile, User
from app.domain.allergens import normalize_allergens
from app.domain.cities import city_centroid
from app.domain.enums import Diet
from app.errors import AppError


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str
    token_id: uuid.UUID
    expires_at: datetime


def _invalid_credentials() -> AppError:
    return AppError(
        "UNAUTHENTICATED",
        "Invalid credentials",
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def _issue_token(
    session: AsyncSession, *, user_id: uuid.UUID, kind: str, ttl_hours: int
) -> IssuedToken:
    plain = generate_token()
    row = ApiToken(
        id=uuid.uuid4(),
        user_id=user_id,
        token_hash=hash_token(plain),
        kind=kind,
        expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
    )
    session.add(row)
    return IssuedToken(token=plain, token_id=row.id, expires_at=row.expires_at)


async def signup(
    session: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    address: str | None,
    city: str,
    lat: float | None,
    lng: float | None,
    diet: Diet,
    allergens: list[str],
    default_budget_inr: int,
) -> tuple[User, IssuedToken]:
    policy_error = password_policy_error(password)
    if policy_error is not None:
        raise AppError("INVALID_INPUT", policy_error, status_code=400)

    normalized_email = email.strip().lower()
    existing = await session.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        raise AppError("EMAIL_TAKEN", "Email is already registered", status_code=409)

    user = User(
        id=uuid.uuid4(),
        email=normalized_email,
        password_hash=hash_password(password),
        is_eval=False,
    )
    profile = Profile(
        user_id=user.id,
        address=address.strip() if address is not None else None,
        city=city.strip(),
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=normalize_allergens(allergens),
        default_budget_inr=default_budget_inr,
    )
    session.add(user)
    await session.flush()
    session.add(profile)
    await session.flush()
    issued = await _issue_token(
        session, user_id=user.id, kind="session", ttl_hours=settings.session_ttl_hours
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError("EMAIL_TAKEN", "Email is already registered", status_code=409) from exc
    return user, issued


async def login(
    session: AsyncSession, settings: Settings, *, email: str, password: str
) -> tuple[User, IssuedToken]:
    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(user.password_hash, password):
        raise _invalid_credentials()
    issued = await _issue_token(
        session, user_id=user.id, kind="session", ttl_hours=settings.session_ttl_hours
    )
    await session.commit()
    return user, issued


async def logout(session: AsyncSession, auth: AuthContext) -> None:
    await session.execute(
        update(ApiToken)
        .where(ApiToken.id == auth.token_id, ApiToken.user_id == auth.user_id)
        .values(revoked_at=datetime.now(UTC))
    )
    await session.commit()


async def create_eval_token(
    session: AsyncSession,
    settings: Settings,
    *,
    diet: Diet,
    allergens: list[str],
    city: str,
    budget: int,
) -> IssuedToken:
    normalized_city = city.strip()
    centroid = city_centroid(normalized_city)
    lat, lng = centroid if centroid is not None else (None, None)
    user = User(
        id=uuid.uuid4(),
        email=f"eval-{uuid.uuid4()}@eval.invalid",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_eval=True,
    )
    profile = Profile(
        user_id=user.id,
        address=normalized_city,
        city=normalized_city,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=normalize_allergens(allergens),
        default_budget_inr=budget,
    )
    session.add(user)
    await session.flush()
    session.add(profile)
    await session.flush()
    issued = await _issue_token(
        session, user_id=user.id, kind="eval", ttl_hours=settings.eval_token_ttl_hours
    )
    await session.commit()
    return issued


async def issue_mcp_token(
    session: AsyncSession, settings: Settings, *, user_id: uuid.UUID
) -> IssuedToken:
    issued = await _issue_token(
        session, user_id=user_id, kind="mcp", ttl_hours=settings.session_ttl_hours
    )
    await session.commit()
    return issued


async def revoke_mcp_token(
    session: AsyncSession, *, user_id: uuid.UUID, token_id: uuid.UUID
) -> None:
    result = await session.execute(
        update(ApiToken)
        .where(
            ApiToken.id == token_id,
            ApiToken.user_id == user_id,
            ApiToken.kind == "mcp",
            ApiToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    if not getattr(result, "rowcount", 0):
        await session.rollback()
        raise AppError("NOT_FOUND", "Token not found", status_code=404)
    await session.commit()
