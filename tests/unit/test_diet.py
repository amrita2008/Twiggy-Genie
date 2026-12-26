"""Unit tests for every diet and dish-kind combination."""

from __future__ import annotations

import pytest

from app.domain.enums import Diet, DishKind
from app.rules.diet import diet_allows_kind, dish_diet_compatible


@pytest.mark.parametrize(
    ("diet", "kind", "jain_friendly", "vegan_compatible", "expected"),
    [
        (Diet.jain, DishKind.veg, True, True, True),
        (Diet.jain, DishKind.veg, False, True, False),
        (Diet.jain, DishKind.egg, True, False, False),
        (Diet.jain, DishKind.nonveg, True, False, False),
        (Diet.veg, DishKind.veg, False, None, True),
        (Diet.veg, DishKind.veg, True, True, True),
        (Diet.veg, DishKind.egg, False, None, False),
        (Diet.veg, DishKind.nonveg, False, None, False),
        (Diet.vegan, DishKind.veg, False, True, True),
        (Diet.vegan, DishKind.veg, True, False, False),
        (Diet.vegan, DishKind.veg, False, None, False),
        (Diet.vegan, DishKind.egg, False, True, False),
        (Diet.vegan, DishKind.nonveg, False, True, False),
        (Diet.eggetarian, DishKind.veg, False, None, True),
        (Diet.eggetarian, DishKind.egg, False, None, True),
        (Diet.eggetarian, DishKind.nonveg, False, None, False),
        (Diet.nonveg, DishKind.veg, False, None, True),
        (Diet.nonveg, DishKind.egg, False, None, True),
        (Diet.nonveg, DishKind.nonveg, False, None, True),
    ],
)
def test_diet_allows_kind(
    diet: Diet,
    kind: DishKind,
    jain_friendly: bool,
    vegan_compatible: bool | None,
    expected: bool,
) -> None:
    assert (
        diet_allows_kind(
            diet,
            kind,
            jain_friendly=jain_friendly,
            vegan_compatible=vegan_compatible,
        )
        is expected
    )
    assert (
        dish_diet_compatible(
            diet,
            kind.value,
            jain_friendly=jain_friendly,
            vegan_compatible=vegan_compatible,
        )
        is expected
    )


def test_vegan_unknown_compatibility_fails_closed() -> None:
    assert diet_allows_kind(Diet.vegan, "veg", vegan_compatible=None) is False
    assert diet_allows_kind(Diet.vegan, "veg", vegan_compatible=False) is False
    assert diet_allows_kind(Diet.vegan, "veg", vegan_compatible=True) is True


def test_jain_default_is_not_jain_friendly() -> None:
    # Omitting jain_friendly must fail closed for jain users.
    assert diet_allows_kind(Diet.jain, "veg") is False
