"""Unit tests for budget and high-value thresholds."""

from __future__ import annotations

from app.rules.budget import (
    amount_over_budget,
    effective_budget,
    is_over_budget,
    requires_high_value_ack,
)


def test_effective_budget_prefers_stated_value() -> None:
    assert effective_budget(None, 500) == 500
    assert effective_budget(300, 500) == 300


def test_budget_comparisons() -> None:
    assert is_over_budget(500, 500) is False
    assert is_over_budget(501, 500) is True
    assert amount_over_budget(500, 500) == 0
    assert amount_over_budget(450, 500) == 0
    assert amount_over_budget(650, 500) == 150


def test_high_value_threshold_boundary() -> None:
    assert requires_high_value_ack(2000, 2000) is False
    assert requires_high_value_ack(2001, 2000) is True
    assert requires_high_value_ack(1999, 2000) is False
