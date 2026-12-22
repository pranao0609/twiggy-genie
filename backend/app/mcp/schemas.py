"""Strict Pydantic v2 input/output schemas for the exact 8 Twiggy Genie MCP tools.

Security guarantees:
- ConfigDict(extra="forbid") on every model.
- NO user_id argument on any tool (identity derived strictly from Bearer JWT).
- NO acknowledge_uncertain_allergen argument on add_to_cart.
- NO description / description_untrusted fields on search_restaurants or get_menu.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import DishVegType, OrderStatus
from app.schemas.catalogue import AvailabilityResponse, LocationSource, SafetyStatus, SortBy

# ---------------------------------------------------------------------------
# Shared Output Models (NO restaurant descriptions)
# ---------------------------------------------------------------------------


class McpDishSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    veg_type: DishVegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    allergen_metadata_status: Literal["listed", "unknown_empty"]
    allergen_metadata_note: str | None = None
    price_inr: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    eta_minutes: int | None = None
    rating: float = Field(ge=0.0, le=5.0)
    safety_status: SafetyStatus
    safety_reasons: list[str]


class McpRestaurantHeader(BaseModel):
    """Trusted structured restaurant header (description intentionally excluded)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    city: str
    cuisine: str
    rating: float = Field(ge=0.0, le=5.0)
    open_hours: str
    is_open: bool
    availability: AvailabilityResponse
    price_band: int = Field(ge=1, le=4)
    eta_minutes: int | None = None
    distance_km: float | None = None
    location_source: LocationSource | None = None


class McpRestaurantSearchItem(McpRestaurantHeader):
    within_profile_budget: bool | None = None
    matching_dishes: list[McpDishSummary] = Field(default_factory=list)


class McpSearchRestaurantsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[McpRestaurantSearchItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=50)


class McpGetMenuOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant: McpRestaurantHeader
    dishes: list[McpDishSummary]
    allergen_disclaimer: str


class McpPriceDelta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    previous_unit_price_inr: int = Field(gt=0)
    current_unit_price_inr: int = Field(gt=0)


class McpCartItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    veg_type: DishVegType
    jain_friendly: bool
    allergens: list[str]
    allergen_metadata_status: Literal["listed", "unknown_empty"]
    unit_price_inr: int = Field(gt=0)
    previous_unit_price_inr: int | None = None
    quantity: int = Field(ge=1, le=50)
    line_total_inr: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)


class McpCartOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cart_id: str
    version: int = Field(ge=1)
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_city: str | None = None
    is_open: bool | None = None
    items: list[McpCartItem]
    subtotal_inr: int = Field(ge=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(ge=0)
    eta_minutes: int | None = None
    location_source: LocationSource | None = None
    price_changed: bool = False
    price_deltas: list[McpPriceDelta] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class McpPreviewItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str
    name: str
    quantity: int = Field(gt=0)
    unit_price_inr: int = Field(gt=0)
    line_total_inr: int = Field(gt=0)


class McpPreviewOrderOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str
    cart_version: int = Field(ge=1)
    restaurant_id: str
    restaurant_name: str
    delivery_city: str
    items: list[McpPreviewItem]
    subtotal_inr: int = Field(gt=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    location_source: str
    requires_high_value_approval: bool
    price_changed: bool
    price_deltas: list[McpPriceDelta] = Field(default_factory=list)
    expires_at: datetime
    warnings: list[str] = Field(default_factory=list)


class McpOrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str
    dish_name_snapshot: str
    veg_type_snapshot: DishVegType
    jain_friendly_snapshot: bool
    allergens_snapshot: list[str]
    unit_price_inr: int = Field(gt=0)
    quantity: int = Field(gt=0)
    line_total_inr: int = Field(gt=0)


class McpOrderTimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_status: OrderStatus | None = None
    to_status: OrderStatus
    actor: str
    note: str | None = None
    created_at: datetime


class McpOrderOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: OrderStatus
    subtotal_inr: int = Field(gt=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    delivery_city: str
    delivery_address_snapshot: str | None = None
    location_source: str
    high_value_approved: bool
    cancelled_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    items: list[McpOrderItem]
    timeline: list[McpOrderTimelineEvent]


# ---------------------------------------------------------------------------
# Strict Input Parameter Models (exported for schema reference & validation)
# ---------------------------------------------------------------------------


class SearchRestaurantsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str | None = Field(default=None, max_length=64)
    cuisine: str | None = Field(default=None, max_length=64)
    query: str | None = Field(default=None, max_length=120)
    max_price_inr: int | None = Field(default=None, gt=0)
    max_eta_minutes: int | None = Field(default=None, gt=0, le=240)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    spice_max: int | None = Field(default=None, ge=0, le=5)
    exclude_allergens: list[str] | None = None
    only_open: bool = True
    sort_by: SortBy = "relevance"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)


class GetMenuInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    max_price_inr: int | None = Field(default=None, gt=0)
    jain_friendly: bool | None = None
    spice_max: int | None = Field(default=None, ge=0, le=5)


class AddToCartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class ViewCartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PreviewOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explicit_max_budget_inr: int | None = Field(default=None, gt=0)


class PlaceOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=16, max_length=256)
    idempotency_key: str = Field(min_length=1, max_length=128)
    high_value_approval_token: str | None = Field(default=None, min_length=16, max_length=256)
    explicit_max_budget_inr: int | None = Field(default=None, gt=0)

    @field_validator("confirmation_id", "idempotency_key")
    @classmethod
    def validate_non_blank(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Value must not be blank or whitespace-only.")
        return s

    @field_validator("high_value_approval_token")
    @classmethod
    def validate_optional_non_blank(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("high_value_approval_token must not be blank when provided.")
        return s


class TrackOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID


class CancelOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID
    reason: str = Field(default="Cancelled by user", min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Cancellation reason must not be blank.")
        return s
