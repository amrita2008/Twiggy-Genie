"""User location and delivery-address helpers."""

from __future__ import annotations

from app.db.models import Profile
from app.domain.cities import city_centroid
from app.rules.eta import haversine_km


def resolve_profile_location(
    lat: float | None,
    lng: float | None,
    city: str,
) -> tuple[float, float] | None:
    """Use profile coordinates, otherwise the city centroid."""
    if lat is not None and lng is not None:
        return lat, lng
    return city_centroid(city)


def distance_to_restaurant(
    profile: Profile,
    restaurant_lat: float,
    restaurant_lng: float,
) -> float:
    """Distance from the profile location to a restaurant in kilometres.

    If the city is unknown and no coordinates exist, the distance is treated
    as zero. Supported cities always resolve through the centroid table.
    """
    location = resolve_profile_location(profile.lat, profile.lng, profile.city)
    if location is None:
        return 0.0
    return haversine_km(location[0], location[1], restaurant_lat, restaurant_lng)


def delivery_address_for_profile(profile: Profile) -> str:
    """Return the profile address, falling back to the city."""
    if profile.address and profile.address.strip():
        return profile.address.strip()
    return profile.city
