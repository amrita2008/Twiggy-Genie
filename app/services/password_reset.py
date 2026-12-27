"""Password reset token issuance, validation and password update."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password, password_policy_error
from app.auth.tokens import generate_token, hash_token
from app.config import Settings
from app.db.models import ApiToken, PasswordResetToken, User
from app.errors import AppError
from app.services import email as email_service

GENERIC_RESET_MESSAGE = (
    "If an account exists for this email, we have sent a password reset link."
)


def _invalid_reset_token() -> AppError:
    return AppError(
        "INVALID_RESET_TOKEN",
        "This password reset link is invalid or has expired.",
        status_code=400,
    )


async def request_password_reset(
    session: AsyncSession,
    settings: Settings,
    *,
    email: str,
) -> None:
    """Create a single-use reset token and email it when the user exists."""
    if not email_service.email_configured(settings):
        raise AppError(
            "EMAIL_NOT_CONFIGURED",
            "Password reset email is not configured",
            status_code=503,
        )

    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized_email))
    if user is None:
        return

    now = datetime.now(UTC)
    plain = generate_token()
    row = PasswordResetToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=hash_token(plain),
        expires_at=now + timedelta(minutes=settings.password_reset_ttl_min),
    )
    # Older unused links stop working when a new link is requested.
    await session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    session.add(row)
    await session.commit()

    reset_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={plain}"
    try:
        await email_service.send_password_reset_email(
            settings,
            to_email=user.email,
            reset_url=reset_url,
            expires_minutes=settings.password_reset_ttl_min,
        )
    except email_service.EmailDeliveryError:
        # Mark the undelivered token used so it can never become valid later.
        await session.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.id == row.id)
            .values(used_at=datetime.now(UTC))
        )
        await session.commit()
        raise AppError(
            "EMAIL_DELIVERY_FAILED",
            "Could not send the password reset email. Try again later.",
            status_code=503,
        ) from None


async def reset_password(
    session: AsyncSession,
    *,
    token: str,
    new_password: str,
) -> None:
    """Validate a reset token, update the password and revoke all sessions."""
    policy_error = password_policy_error(new_password)
    if policy_error is not None:
        raise AppError("INVALID_INPUT", policy_error, status_code=400)

    cleaned = token.strip()
    if not cleaned:
        raise _invalid_reset_token()

    now = datetime.now(UTC)
    row = await session.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_token(cleaned))
        .with_for_update()
    )
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise _invalid_reset_token()

    user = await session.get(User, row.user_id)
    if user is None:
        raise _invalid_reset_token()

    user.password_hash = hash_password(new_password)
    row.used_at = now
    await session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.id != row.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    # Invalidate every existing session, MCP and eval token for this user.
    await session.execute(
        update(ApiToken)
        .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await session.commit()
