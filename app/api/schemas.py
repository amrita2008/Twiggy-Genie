"""Pydantic request and response schemas for the REST API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.domain.enums import Diet


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    address: str | None
    city: str
    lat: float | None
    lng: float | None
    diet: Diet
    allergens: list[str]
    default_budget_inr: int


class SignupProfile(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str = Field(min_length=1, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=20)
    default_budget_inr: int = Field(default=500, gt=0, le=100000)


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    profile: SignupProfile


class SignupResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    profile: ProfileResponse


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class LoginResponse(BaseModel):
    user_id: uuid.UUID
    email: str


class CurrentUserResponse(BaseModel):
    user_id: uuid.UUID
    email: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class PasswordResetRequestResponse(BaseModel):
    status: str
    message: str


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, min_length=1, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: Diet | None = None
    # None is rejected by the service so a restriction is never cleared silently.
    allergens: list[str] | None = Field(default=None, max_length=20)
    default_budget_inr: int | None = Field(default=None, gt=0, le=100000)


class EvalTokenRequest(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = Field(min_length=1, max_length=60)
    budget: int = Field(ge=1, le=100000)


class EvalTokenResponse(BaseModel):
    token: str


class McpTokenResponse(BaseModel):
    id: uuid.UUID
    token: str
    expires_at: datetime


class StatusResponse(BaseModel):
    status: str


class PreferencesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    top_dishes: list[dict[str, Any]] = Field(description="Frequently ordered dishes with counts.")
    top_restaurants: list[dict[str, Any]] = Field(
        description="Frequently ordered restaurants with counts."
    )

    total_orders: int = Field(description="Number of eligible orders in the aggregation window.")


class SuggestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    period: str = Field(
        description="Time-of-day period: breakfast/lunch/evening_snack/dinner/late_night"
    )
    period_label: str = Field(description="Display label for the period.")
    weather_category: str = Field(description="Weather category: rain/hot/cold/clear")
    weather_description: str | None = Field(default=None, description="Weather description.")
    weather_suggestion: str = Field(description="Suggested food type for the weather.")
    suggestions: list[dict[str, Any]] = Field(description="Suggested dishes from the catalogue.")
    note: str = Field(description="Informational note for the assistant/user.")
