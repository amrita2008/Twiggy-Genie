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


class GroupOrderRestaurantOutput(BaseModel):
    id: str = Field(description="Restaurant identifier.")
    name: str = Field(description="Restaurant name.")
    city: str = Field(description="Restaurant city.")
    is_open: bool = Field(description="True when the restaurant is open now.")


class GroupOrderParticipantOutput(BaseModel):
    user_id: uuid.UUID = Field(description="Participant user identifier.")
    role: str = Field(description="Participant role: host or participant.")
    label: str = Field(description="Display label such as Host or Participant 2.")
    joined_at: datetime = Field(description="Time the participant joined.")


class GroupOrderItemOutput(BaseModel):
    id: uuid.UUID = Field(description="Group cart item identifier.")
    dish_id: str = Field(description="Dish identifier.")
    dish_name: str = Field(description="Dish name.")
    qty: int = Field(description="Quantity in the group cart.")
    added_by_user_id: uuid.UUID | None = Field(
        default=None, description="User who added this item."
    )
    added_by_label: str | None = Field(
        default=None, description="Display label of the contributing participant."
    )
    unit_price_inr: int = Field(description="Current database unit price in INR.")
    line_total_inr: int = Field(description="Quantity times unit price in INR.")


class GroupOrderInviteOutput(BaseModel):
    token: str = Field(description="Secure invitation token for the group order.")
    expires_at: datetime | None = Field(description="Invitation expiry time.")
    revoked_at: datetime | None = Field(description="Time the link was revoked, if any.")
    url: str = Field(description="Shareable invitation link.")


class GroupOrderTrackingEventOutput(BaseModel):
    status: str = Field(description="Order status at this event.")
    at: datetime = Field(description="Time the status was reached.")


class GroupOrderTrackingOutput(BaseModel):
    order_id: uuid.UUID = Field(description="Placed combined order identifier.")
    status: str = Field(description="Current simulated status of the combined order.")
    eta_min: int = Field(description="Total estimated delivery minutes.")
    eta_minutes_remaining: int = Field(description="Remaining delivery minutes.")
    history: list[GroupOrderTrackingEventOutput] = Field(
        description="Combined order status history in time order."
    )


class CreateGroupOrderOutput(BaseModel):
    group_order_id: uuid.UUID = Field(description="Created group order identifier.")
    token: str = Field(description="Secure invitation token for sharing.")
    status: str = Field(description="Initial group order status.")
    invite_url: str = Field(description="Shareable invitation link for participants.")
    expires_at: datetime | None = Field(description="Invitation link expiry time.")
    restaurant: GroupOrderRestaurantOutput | None = Field(
        default=None, description="Selected restaurant, when one was provided."
    )


class JoinGroupOrderOutput(BaseModel):
    group_order_id: uuid.UUID = Field(description="Joined group order identifier.")
    joined: bool = Field(default=False, description="True when this call joined the group.")
    rejoined: bool = Field(default=False, description="True when a former member rejoined.")
    already_joined: bool = Field(
        default=False, description="True when the user was already an active member."
    )


class GroupOrderViewOutput(BaseModel):
    group_order_id: uuid.UUID = Field(description="Group order identifier.")
    status: str = Field(description="Group order status: active, closed or placed.")
    host_user_id: uuid.UUID = Field(description="Host user identifier.")
    is_host: bool = Field(description="True when the authenticated user is the host.")
    restaurant: GroupOrderRestaurantOutput | None = Field(
        default=None, description="Selected restaurant for this group order."
    )
    participants: list[GroupOrderParticipantOutput] = Field(
        description="Active participants with labels."
    )
    items: list[GroupOrderItemOutput] = Field(
        description="Shared cart items with participant attribution."
    )
    total_inr: int = Field(description="Combined group cart total in INR.")
    order_id: uuid.UUID | None = Field(
        default=None, description="Placed combined order identifier, when placed."
    )
    invite: GroupOrderInviteOutput | None = Field(
        default=None, description="Invitation details, returned only to the host."
    )
    tracking: GroupOrderTrackingOutput | None = Field(
        default=None, description="Combined order tracking status, when placed."
    )
    created_at: datetime = Field(description="Time the group order was created.")


