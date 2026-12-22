"""Service-layer AppError factories for commerce rules."""

from __future__ import annotations

from typing import Any

from app.errors import AppError


def not_found(message: str = "Resource not found") -> AppError:
    return AppError("NOT_FOUND", message, status_code=404)


def invalid_input(message: str = "Invalid input") -> AppError:
    return AppError("INVALID_INPUT", message, status_code=400)


def restaurant_closed() -> AppError:
    return AppError("RESTAURANT_CLOSED", "Restaurant is closed", status_code=403)


def diet_conflict() -> AppError:
    return AppError("DIET_CONFLICT", "Dish is not compatible with your diet", status_code=403)


def allergen_conflict() -> AppError:
    return AppError("ALLERGEN_CONFLICT", "Dish contains a declared allergen", status_code=403)


def allergen_data_unverified() -> AppError:
    return AppError(
        "ALLERGEN_DATA_UNVERIFIED",
        "Dish allergen data is unverified",
        status_code=403,
    )


def allergen_error(code: str | None) -> AppError:
    if code == "ALLERGEN_DATA_UNVERIFIED":
        return allergen_data_unverified()
    return allergen_conflict()


def cart_restaurant_mismatch() -> AppError:
    return AppError(
        "CART_RESTAURANT_MISMATCH",
        "Cart contains items from another restaurant",
        status_code=409,
    )


def cart_empty() -> AppError:
    return AppError("CART_EMPTY", "Cart is empty", status_code=409)


def confirmation_not_found() -> AppError:
    return AppError("CONFIRMATION_NOT_FOUND", "Confirmation not found", status_code=404)


def confirmation_expired() -> AppError:
    return AppError("CONFIRMATION_EXPIRED", "Confirmation has expired", status_code=409)


def confirmation_used(details: dict[str, Any] | None = None) -> AppError:
    return AppError(
        "CONFIRMATION_USED",
        "Confirmation was already used",
        status_code=409,
        details=details,
    )


def confirmation_cart_changed() -> AppError:
    return AppError(
        "CONFIRMATION_CART_CHANGED",
        "Cart changed after preview",
        status_code=409,
    )


def high_value_ack_required() -> AppError:
    return AppError(
        "HIGH_VALUE_ACK_REQUIRED",
        "High-value acknowledgement is required",
        status_code=403,
    )


def order_not_cancellable() -> AppError:
    return AppError(
        "ORDER_NOT_CANCELLABLE",
        "Order cannot be cancelled at this stage",
        status_code=409,
    )
