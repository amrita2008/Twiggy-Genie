"""Allergen token normalization for profiles and seed data."""

from __future__ import annotations

from collections.abc import Iterable

# Small synonym map. Phase 2 extends the rules layer with allergen checks.
_ALLERGEN_SYNONYMS: dict[str, str] = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "eggs": "egg",
    "tree nuts": "tree_nut",
    "tree nut": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "milk": "dairy",
    "curd": "dairy",
    "soya": "soy",
    "soybeans": "soy",
    "shellfishes": "shellfish",
    "wheat": "gluten",
}


def normalize_allergen(token: str) -> str:
    """Return a lowercase, trimmed, underscore-separated allergen token."""
    cleaned = " ".join(token.strip().lower().replace("-", " ").replace("_", " ").split())
    if not cleaned:
        return ""
    return _ALLERGEN_SYNONYMS.get(cleaned, cleaned.replace(" ", "_"))


def normalize_allergens(values: Iterable[str]) -> list[str]:
    """Normalize and de-duplicate allergen tokens, preserving first-seen order."""
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = normalize_allergen(str(value))
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result
