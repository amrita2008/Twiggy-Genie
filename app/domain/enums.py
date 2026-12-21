"""Canonical domain enums shared by models, services and tests."""

from __future__ import annotations

from enum import StrEnum


class Diet(StrEnum):
    veg = "veg"
    vegan = "vegan"
    jain = "jain"
    eggetarian = "eggetarian"
    nonveg = "nonveg"


class DishKind(StrEnum):
    veg = "veg"
    egg = "egg"
    nonveg = "nonveg"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
