"""Allergen normalization and safety checks."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from app.domain.allergens import normalize_allergen, normalize_allergens

AllergenInfo = Literal["verified", "unverified"]

__all__ = [
    "AllergenInfo",
    "allergen_allowed",
    "allergen_info",
    "has_allergen_conflict",
    "normalize_allergen",
    "normalize_allergens",
]


def allergen_info(dish_allergens: Iterable[str] | None) -> AllergenInfo:
    """Return ``unverified`` when allergen data is unknown (NULL)."""
    return "unverified" if dish_allergens is None else "verified"


def has_allergen_conflict(
    dish_allergens: Iterable[str] | None,
    user_allergens: Iterable[str],
) -> bool:
    """Return True when normalized dish and user allergen sets intersect."""
    if dish_allergens is None:
        return False
    dish_set = set(normalize_allergens(list(dish_allergens)))
    user_set = set(normalize_allergens(list(user_allergens)))
    return bool(dish_set & user_set)


def allergen_allowed(
    dish_allergens: Iterable[str] | None,
    user_allergens: Iterable[str],
) -> tuple[bool, str | None]:
    """Return ``(allowed, error_code)`` for a dish and user allergens.

    Users with declared allergens never receive dishes with unknown data.
    Users without declared allergens can see unverified dishes as a warning.
    """
    user_tokens = normalize_allergens(list(user_allergens))
    if not user_tokens:
        return True, None
    if dish_allergens is None:
        return False, "ALLERGEN_DATA_UNVERIFIED"
    if has_allergen_conflict(dish_allergens, user_tokens):
        return False, "ALLERGEN_CONFLICT"
    return True, None
