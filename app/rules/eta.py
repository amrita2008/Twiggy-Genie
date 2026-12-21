"""Delivery ETA helpers."""

from __future__ import annotations

import math


def travel_minutes(distance_km: float) -> int:
    return math.ceil(distance_km * 4)


def eta_minutes(prep_time_min: int, distance_km: float) -> int:
    return prep_time_min + travel_minutes(distance_km) + 3
