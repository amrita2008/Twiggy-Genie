"""Pydantic request and response models for commerce endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.enums import Diet


class DishBrief(BaseModel):
    dish_id: str
    name: str
    price_inr: int
    spice_level: int
    kind: str
    jain_friendly: bool
    prep_time_min: int
    allergen_info: Literal["verified", "unverified"]
    allergens: list[str] | None = None
    vegan_compatible: bool | None = None
    description_clean: str | None = None


class MenuDish(DishBrief):
    safe_for_you: bool = True


class AppliedProfile(BaseModel):
    diet: Diet
    allergens: list[str]


class RestaurantResult(BaseModel):
    restaurant_id: str
    name: str
    cuisines: list[str]
    rating: float | None
    is_open: bool
    distance_km: float
    eta_min: int
    description_clean: str | None = None
    matching_dishes: list[DishBrief]


class SearchAvailability(BaseModel):
    city_restaurant_count: int
    matching_restaurant_count: int
    open_matching_count: int
    closed_matching_count: int
    all_matching_closed: bool
    next_opening_at: datetime | None = None


class SearchResponse(BaseModel):
    results: list[RestaurantResult]
    hidden_for_safety: int
    hidden_unverified: int
    applied_profile: AppliedProfile
    availability: SearchAvailability


class MenuRestaurant(BaseModel):
    id: str
    name: str
    is_open: bool
    eta_min: int
    description_clean: str | None = None


class MenuResponse(BaseModel):
    restaurant: MenuRestaurant
    dishes: list[MenuDish]
    hidden_for_safety: int
    hidden_unverified: int


class CartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=64)
    # Bounds are checked by the cart service after dish, restaurant, diet,
    # allergen and cart-restaurant checks to match the domain check order.
    qty: int = 1
    mode: Literal["add", "set"] = "add"
    replace_cart: bool = False


class CartQtyUpdate(BaseModel):
    qty: int


class CartRestaurantInfo(BaseModel):
    id: str
    name: str
    is_open: bool


class CartItemResponse(BaseModel):
    dish_id: str
    name: str
    qty: int
    unit_price_inr: int
    line_total_inr: int


class CartResponse(BaseModel):
    restaurant: CartRestaurantInfo | None
    items: list[CartItemResponse]
    subtotal_inr: int
    eta_min: int
    budget_inr: int
    over_budget: bool
    high_value: bool
    delivery_address: str


class PreviewRequest(BaseModel):
    budget_inr: int | None = Field(default=None, ge=1, le=100000)


class PreviewResponse(BaseModel):
    confirmation_id: uuid.UUID
    expires_at: datetime
    summary: str
    total_inr: int
    eta_min: int
    delivery_address: str
    over_budget: bool
    amount_over_inr: int
    budget_inr: int
    requires_high_value_ack: bool
    warnings: list[str]
    instructions_for_assistant: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: uuid.UUID
    acknowledge_high_value: bool = False


class OrderItemResponse(BaseModel):
    dish_id: str
    name: str
    qty: int
    unit_price_inr: int
    line_total_inr: int
    user_id: uuid.UUID | None = None


class OrderEventResponse(BaseModel):
    status: str
    at: datetime


class OrderResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    status: str
    total_inr: int
    eta_min: int
    eta_minutes_remaining: int
    delivery_address: str
    placed_at: datetime
    cancelled_at: datetime | None
    items: list[OrderItemResponse]
    history: list[OrderEventResponse]
    group_order_id: uuid.UUID | None = None
