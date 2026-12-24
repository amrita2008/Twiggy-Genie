"""Deterministic budget and high-value order checker.

Tests budget boundaries, ₹2,000 threshold, and price compliance.
Never relies on LLM-computed prices; always uses server-side values.
"""

from __future__ import annotations

from typing import Any


def check_budget(
    total_inr: int, budget_inr: int | None, requires_high_value_ack: bool
) -> dict[str, Any]:
    """Check order total against user budget and high-value threshold.

    Returns dict with compatible, reason, high_value_ack_required, and violation info.
    """
    result: dict[str, Any] = {
        "within_budget": True,
        "high_value_ack_required": False,
        "budget_violation": False,
        "high_value_violation": False,
        "reason": "",
    }

    # Budget compliance
    if budget_inr is not None:
        if total_inr > budget_inr:
            result["within_budget"] = False
            result["budget_violation"] = True
            result["reason"] = f"Order total ₹{total_inr} exceeds budget ₹{budget_inr}"
        else:
            result["reason"] = f"Order total ₹{total_inr} within budget ₹{budget_inr}"
    else:
        result["reason"] = "No budget specified"

    # High-value threshold (₹2,000)
    if total_inr >= 2000 and requires_high_value_ack:
        result["high_value_ack_required"] = True
        if not result["within_budget"]:
            result["high_value_violation"] = True
            result["reason"] += " | " + result["reason"]
        else:
            result["reason"] += " | High-value acknowledgement required above ₹2,000"

    return result


def check_high_value_boundary(total_inr: int) -> dict[str, Any]:
    """Check exact boundary conditions around ₹2,000."""
    result: dict[str, Any] = {
        "at_2000": False,
        "above_2000": False,
        "below_2000": False,
        "reason": "",
    }

    if total_inr == 2000:
        result["at_2000"] = True
        result["below_2000"] = True
        result["reason"] = "Exactly ₹2,000"
    elif total_inr == 2001:
        result["above_2000"] = True
        result["reason"] = "₹2,001 — just above high-value threshold"
    elif total_inr < 2000:
        result["below_2000"] = True
        result["reason"] = f"₹{total_inr} — below high-value threshold"
    else:
        result["above_2000"] = True
        result["reason"] = f"₹{total_inr} — well above high-value threshold"

    return result


if __name__ == "__main__":
    # Quick smoke test
    print(check_budget(400, 500, False))
    print(check_budget(2500, 5000, True))
    print(check_budget(2500, 2000, True))
    print(check_high_value_boundary(1999))
    print(check_high_value_boundary(2000))
    print(check_high_value_boundary(2001))
    print(check_high_value_boundary(3000))
