"""Diet compatibility helpers."""

from __future__ import annotations

from app.domain.enums import Diet


def diet_allows_kind(
    diet: Diet,
    kind: str,
    *,
    jain_friendly: bool = False,
    vegan_compatible: bool | None = None,
) -> bool:
    """Return whether a dish is allowed for a user diet.

    Jain is the strictest vegetarian diet, vegan requires explicit verified
    compatibility, and unknown vegan compatibility fails closed.
    """
    kind_value = str(kind)
    if diet is Diet.jain:
        return kind_value == "veg" and jain_friendly
    if diet is Diet.veg:
        return kind_value == "veg"
    if diet is Diet.vegan:
        # Never infer vegan compatibility from veg_type alone.
        return kind_value == "veg" and vegan_compatible is True
    if diet is Diet.eggetarian:
        return kind_value in {"veg", "egg"}
    return True


def dish_diet_compatible(
    diet: Diet,
    kind: str,
    *,
    jain_friendly: bool = False,
    vegan_compatible: bool | None = None,
) -> bool:
    """Named alias used by services and tests."""
    return diet_allows_kind(
        diet,
        kind,
        jain_friendly=jain_friendly,
        vegan_compatible=vegan_compatible,
    )
