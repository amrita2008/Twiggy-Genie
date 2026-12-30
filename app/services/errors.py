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


def high_value_ack_mismatch(total_inr: int) -> AppError:
    return AppError(
        "HIGH_VALUE_ACK_MISMATCH",
        "High-value acknowledgement total does not match the order total",
        status_code=403,
        details={"total_inr": total_inr},
    )


def approval_required() -> AppError:
    return AppError(
        "APPROVAL_REQUIRED",
        "Explicit organizer approval is required",
        status_code=403,
    )


def invitation_invalid() -> AppError:
    return AppError("INVITATION_INVALID", "Invalid or expired invitation", status_code=404)


def invitation_expired() -> AppError:
    return AppError("INVITATION_EXPIRED", "Invitation link has expired", status_code=410)


def invitation_revoked() -> AppError:
    return AppError("INVITATION_REVOKED", "Invitation link was revoked", status_code=410)


def group_already_placed(existing_order_id: str) -> AppError:
    return AppError(
        "GROUP_ORDER_ALREADY_PLACED",
        "Group order was already placed",
        status_code=409,
        details={"existing_order_id": existing_order_id},
    )


def budget_exceeded(budget_inr: int, total_inr: int, amount_over_inr: int) -> AppError:
    return AppError(
        "BUDGET_EXCEEDED",
        "Total exceeds the user's stated budget",
        status_code=409,
        details={
            "budget_inr": budget_inr,
            "total_inr": total_inr,
            "amount_over_inr": amount_over_inr,
        },
    )


def evaluation_order_blocked() -> AppError:
    return AppError(
        "EVALUATION_ORDER_BLOCKED",
        "Order placement is blocked in evaluation mode",
        status_code=403,
    )


def order_not_cancellable() -> AppError:
    return AppError(
        "ORDER_NOT_CANCELLABLE",
        "Order cannot be cancelled at this stage",
        status_code=409,
    )
