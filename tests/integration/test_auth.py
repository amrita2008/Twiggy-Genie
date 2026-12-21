"""Integration tests for authentication and token handling."""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.asyncio


async def test_signup_login_logout_and_current_user(app_client: Any) -> None:
    payload = {
        "email": "user@example.com",
        "password": "long-enough-password",
        "profile": {
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget_inr": 500,
        },
    }
    signup = await app_client.post("/api/auth/signup", json=payload)
    assert signup.status_code == 201
    assert signup.json()["email"] == "user@example.com"
    assert "twiggy_session" in signup.cookies

    me = await app_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"

    logout = await app_client.post("/api/auth/logout")
    assert logout.status_code == 200

    after_logout = await app_client.get("/api/profile")
    assert after_logout.status_code == 401

    login = await app_client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "long-enough-password"},
    )
    assert login.status_code == 200
    profile = await app_client.get("/api/profile")
    assert profile.status_code == 200
    assert profile.json()["diet"] == "veg"


async def test_duplicate_email_and_weak_password(app_client: Any) -> None:
    base = {
        "email": "dup@example.com",
        "password": "long-enough-password",
        "profile": {"city": "Pune", "diet": "nonveg", "default_budget_inr": 300},
    }
    first = await app_client.post("/api/auth/signup", json=base)
    assert first.status_code == 201
    second = await app_client.post("/api/auth/signup", json=base)
    assert second.status_code == 409

    weak = await app_client.post(
        "/api/auth/signup",
        json={
            "email": "weak@example.com",
            "password": "password123",
            "profile": {"city": "Pune", "diet": "nonveg", "default_budget_inr": 300},
        },
    )
    assert weak.status_code == 400

    bad_login = await app_client.post(
        "/api/auth/login",
        json={"email": "dup@example.com", "password": "wrong-password-123"},
    )
    assert bad_login.status_code == 401


async def test_bearer_mcp_token_and_revocation(app_client: Any) -> None:
    await app_client.post(
        "/api/auth/signup",
        json={
            "email": "token@example.com",
            "password": "long-enough-password",
            "profile": {"city": "Delhi", "diet": "eggetarian", "default_budget_inr": 700},
        },
    )
    created = await app_client.post("/api/tokens/mcp")
    assert created.status_code == 200
    token = created.json()["token"]
    token_id = created.json()["id"]

    bearer_response = await app_client.get(
        "/api/profile", headers={"Authorization": f"Bearer {token}"}
    )
    assert bearer_response.status_code == 200

    revoked = await app_client.delete(f"/api/tokens/mcp/{token_id}")
    assert revoked.status_code == 200
    after_revoke = await app_client.get(
        "/api/profile", headers={"Authorization": f"Bearer {token}"}
    )
    assert after_revoke.status_code == 401


async def test_token_kind_restriction(app_client: Any) -> None:
    await app_client.post(
        "/api/auth/signup",
        json={
            "email": "kind@example.com",
            "password": "long-enough-password",
            "profile": {"city": "Chennai", "diet": "jain", "default_budget_inr": 400},
        },
    )
    mcp_token = (await app_client.post("/api/tokens/mcp")).json()["token"]
    # An MCP token must not be accepted as a session cookie.
    cookie_response = await app_client.get("/api/profile", cookies={"twiggy_session": mcp_token})
    assert cookie_response.status_code == 401
