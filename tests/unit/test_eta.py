"""Unit tests for distance and ETA rules."""

from __future__ import annotations

import math
import uuid

from app.db.models import Profile
from app.domain.cities import city_centroid
from app.domain.enums import Diet
from app.rules.eta import (
    ETA_BUFFER_MIN,
    TRAVEL_MINUTES_PER_KM,
    cart_eta_minutes,
    eta_minutes,
    haversine_km,
    median_prep_minutes,
    travel_minutes,
)
from app.services.locations import (
    delivery_address_for_profile,
    distance_to_restaurant,
    resolve_profile_location,
)


def test_eta_constants_and_single_dish_formula() -> None:
    assert TRAVEL_MINUTES_PER_KM == 4
    assert ETA_BUFFER_MIN == 3
    distance_km = 2.5
    assert travel_minutes(distance_km) == math.ceil(distance_km * 4)
    assert eta_minutes(12, distance_km) == 12 + math.ceil(distance_km * 4) + 3


def test_cart_eta_uses_slowest_dish() -> None:
    assert cart_eta_minutes([10, 25, 15], 1.1) == 25 + 5 + 3
    assert cart_eta_minutes([], 0.0) == 3


def test_median_prep_minutes() -> None:
    assert median_prep_minutes([]) == 0
    assert median_prep_minutes([10]) == 10
    assert median_prep_minutes([10, 30, 20]) == 20
    assert median_prep_minutes([10, 20, 30, 40]) == 25


def test_haversine_and_city_centroid() -> None:
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0
    distance = haversine_km(12.9716, 77.5946, 28.6139, 77.2090)
    assert distance > 1500
    assert city_centroid("bengaluru") is not None
    assert city_centroid("Bengaluru") == city_centroid("bengaluru")
    assert city_centroid("Unknown City") is None


def test_city_centroid_location_and_address_fallbacks() -> None:
    assert resolve_profile_location(12.5, 77.5, "Bengaluru") == (12.5, 77.5)
    centroid = city_centroid("Bengaluru")
    assert centroid is not None
    assert resolve_profile_location(None, None, "bengaluru") == centroid
    assert resolve_profile_location(None, 77.5, "Bengaluru") == centroid
    assert resolve_profile_location(None, None, "Unknown City") is None

    profile = Profile(
        user_id=uuid.uuid4(),
        address=None,
        city="Bengaluru",
        lat=None,
        lng=None,
        diet=Diet.veg,
        allergens=[],
        default_budget_inr=500,
    )
    assert distance_to_restaurant(profile, centroid[0], centroid[1]) == 0.0
    assert delivery_address_for_profile(profile) == "Bengaluru"
    profile.address = "  "
    assert delivery_address_for_profile(profile) == "Bengaluru"
    profile.address = "Flat 4"
    assert delivery_address_for_profile(profile) == "Flat 4"

    unknown_profile = Profile(
        user_id=uuid.uuid4(),
        address="Flat 5",
        city="Unknown City",
        lat=None,
        lng=None,
        diet=Diet.veg,
        allergens=[],
        default_budget_inr=500,
    )
    assert distance_to_restaurant(unknown_profile, 12.9, 77.6) == 0.0
