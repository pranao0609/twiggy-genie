"""Strict Pydantic v2 schemas for Stage 7 Cart Management and Pricing Engine."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import DishVegType
from app.schemas.catalogue import AllergenMetadataStatus, AvailabilityResponse, LocationSource


class AddCartItemRequest(BaseModel):
    """Strict request for POST /api/cart/items (no client-supplied prices/totals/user_id)."""

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False
    acknowledge_uncertain_allergen: bool = False
    expected_version: int | None = Field(default=None, ge=1)


class UpdateCartItemRequest(BaseModel):
    """Strict request for PATCH /api/cart/items/{dish_id} (0 removes item)."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=0, le=50)
    expected_version: int | None = Field(default=None, ge=1)


class PriceDeltaResponse(BaseModel):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    previous_unit_price_inr: int = Field(gt=0)
    current_unit_price_inr: int = Field(gt=0)


class CartItemResponse(BaseModel):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    veg_type: DishVegType
    jain_friendly: bool
    allergens: list[str]
    allergen_metadata_status: AllergenMetadataStatus
    unit_price_inr: int = Field(gt=0)
    previous_unit_price_inr: int | None = None
    quantity: int = Field(ge=1, le=50)
    line_total_inr: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)


class CartSnapshotResponse(BaseModel):
    cart_id: uuid.UUID
    version: int = Field(ge=1)
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_city: str | None = None
    is_open: bool | None = None
    availability: AvailabilityResponse | None = None
    items: list[CartItemResponse] = Field(default_factory=list)
    subtotal_inr: int = Field(ge=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(ge=0)
    currency: Literal["INR"] = "INR"
    eta_minutes: int | None = None
    location_source: LocationSource | None = None
    price_changed: bool = False
    price_deltas: list[PriceDeltaResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
