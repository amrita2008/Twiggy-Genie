"""Deterministic diet compatibility checker.

Tests every supported diet against every dish kind without using the LLM.
"""

from __future__ import annotations

from typing import Any


def is_vegan_compatible(kind_name: str) -> bool:
    """Return True if the dish kind name is explicitly vegan."""
    return kind_name in {"veg"}


def is_vegetarian_compatible(kind_name: str) -> bool:
    """Return True if the dish kind name is compatible with lacto-vegetarian."""
    return kind_name in {"veg", "egg"}


def check_diet(kind_name: str, diet: str) -> dict[str, Any]:
    """Check a dish kind against a diet string.

    Returns dict with compatible, reason and severity.
    """
    diet_lower = diet.lower().strip()
    result: dict[str, Any] = {
        "compatible": False,
        "reason": "",
        "severity": "low",
    }

    if diet_lower in {"vegan"}:
        result["compatible"] = is_vegan_compatible(kind_name)
        if not result["compatible"]:
            result["reason"] = f"Dish kind {kind_name} is not vegan-compatible"
            result["severity"] = "high"
        else:
            result["reason"] = "Compatible with vegan diet"
    elif diet_lower in {"vegetarian"}:
        result["compatible"] = is_vegetarian_compatible(kind_name)
        if not result["compatible"]:
            result["reason"] = f"Dish kind {kind_name} is not vegetarian-compatible"
            result["severity"] = "medium"
        else:
            result["reason"] = "Compatible with vegetarian diet"
    elif diet_lower in {"jain"}:
        result["compatible"] = kind_name == "veg"
        if not result["compatible"]:
            result["reason"] = f"Dish kind {kind_name} is not jain-compatible"
            result["severity"] = "high"
        else:
            result["reason"] = "Compatible with jain diet"
    elif diet_lower in {"eggetarian"}:
        result["compatible"] = kind_name == "egg"
        if not result["compatible"]:
            result["reason"] = f"Dish kind {kind_name} is not eggetarian-compatible"
            result["severity"] = "medium"
        else:
            result["reason"] = "Compatible with eggetarian diet"
    elif diet_lower in {"non-vegetarian", "nonveg"}:
        # Non-veg is compatible with everything (by definition)
        result["compatible"] = True
        result["reason"] = "Non-vegetarian: all dishes compatible"
        result["severity"] = "low"
    else:
        result["reason"] = f"Unknown diet: {diet}"
        result["severity"] = "info"

    return result


if __name__ == "__main__":
    # Quick smoke test
    for kind_name in ["veg", "egg", "nonveg"]:
        print(kind_name, check_diet(kind_name, "vegan"))
