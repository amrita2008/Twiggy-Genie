"""Integration tests for email-based password reset."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.auth.tokens import hash_token
from app.config import Settings
from app.db.models import PasswordResetToken, User
from app.main import create_app
from app.services import email as email_service
from tests.integration.commerce_support import phase2_cleanup, signup_user  # noqa: F401

pytestmark = pytest.mark.asyncio


@asynccontextmanager
async def _email_client(
    settings_factory: Callable[..., Settings], postgres_url: str, **overrides: object
) -> AsyncIterator[AsyncClient]:
    settings = settings_factory(
        database_url=postgres_url,
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="mailer",
        smtp_password="smtp-secret-value",
        smtp_from_email="no-reply@example.com",
        **overrides,
    )
    application = create_app(settings)
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        await application.state.database.dispose()


def _unique_email() -> str:
    return f"p2-reset-{uuid.uuid4().hex}@example.com"


async def _signup(client: AsyncClient, email: str, password: str = "old-password-123") -> None:
    response = await client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": password,
            "profile": {
                "city": "Bengaluru",
                "diet": "veg",
                "allergens": [],
                "default_budget_inr": 500,
            },
        },
    )
    assert response.status_code == 201, response.text


async def _token_for_email(postgres_url: str, email: str) -> list[PasswordResetToken]:
    engine = create_async_engine(postgres_url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            user = await session.scalar(select(User).where(User.email == email))
            assert user is not None
            rows = (
                await session.scalars(
                    select(PasswordResetToken)
                    .where(PasswordResetToken.user_id == user.id)
                    .order_by(PasswordResetToken.created_at, PasswordResetToken.id)
                )
            ).all()
            return list(rows)
    finally:
        await engine.dispose()


def _capture_token(reset_url: str) -> str:
    marker = "token="
    assert marker in reset_url
    return reset_url.split(marker, 1)[1].split("&", 1)[0]


async def test_reset_requires_email_configuration(app_client: AsyncClient) -> None:
    response = await app_client.post(
        "/api/auth/forgot-password", json={"email": _unique_email()}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "EMAIL_NOT_CONFIGURED"


async def test_forgot_password_generic_single_use_and_session_revocation(
    settings_factory: Callable[..., Settings],
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict[str, Any]] = []

    async def fake_send(
        settings: Settings, *, to_email: str, reset_url: str, expires_minutes: int
    ) -> None:
        sent.append(
            {
                "to_email": to_email,
                "reset_url": reset_url,
                "expires_minutes": expires_minutes,
            }
        )

    monkeypatch.setattr(email_service, "send_password_reset_email", fake_send)
    email = _unique_email()

    async with _email_client(settings_factory, postgres_url) as client:
        await _signup(client, email, "old-password-123")
        old_cookie = client.cookies.get("twiggy_session")
        assert old_cookie
        mcp_token = (await client.post("/api/tokens/mcp")).json()["token"]

        unknown = await client.post(
            "/api/auth/forgot-password",
            json={"email": f"p2-unknown-{uuid.uuid4().hex}@example.com"},
        )
        known = await client.post("/api/auth/forgot-password", json={"email": email})
        assert unknown.status_code == 200
        assert known.status_code == 200
        assert unknown.json() == known.json()
        assert known.json()["message"] == (
            "If an account exists for this email, we have sent a password reset link."
        )
        assert len(sent) == 1
        assert sent[0]["to_email"] == email
        assert "/reset-password?token=" in sent[0]["reset_url"]

        plain_token = _capture_token(sent[0]["reset_url"])
        rows = await _token_for_email(postgres_url, email)
        assert len(rows) == 1
        assert rows[0].token_hash == hash_token(plain_token)
        assert plain_token.encode() not in rows[0].token_hash

        # Weak password is rejected and does not consume the request token.
        weak = await client.post(
            "/api/auth/reset-password",
            json={"token": plain_token, "new_password": "short"},
        )
        assert weak.status_code == 400
        assert weak.json()["error"]["code"] == "INVALID_INPUT"

        reset = await client.post(
            "/api/auth/reset-password",
            json={"token": plain_token, "new_password": "brand-new-password-456"},
        )
        assert reset.status_code == 200, reset.text
        assert reset.json() == {"status": "ok"}

        reused = await client.post(
            "/api/auth/reset-password",
            json={"token": plain_token, "new_password": "another-password-789"},
        )
        assert reused.status_code == 400
        assert reused.json()["error"]["code"] == "INVALID_RESET_TOKEN"

        # Existing session cookie and MCP bearer token are invalidated.
        stale_cookie = await client.get("/api/profile", cookies={"twiggy_session": old_cookie})
        assert stale_cookie.status_code == 401
        stale_mcp = await client.get(
            "/api/profile", headers={"Authorization": f"Bearer {mcp_token}"}
        )
        assert stale_mcp.status_code == 401

        old_login = await client.post(
            "/api/auth/login", json={"email": email, "password": "old-password-123"}
        )
        assert old_login.status_code == 401
        new_login = await client.post(
            "/api/auth/login",
            json={"email": email, "password": "brand-new-password-456"},
        )
        assert new_login.status_code == 200


async def test_expired_and_invalid_reset_tokens_are_rejected(
    settings_factory: Callable[..., Settings],
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[str] = []

    async def fake_send(
        settings: Settings, *, to_email: str, reset_url: str, expires_minutes: int
    ) -> None:
        sent.append(reset_url)

    monkeypatch.setattr(email_service, "send_password_reset_email", fake_send)
    email = _unique_email()
    async with _email_client(settings_factory, postgres_url) as client:
        await _signup(client, email)
        assert (
            await client.post("/api/auth/forgot-password", json={"email": email})
        ).status_code == 200
        plain = _capture_token(sent[-1])

        engine = create_async_engine(postgres_url)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                await session.execute(
                    update(PasswordResetToken)
                    .where(PasswordResetToken.token_hash == hash_token(plain))
                    .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
                )
                await session.commit()
        finally:
            await engine.dispose()

        expired = await client.post(
            "/api/auth/reset-password",
            json={"token": plain, "new_password": "brand-new-password-456"},
        )
        assert expired.status_code == 400
        assert expired.json()["error"]["code"] == "INVALID_RESET_TOKEN"

        invalid = await client.post(
            "/api/auth/reset-password",
            json={"token": "not-a-real-token", "new_password": "brand-new-password-456"},
        )
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "INVALID_RESET_TOKEN"


async def test_email_delivery_failure_does_not_pretend_success(
    settings_factory: Callable[..., Settings],
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[str] = []

    async def failing_send(
        settings: Settings, *, to_email: str, reset_url: str, expires_minutes: int
    ) -> None:
        captured.append(reset_url)
        raise email_service.EmailDeliveryError("provider down")

    monkeypatch.setattr(email_service, "send_password_reset_email", failing_send)
    email = _unique_email()
    async with _email_client(settings_factory, postgres_url) as client:
        await _signup(client, email)
        response = await client.post("/api/auth/forgot-password", json={"email": email})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "EMAIL_DELIVERY_FAILED"
        assert "sent" not in response.text.lower()

        plain = _capture_token(captured[-1])
        rows = await _token_for_email(postgres_url, email)
        assert rows[-1].used_at is not None
        reuse = await client.post(
            "/api/auth/reset-password",
            json={"token": plain, "new_password": "brand-new-password-456"},
        )
        assert reuse.status_code == 400


async def test_password_reset_endpoints_are_rate_limited(
    settings_factory: Callable[..., Settings],
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_send(
        settings: Settings, *, to_email: str, reset_url: str, expires_minutes: int
    ) -> None:
        return None

    monkeypatch.setattr(email_service, "send_password_reset_email", fake_send)
    async with _email_client(
        settings_factory, postgres_url, rate_limit_password_reset_per_min=2
    ) as client:
        for _ in range(2):
            response = await client.post(
                "/api/auth/forgot-password", json={"email": _unique_email()}
            )
            assert response.status_code == 200
        blocked = await client.post(
            "/api/auth/forgot-password", json={"email": _unique_email()}
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) >= 1

        for _ in range(2):
            reset = await client.post(
                "/api/auth/reset-password",
                json={"token": "invalid-token", "new_password": "brand-new-password-456"},
            )
            assert reset.status_code == 400
        blocked_reset = await client.post(
            "/api/auth/reset-password",
            json={"token": "invalid-token", "new_password": "brand-new-password-456"},
        )
        assert blocked_reset.status_code == 429
