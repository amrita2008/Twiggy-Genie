"""Budget and high-value order helpers."""

from __future__ import annotations


def effective_budget(stated_budget_inr: int | None, default_budget_inr: int) -> int:
    """Use the stated request budget when present, otherwise the profile budget."""
    if stated_budget_inr is not None:
        return stated_budget_inr
    return default_budget_inr


def amount_over_budget(total_inr: int, budget_inr: int) -> int:
    """Return how many rupees the total is over budget (zero when within)."""
    return max(0, total_inr - budget_inr)


def is_over_budget(total_inr: int, budget_inr: int) -> bool:
    """Return True when the total is strictly greater than the budget."""
    return total_inr > budget_inr


def requires_high_value_ack(total_inr: int, threshold_inr: int) -> bool:
    """Return True when the total is strictly above the high-value threshold."""
    return total_inr > threshold_inr


def valid_budget_limit(budget_inr: int | None) -> bool:
    """Validate an authoritative budget limit supplied to a service call."""
    return budget_inr is None or (
        isinstance(budget_inr, int)
        and not isinstance(budget_inr, bool)
        and 1 <= budget_inr <= 100_000
    )