class AddGroupOrderItemOutput(BaseModel):
    group_order_id: uuid.UUID = Field(description="Group order identifier.")
    item_id: uuid.UUID = Field(description="New group cart item identifier.")
    dish_id: str = Field(description="Dish identifier.")
    dish_name: str = Field(description="Dish name.")
    qty: int = Field(description="Quantity added.")
    added: bool = Field(description="True when the item was added.")


class UpdateGroupOrderItemOutput(BaseModel):
    item_id: uuid.UUID = Field(description="Updated group cart item identifier.")
    qty: int = Field(description="New quantity.")
    updated: bool = Field(description="True when the item was updated.")


class RemoveGroupOrderItemOutput(BaseModel):
    removed: bool = Field(description="True when the item was removed.")


class CloseGroupOrderOutput(BaseModel):
    group_order_id: uuid.UUID = Field(description="Group order identifier.")
    status: str = Field(description="New group order status, closed.")


class PreviewGroupOrderOutput(BaseModel):
    group_order_id: uuid.UUID = Field(description="Group order identifier.")
    confirmation_id: uuid.UUID = Field(
        description="Single-use confirmation id bound to the unchanged group cart."
    )
    expires_at: datetime = Field(description="Confirmation expiry time.")
    summary: str = Field(description="Exact group summary to show to the host.")
    subtotal_inr: int = Field(description="Combined group subtotal in INR.")
    total_inr: int = Field(description="Combined group total in INR.")
    eta_min: int = Field(description="Estimated delivery minutes for the combined order.")
    delivery_address: str = Field(description="Delivery address for the combined order.")
    budget_inr: int = Field(description="Effective budget used for this preview.")
    over_budget: bool = Field(description="True when the total is above the budget.")
    amount_over_inr: int = Field(description="Amount over budget in INR, or 0.")
    requires_high_value_ack: bool = Field(
        description="True when placement needs the exact total acknowledgement."
    )
    warnings: list[str] = Field(description="Warnings to show to the host.")
    item_count: int = Field(description="Number of attributed cart lines.")
    participants: int = Field(description="Number of active participants.")
    instructions_for_assistant: str = Field(
        description="Required assistant behaviour before placing the group order."
    )


class GroupOrderPlacedItemOutput(BaseModel):
    dish_id: str = Field(description="Dish identifier.")
    name: str = Field(description="Dish name.")
    qty: int = Field(description="Ordered quantity.")
    unit_price_inr: int = Field(description="Unit price in INR at placement.")
    line_total_inr: int = Field(description="Quantity times unit price in INR.")
    user_id: uuid.UUID | None = Field(
        default=None, description="Participant who contributed this line."
    )


class GroupOrderPlacedOrderOutput(BaseModel):
    id: uuid.UUID = Field(description="Placed combined order identifier.")
    group_order_id: uuid.UUID | None = Field(
        default=None, description="Source group order identifier."
    )
    restaurant_id: str = Field(description="Restaurant identifier.")
    restaurant_name: str = Field(description="Restaurant name.")
    status: str = Field(description="Order status.")
    total_inr: int = Field(description="Combined order total in INR.")
    eta_min: int = Field(description="Estimated delivery minutes.")
    eta_minutes_remaining: int = Field(description="Remaining delivery minutes.")
    delivery_address: str = Field(description="Delivery address.")
    placed_at: datetime = Field(description="Placement time.")
    cancelled_at: datetime | None = Field(description="Cancellation time, if cancelled.")
    items: list[GroupOrderPlacedItemOutput] = Field(
        description="Ordered items with participant attribution."
    )
    history: list[OrderEventOutput] = Field(description="Order status history.")


class PlaceGroupOrderOutput(BaseModel):
    order: GroupOrderPlacedOrderOutput = Field(description="Placed combined order.")
