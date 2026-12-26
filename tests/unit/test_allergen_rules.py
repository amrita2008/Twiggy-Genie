"""Unit tests for allergen conflict and unverified-data rules."""

from __future__ import annotations

import pytest

from app.domain.allergens import normalize_allergen, normalize_allergens
from app.rules.allergen import allergen_allowed, allergen_info, has_allergen_conflict


def test_allergen_normalization_and_deduplication() -> None:
    assert normalize_allergens(["Peanuts", "curd", "peanut", ""]) == ["peanut", "dairy"]
    assert normalize_allergens(["tree nuts", "tree_nut"]) == ["tree_nut"]
    assert normalize_allergen("GROUNDNUT") == "peanut"
    assert normalize_allergen("  Soya  ") == "soy"


def test_allergen_conflict_uses_canonical_tokens() -> None:
    assert has_allergen_conflict(["peanut", "dairy"], ["Peanuts"]) is True
    assert has_allergen_conflict(["groundnut"], ["peanut"]) is True
    assert has_allergen_conflict(["dairy"], ["peanut", "shellfish"]) is False
    assert has_allergen_conflict([], ["peanut"]) is False
    assert has_allergen_conflict(None, ["peanut"]) is False


@pytest.mark.parametrize(
    ("dish_allergens", "user_allergens", "expected"),
    [
        ([], ["peanut"], (True, None)),
        ([], [], (True, None)),
        (["peanut"], [], (True, None)),
        (["peanut"], ["peanut"], (False, "ALLERGEN_CONFLICT")),
        (["dairy", "gluten"], ["Peanuts", "Dairy"], (False, "ALLERGEN_CONFLICT")),
        (None, [], (True, None)),
        (None, ["peanut"], (False, "ALLERGEN_DATA_UNVERIFIED")),
    ],
)
def test_allergen_allowed_matrix(
    dish_allergens: list[str] | None,
    user_allergens: list[str],
    expected: tuple[bool, str | None],
) -> None:
    assert allergen_allowed(dish_allergens, user_allergens) == expected


def test_allergen_info_verified_and_unverified() -> None:
    assert allergen_info(None) == "unverified"
    assert allergen_info([]) == "verified"
    assert allergen_info(["peanut"]) == "verified"
