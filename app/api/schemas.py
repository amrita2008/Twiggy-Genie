"""Pydantic request and response schemas for the REST API."""

from __future__ import annotations

import uuid
from datetime import datetime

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


class ProfileUpdate(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, min_length=1, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: Diet | None = None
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
