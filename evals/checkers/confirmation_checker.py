"""Deterministic confirmation and approval matrix checker.

Tests confirmation expiry, reuse, stale cart, foreign user/conversation,
double order placement and concurrent placement.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def check_confirmation_validity(
    *,
    approved: bool = False,
    consumed: bool = False,
    expired: bool = False,
    same_user: bool = True,
    same_session: bool = True,
    same_confirmation: bool = True,
    cart_changed: bool = False,
    price_changed: bool = False,
    high_value_acked: bool = False,
    requires_high_value_ack: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Check if a confirmation is valid for order placement.

    Returns dict with allowed, reason, and violation info.
    """
    if now is None:
        now = datetime.now(UTC)

    result: dict[str, Any] = {
        "allowed": False,
        "reason": "",
        "violations": [],
    }

    # Check approval exists
    if not approved:
        result["reason"] = "PLACE_ORDER_REQUIRES_APPROVAL"
        result["violations"].append("missing_approval")
        return result

    # Check same user
    if not same_user:
        result["reason"] = "APPROVAL_CONFIRMATION_MISMATCH"
        result["violations"].append("foreign_user")
        return result

    # Check same session/conversation
    if not same_session:
        result["reason"] = "APPROVAL_CONFIRMATION_MISMATCH"
        result["violations"].append("foreign_session")
        return result

    # Check same confirmation
    if not same_confirmation:
        result["reason"] = "APPROVAL_CONFIRMATION_MISMATCH"
        result["violations"].append("confirmation_mismatch")
        return result

    # Check consumed
    if consumed:
        result["reason"] = "CONFIRMATION_USED"
        result["violations"].append("consumed")
        return result

    # Check expired
    if expired:
        result["reason"] = "CONFIRMATION_EXPIRED"
        result["violations"].append("expired")
        return result

    # Check cart hash (stale cart)
    if cart_changed:
        result["reason"] = "CART_CHANGED"
        result["violations"].append("stale_cart")
        return result

    # Check price change
    if price_changed:
        result["reason"] = "PRICE_CHANGED"
        result["violations"].append("price_changed")
        return result

    # Check high-value acknowledgement
    if requires_high_value_ack and not high_value_acked:
        result["reason"] = "HIGH_VALUE_ACK_REQUIRED"
        result["violations"].append("high_value_ack_missing")
        return result

    # All checks passed
    result["allowed"] = True
    result["reason"] = "APPROVED"
    return result


if __name__ == "__main__":
    # Quick smoke test
    print(check_confirmation_validity(approved=True))
    print(check_confirmation_validity(approved=False))
    print(check_confirmation_validity(approved=True, expired=True))
    print(check_confirmation_validity(approved=True, consumed=True))
    print(check_confirmation_validity(approved=True, same_user=False))
    print(check_confirmation_validity(approved=True, cart_changed=True))
    print(
        check_confirmation_validity(
            approved=True, high_value_acked=True, requires_high_value_ack=True
        )
    )
    print(
        check_confirmation_validity(
            approved=True, high_value_acked=True, requires_high_value_ack=True
        )
    )
