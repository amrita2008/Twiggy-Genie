"""Domain rules and pure helpers (diet, allergens, ETA, hours, budget, hashing)."""

from __future__ import annotations

from app.rules.allergen import allergen_allowed, allergen_info, has_allergen_conflict
from app.rules.budget import (
    amount_over_budget,
    effective_budget,
    is_over_budget,
    requires_high_value_ack,
)
from app.rules.cart_hash import compute_cart_hash
from app.rules.diet import diet_allows_kind, dish_diet_compatible
from app.rules.eta import (
    cart_eta_minutes,
    eta_minutes,
    haversine_km,
    median_prep_minutes,
    travel_minutes,
)
from app.rules.hours import is_restaurant_open, is_within_hours, restaurant_is_open

__all__ = [
    "allergen_allowed",
    "allergen_info",
    "amount_over_budget",
    "cart_eta_minutes",
    "compute_cart_hash",
    "diet_allows_kind",
    "dish_diet_compatible",
    "effective_budget",
    "eta_minutes",
    "has_allergen_conflict",
    "haversine_km",
    "is_over_budget",
    "is_restaurant_open",
    "is_within_hours",
    "median_prep_minutes",
    "requires_high_value_ack",
    "restaurant_is_open",
    "travel_minutes",
]
