"""Delivery ETA and distance helpers.

Formula: max(prep_time_min) + ceil(distance_km * 4) + 3.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable

EARTH_RADIUS_KM = 6371.0
TRAVEL_MINUTES_PER_KM = 4
ETA_BUFFER_MIN = 3


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometres between two coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    a = min(1.0, max(0.0, a))
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def travel_minutes(distance_km: float) -> int:
    """Convert distance to travel minutes using the fixed speed constant."""
    if distance_km <= 0:
        return 0
    return math.ceil(distance_km * TRAVEL_MINUTES_PER_KM)


def eta_minutes(prep_time_min: int, distance_km: float) -> int:
    """ETA for one dish: prep time + travel time + buffer."""
    return prep_time_min + travel_minutes(distance_km) + ETA_BUFFER_MIN


def cart_eta_minutes(prep_times: Iterable[int], distance_km: float) -> int:
    """ETA for a cart: the slowest dish prep time + travel time + buffer."""
    values = list(prep_times)
    slowest_prep = max(values) if values else 0
    return slowest_prep + travel_minutes(distance_km) + ETA_BUFFER_MIN


def median_prep_minutes(prep_times: Iterable[int]) -> int:
    """Restaurant median prep time used when no cart exists yet."""
    values = list(prep_times)
    if not values:
        return 0
    return round(statistics.median(values))
