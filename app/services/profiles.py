"""User profile reads and updates, always scoped by user_id."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Profile
from app.domain.allergens import normalize_allergens
from app.errors import AppError

_UPDATABLE_FIELDS = frozenset(
    {"address", "city", "lat", "lng", "diet", "allergens", "default_budget_inr"}
)
_NON_NULL_FIELDS = frozenset({"city", "diet", "default_budget_inr"})


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> Profile:
    profile = await session.scalar(select(Profile).where(Profile.user_id == user_id))
    if profile is None:
        raise AppError("NOT_FOUND", "Profile not found", status_code=404)
    return profile


async def update_profile(
    session: AsyncSession, user_id: uuid.UUID, updates: dict[str, Any]
) -> Profile:
    profile = await get_profile(session, user_id)
    for field, value in updates.items():
        if field not in _UPDATABLE_FIELDS:
            continue
        if value is None and field in _NON_NULL_FIELDS:
            raise AppError("INVALID_INPUT", f"{field} must not be null", status_code=400)
        if field == "allergens":
            if value is None:
                raise AppError("INVALID_INPUT", "allergens must be a list", status_code=400)
            profile.allergens = normalize_allergens(value)
        elif field == "city":
            profile.city = str(value).strip()
        elif field == "address" and value is not None:
            profile.address = str(value).strip()
        else:
            setattr(profile, field, value)
    await session.commit()
    return profile
