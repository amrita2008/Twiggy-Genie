from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import AppError, error_response


class _ValidationPayload(BaseModel):
    count: int
    password: str


def test_error_response_shape() -> None:
    payload = error_response("ALLERGEN_CONFLICT", "Dish contains a declared allergen")
    assert payload == {
        "error": {
            "code": "ALLERGEN_CONFLICT",
            "message": "Dish contains a declared allergen",
            "details": {},
        }
    }


def test_error_response_with_details() -> None:
    payload = error_response("CART_EMPTY", "Cart is empty", {"items": 0})
    assert payload["error"]["details"] == {"items": 0}


def test_app_error_defaults_and_overrides() -> None:
    default_error = AppError("INVALID_INPUT", "Bad input")
    assert default_error.status_code == 400
    assert default_error.code == "INVALID_INPUT"
    assert default_error.message == "Bad input"
    assert default_error.details == {}

    custom_error = AppError(
        "DIET_CONFLICT",
        "Dish is not allowed for your diet",
        status_code=403,
        details={"dish_id": "d1"},
    )
    assert custom_error.status_code == 403
    assert custom_error.details == {"dish_id": "d1"}
    assert str(custom_error) == "Dish is not allowed for your diet"


def test_validation_errors_use_envelope_and_do_not_echo_input(app: FastAPI) -> None:
    @app.post("/_test_validate")
    async def _test_validate(payload: _ValidationPayload) -> dict[str, int]:
        return {"count": payload.count}

    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(
        "/_test_validate",
        json={"count": "not-a-number", "password": "s3cr3t-password-value"},
    )

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "INVALID_INPUT"
    assert body["error"]["message"] == "Request validation failed"
    errors = body["error"]["details"]["errors"]
    assert errors
    assert errors[0]["loc"] == ["body", "count"]
    assert set(errors[0]) == {"loc", "msg", "type"}
    assert "s3cr3t-password-value" not in response.text


def test_http_exception_uses_standard_envelope(app: FastAPI) -> None:
    @app.get("/_test_forbidden")
    async def _test_forbidden() -> dict[str, str]:
        raise HTTPException(status_code=403, detail="Forbidden for test")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/_test_forbidden")

    assert response.status_code == 403
    assert response.json() == {
        "error": {"code": "FORBIDDEN", "message": "Forbidden for test", "details": {}}
    }


def test_app_error_uses_standard_envelope(app: FastAPI) -> None:
    @app.get("/_test_app_error")
    async def _test_app_error() -> dict[str, str]:
        raise AppError(
            "DIET_CONFLICT",
            "Dish is not allowed for your diet",
            status_code=403,
            details={"dish_id": "d1"},
        )

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/_test_app_error")

    assert response.status_code == 403
    assert response.json() == {
        "error": {
            "code": "DIET_CONFLICT",
            "message": "Dish is not allowed for your diet",
            "details": {"dish_id": "d1"},
        }
    }
