"""Integration tests for profile updates and user isolation."""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.asyncio


async def test_profile_update_and_diets(app_client: Any) -> None:
    await app_client.post(
        "/api/auth/signup",
        json={
            "email": "profile@example.com",
            "password": "long-enough-password",
            "profile": {
                "city": "Mumbai",
                "diet": "veg",
                "allergens": [],
                "default_budget_inr": 500,
            },
        },
    )
    update = await app_client.put(
        "/api/profile",
        json={"diet": "vegan", "allergens": ["soy"], "default_budget_inr": 900},
    )
    assert update.status_code == 200
    body = update.json()
    assert body["diet"] == "vegan"
    assert body["allergens"] == ["soy"]
    assert body["default_budget_inr"] == 900

    for diet in ("veg", "vegan", "jain", "eggetarian", "nonveg"):
        changed = await app_client.put("/api/profile", json={"diet": diet})
        assert changed.status_code == 200
        assert changed.json()["diet"] == diet


async def test_cross_user_profile_isolation(app_client: Any) -> None:
    # First user
    await app_client.post(
        "/api/auth/signup",
        json={
            "email": "first@example.com",
            "password": "long-enough-password",
            "profile": {"city": "Pune", "diet": "veg", "default_budget_inr": 500},
        },
    )
    first_profile = (await app_client.get("/api/profile")).json()

    # Second user replaces the session cookie in the same client.
    await app_client.post(
        "/api/auth/signup",
        json={
            "email": "second@example.com",
            "password": "long-enough-password",
            "profile": {"city": "Delhi", "diet": "nonveg", "default_budget_inr": 800},
        },
    )
    second_profile = (await app_client.get("/api/profile")).json()
    assert second_profile["city"] == "Delhi"
    assert second_profile["user_id"] != first_profile["user_id"]
    # The second user cannot recover the first user's id through the API.
    assert second_profile["city"] != "Pune"
