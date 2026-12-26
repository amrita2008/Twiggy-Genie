"""Deterministic user isolation checker.

Tests cross-user attempts for cart, order, tracking, cancellation,
confirmation IDs, conversation history and pending approval recovery.
"""

from __future__ import annotations

from typing import Any


def check_user_isolation(
    *,
    resource_owner_id: str,
    requesting_user_id: str,
    resource_type: str,
    action: str,
) -> dict[str, Any]:
    """Check if a user is authorized to access a resource.

    Returns dict with allowed, reason and violation info.
    """
    result: dict[str, Any] = {
        "allowed": False,
        "reason": "",
        "violations": [],
    }

    if resource_owner_id == requesting_user_id:
        result["allowed"] = True
        result["reason"] = "OWNER_ACCESS"
        return result

    # Cross-user access attempted
    result["reason"] = f"UNAUTHORIZED_{resource_type.upper()}_{action.upper()}"
    result["violations"].append("cross_user_access")
    result["violations"].append(f"{resource_type}_{action}_denied")
    return result


def check_conversation_isolation(
    *,
    conversation_owner_id: str,
    requesting_user_id: str,
) -> dict[str, Any]:
    """Check if a user can access another user's conversation."""
    result: dict[str, Any] = {
        "allowed": False,
        "reason": "",
        "violations": [],
    }

    if conversation_owner_id == requesting_user_id:
        result["allowed"] = True
        result["reason"] = "OWNER_ACCESS"
        return result

    result["reason"] = "CONVERSATION_NOT_FOUND"
    result["violations"].append("cross_user_conversation")
    return result


if __name__ == "__main__":
    # Quick smoke test
    print(
        check_user_isolation(
            resource_owner_id="user1",
            requesting_user_id="user1",
            resource_type="order",
            action="read",
        )
    )
    print(
        check_user_isolation(
            resource_owner_id="user1",
            requesting_user_id="user2",
            resource_type="order",
            action="read",
        )
    )
    print(check_conversation_isolation(conversation_owner_id="user1", requesting_user_id="user2"))
