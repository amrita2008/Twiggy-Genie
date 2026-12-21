"""Integration tests for the evaluation token endpoint."""

from __future__ import annotations

import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.main import create_app

pytestmark = pytest.mark.asyncio


async def test_eval_token_disabled_by_default(app_client: AsyncClient) -> None:
    response = await app_client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert response.status_code == 404


async def test_eval_token_contract_and_vegan(postgres_url: str) -> None:
    os.environ["DATABASE_URL"] = postgres_url
    os.environ["EVAL_TOKEN_ENABLED"] = "true"
    get_settings.cache_clear()
    application = create_app()
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/eval/token",
            json={
                "diet": "vegan",
                "allergens": ["soy"],
                "city": "Bengaluru",
                "budget": 700,
            },
        )
        assert response.status_code == 200
        token = response.json()["token"]
        assert isinstance(token, str) and len(token) >= 32

        profile = await client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        assert profile.status_code == 200
        body = profile.json()
        assert body["diet"] == "vegan"
        assert body["allergens"] == ["soy"]
        assert body["city"] == "Bengaluru"

    get_settings.cache_clear()
    os.environ.pop("EVAL_TOKEN_ENABLED", None)


async def test_eval_token_invalid_input(postgres_url: str) -> None:
    os.environ["DATABASE_URL"] = postgres_url
    os.environ["EVAL_TOKEN_ENABLED"] = "true"
    get_settings.cache_clear()
    application = create_app()
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "", "budget": 0},
        )
        assert response.status_code == 422 or response.status_code == 400
    get_settings.cache_clear()
    os.environ.pop("EVAL_TOKEN_ENABLED", None)
