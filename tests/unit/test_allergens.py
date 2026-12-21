"""Unit tests for allergen normalization."""

from __future__ import annotations

from app.domain.allergens import normalize_allergens


def test_allergen_normalization_and_deduplication() -> None:
    assert normalize_allergens(["Peanuts", "curd", "peanut", ""]) == ["peanut", "dairy"]
    assert normalize_allergens(["tree nuts", "tree_nut"]) == ["tree_nut"]
