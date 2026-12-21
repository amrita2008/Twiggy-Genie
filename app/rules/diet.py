"""Diet compatibility helpers."""

from __future__ import annotations

from app.domain.enums import Diet

# Hierarchy: jain ⊂ veg ⊂ eggetarian ⊂ nonveg. Vegan is separate and strict.
VEGAN_FORBIDDEN_ALLERGENS: frozenset[str] = frozenset()  # allergen layer independent


def diet_allows_kind(diet: Diet, kind: str, *, jain_friendly: bool = False) -> bool:
    if diet is Diet.jain:
        return kind == "veg" and jain_friendly
    if diet is Diet.veg:
        return kind == "veg"
    if diet is Diet.vegan:
        # Vegan compatibility is tracked separately; kind alone is not enough.
        return kind == "veg"
    if diet is Diet.eggetarian:
        return kind in {"veg", "egg"}
    return True
