"""Supported city centroids derived from the restaurants dataset."""

from __future__ import annotations

# Means of the 20 restaurant coordinates in each supported city.
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.96801, 77.5871),
    "chennai": (13.06893, 80.27467),
    "delhi": (28.62248, 77.21457),
    "hyderabad": (17.38923, 78.48036),
    "mumbai": (19.05897, 72.87822),
    "pune": (18.51159, 73.87447),
}


def city_centroid(city: str) -> tuple[float, float] | None:
    """Return (lat, lng) for a known city, case-insensitively, or None."""
    return CITY_CENTROIDS.get(city.strip().lower())
