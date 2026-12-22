"""User profile and address CRUD Pydantic v2 schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import ProfileDiet, normalize_city
from app.schemas.auth import _normalize_allergens


class AddressCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=64)
    street_line: str = Field(min_length=1, max_length=500)
    city: str = Field(min_length=1, max_length=64)
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    set_default: bool = False

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        canonical = normalize_city(value)
        if canonical is None:
            raise ValueError(f"Unsupported city: {value!r}")
        return canonical


class AddressResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    label: str
    street_line: str
    city: str
    lat: float
    lng: float
    created_at: datetime


class ResolvedLocation(BaseModel):
    """Resolved delivery coordinates distinguishing real address vs city centroid fallback."""

    city: str
    lat: float
    lng: float
    location_source: Literal["user_coordinates", "city_centroid_fallback"]


class ProfileResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str | None
    is_eval_user: bool
    diet: ProfileDiet
    allergens: list[str]
    city: str
    budget_inr: int | None
    default_address_id: uuid.UUID | None
    resolved_location: ResolvedLocation


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diet: ProfileDiet | None = None
    allergens: list[str] | None = None
    city: str | None = None
    budget_inr: int | None = Field(default=None, gt=0)
    default_address_id: uuid.UUID | None = None

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        canonical = normalize_city(value)
        if canonical is None:
            raise ValueError(f"Unsupported city: {value!r}")
        return canonical

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return _normalize_allergens(value)
