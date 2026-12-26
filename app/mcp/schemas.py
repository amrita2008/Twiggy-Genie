"""Typed input and output schemas for the eight MCP tools."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

AllergenInfo = Literal["verified", "unverified"]


class McpDish(BaseModel):
    dish_id: str = Field(description="Stable dish identifier.")
    name: str = Field(description="Dish name.")
    price_inr: int = Field(description="Current database price in INR.")
    spice_level: int = Field(description="Spice level from 0 (mild) to 5 (very spicy).")
    kind: str = Field(description="Dish kind: veg, egg or nonveg.")
    jain_friendly: bool = Field(description="True when the dish is marked Jain friendly.")
    prep_time_min: int = Field(description="Preparation time in minutes.")
    allergen_info: AllergenInfo = Field(description="Allergen data state: verified or unverified.")
    allergens: list[str] | None = Field(
        default=None,
        description="Verified allergen list. Omitted when allergen data is unverified.",
    )
    vegan_compatible: bool | None = Field(
        default=None,
        description=(
            "True when explicitly verified vegan compatible, false when verified not "
            "compatible. Omitted when unknown."
        ),
    )

    @model_serializer(mode="wrap")
    def _omit_absent_optional_fields(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("allergens") is None:
            data.pop("allergens", None)
        if data.get("vegan_compatible") is None:
            data.pop("vegan_compatible", None)
        return data


class McpMenuDish(McpDish):
    safe_for_you: Literal[True] = Field(
        default=True,
        description="Always true: unsafe dishes are removed before output.",
    )


class AppliedProfile(BaseModel):
    diet: str = Field(description="Diet applied to this search.")
    allergens: list[str] = Field(description="Normalized allergens applied to this search.")


class RestaurantSearchResult(BaseModel):
    restaurant_id: str = Field(description="Stable restaurant identifier.")
    name: str = Field(description="Restaurant name.")
    cuisines: list[str] = Field(description="Cuisine labels.")
    rating: float | None = Field(description="Average rating, or null when unknown.")
    is_open: bool = Field(description="Whether the restaurant is open now.")
    distance_km: float = Field(description="Distance from the user's location in kilometres.")
    eta_min: int = Field(description="Estimated delivery time in minutes.")
    matching_dishes: list[McpDish] = Field(
        description="Up to three dishes matching the request and safe for the user."
    )


class SearchRestaurantsOutput(BaseModel):
    results: list[RestaurantSearchResult] = Field(description="Ranked matching restaurants.")
    hidden_for_safety: int = Field(description="Dishes hidden because of diet or allergen rules.")
    hidden_unverified: int = Field(
        description="Dishes hidden because allergen data is unknown and allergens are declared."
    )
    applied_profile: AppliedProfile = Field(description="Profile rules applied to this search.")


class MenuRestaurantInfo(BaseModel):
    id: str = Field(description="Stable restaurant identifier.")
    name: str = Field(description="Restaurant name.")
    is_open: bool = Field(description="Whether the restaurant is open now.")
    eta_min: int = Field(description="Estimated delivery time in minutes.")


class GetMenuOutput(BaseModel):
    restaurant: MenuRestaurantInfo = Field(description="Restaurant summary.")
    dishes: list[McpMenuDish] = Field(description="Menu dishes safe for the authenticated user.")
    hidden_for_safety: int = Field(description="Dishes hidden because of diet or allergen rules.")
    hidden_unverified: int = Field(
        description="Dishes hidden because allergen data is unknown and allergens are declared."
    )


class CartRestaurantInfo(BaseModel):
    id: str = Field(description="Restaurant identifier.")
    name: str = Field(description="Restaurant name.")
    is_open: bool = Field(description="Whether the restaurant is open now.")


class CartItemOutput(BaseModel):
    dish_id: str = Field(description="Dish identifier.")
    name: str = Field(description="Dish name.")
    qty: int = Field(description="Quantity in the cart.")
    unit_price_inr: int = Field(description="Current database unit price in INR.")
    line_total_inr: int = Field(description="Quantity times unit price in INR.")


class CartOutput(BaseModel):
    restaurant: CartRestaurantInfo | None = Field(
        description="Cart restaurant, or null when the cart is empty."
    )
    items: list[CartItemOutput] = Field(description="Cart lines.")
    subtotal_inr: int = Field(description="Cart subtotal in INR.")
    eta_min: int = Field(description="Estimated delivery time in minutes.")
    budget_inr: int = Field(description="Effective user budget in INR.")
    over_budget: bool = Field(description="True when the subtotal is above the budget.")
    high_value: bool = Field(
        description="True when the subtotal requires high-value acknowledgement at placement."
    )
    delivery_address: str = Field(description="Delivery address for this user.")


class PreviewOrderOutput(BaseModel):
    confirmation_id: uuid.UUID = Field(
        description="Single-use confirmation id bound to the unchanged cart."
    )
    expires_at: datetime = Field(description="Confirmation expiry time.")
    summary: str = Field(description="Exact order summary to show to the user.")
    total_inr: int = Field(description="Order total in INR.")
    eta_min: int = Field(description="Estimated delivery time in minutes.")
    delivery_address: str = Field(description="Delivery address for this order.")
    budget_inr: int = Field(description="Effective budget used for this preview.")
    over_budget: bool = Field(description="True when the total is above the budget.")
    amount_over_inr: int = Field(description="Amount over budget in INR, or 0.")
    requires_high_value_ack: bool = Field(
        description="True when place_order needs acknowledge_high_value=true."
    )
    warnings: list[str] = Field(description="Warnings to show to the user.")
    instructions_for_assistant: str = Field(
        description="Required assistant behaviour before placing the order."
    )


class OrderItemOutput(BaseModel):
    dish_id: str = Field(description="Dish identifier.")
    name: str = Field(description="Dish name.")
    qty: int = Field(description="Ordered quantity.")
    unit_price_inr: int = Field(description="Unit price in INR at placement.")
    line_total_inr: int = Field(description="Quantity times unit price in INR.")


class OrderSummary(BaseModel):
    id: uuid.UUID = Field(description="Order identifier.")
    status: str = Field(description="Order status.")
    total_inr: int = Field(description="Order total in INR.")
    eta_min: int = Field(description="Estimated delivery time in minutes.")
    restaurant_name: str = Field(description="Restaurant name.")
    items: list[OrderItemOutput] = Field(description="Ordered items.")


class PlaceOrderOutput(BaseModel):
    order: OrderSummary = Field(description="Placed order.")


class CancelOrderOutput(BaseModel):
    order: OrderSummary = Field(description="Cancelled order with status CANCELLED.")


class OrderEventOutput(BaseModel):
    status: str = Field(description="Order status.")
    at: datetime = Field(description="Time the status was reached.")


class TrackOrderOutput(BaseModel):
    status: str = Field(description="Current simulated order status.")
    eta_minutes_remaining: int = Field(description="Remaining simulated minutes until delivery.")
    history: list[OrderEventOutput] = Field(description="Status history in time order.")
    restaurant_name: str = Field(description="Restaurant name.")
