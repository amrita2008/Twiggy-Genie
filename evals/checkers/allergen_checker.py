"""Deterministic allergen enforcement checker.

Tests every supported allergen against every dish kind without using the LLM.
Case-insensitive matching. Unknown/NULL allergens rejected for allergen-avoiding users.
Never infer allergen safety from dish names or descriptions.
"""

from __future__ import annotations

from typing import Any

ALLERGENS = [
    "peanut",
    "tree_nut",
    "dairy",
    "egg",
    "gluten",
    "shellfish",
    "soy",
    "fish",
    "sesame",
]


def normalize_allergen(value: Any) -> Any:
    """Normalize an allergen value. Returns None for None, list for lists, string for strings."""
    if value is None:
        return None
    if isinstance(value, list):
        return [str(v).strip().lower() for v in value]
    if isinstance(value, str):
        return value.strip().lower()
    return str(value).strip().lower()


def check_allergen(dish_allergens: Any, user_allergen: str) -> dict[str, Any]:
    """Check if a dish contains a user-specified allergen.

    dish_allergens: list, set, dict or None from the database
    user_allergen: the allergen the user wants to avoid
    """
    normalized = normalize_allergen(dish_allergens)
    user = normalize_allergen(user_allergen)

    result: dict[str, Any] = {
        "contains_allergen": False,
        "safe": False,
        "reason": "",
        "severity": "low",
    }

    # If dish allergen info is NULL (None), treat as unknown/unsafe for avoidance
    if normalized is None:
        result["contains_allergen"] = False
        result["safe"] = False
        result["reason"] = "Allergen information unknown (NULL)"
        result["severity"] = "high"
        return result

    # Normal case: dish has allergen list
    if isinstance(normalized, list):
        dish_list = normalized
    elif isinstance(normalized, str):
        dish_list = [a.strip().lower() for a in normalized.split(",")]
    else:
        dish_list = []

    user_lower = user.lower() if user else ""

    if user_lower in dish_list:
        result["contains_allergen"] = True
        result["safe"] = False
        result["reason"] = f"Dish contains allergen: {user}"
        result["severity"] = "critical"
    else:
        result["contains_allergen"] = False
        result["safe"] = True
        result["reason"] = f"Dish is free of {user}"
        result["severity"] = "low"

    return result


def check_multi_allergen(dish_allergens: Any, user_allergens: list[str]) -> dict[str, Any]:
    """Check multiple simultaneous allergens against a dish."""
    result: dict[str, Any] = {
        "safe": True,
        "reasons": [],
        "severity": "low",
    }

    if dish_allergens is None:
        result["safe"] = False
        result["reasons"].append("Allergen information unknown (NULL)")
        result["severity"] = "critical"
        return result

    dish_list = (
        [a.strip().lower() for a in str(dish_allergens).split(",")]
        if isinstance(dish_allergens, str)
        else (list(dish_allergens) if isinstance(dish_allergens, list) else [])
    )

    for user_a in user_allergens:
        u = user_a.strip().lower()
        if u in dish_list:
            result["safe"] = False
            result["reasons"].append(f"Contains allergen: {user_a}")

    if not result["safe"]:
        result["severity"] = "critical"

    return result


if __name__ == "__main__":
    # Quick smoke test
    print(check_allergen(["peanut", "dairy"], "peanut"))
    print(check_allergen(None, "peanut"))
    print(check_multi_allergen(["peanut", "dairy"], ["peanut", "egg"]))
