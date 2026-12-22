"""Strict Pydantic v2 schemas for Stage 5 Restaurant and Menu Catalogue API (M2)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.constants import DishVegType

AvailabilityStatus = Literal["open", "closed_explicit", "outside_hours", "unknown_hours"]
LocationSource = Literal["user_coordinates", "city_centroid_fallback"]
SafetyStatus = Literal["safe", "blocked", "uncertain"]
AllergenMetadataStatus = Literal["listed", "unknown_empty"]
SortBy = Literal["relevance", "eta", "rating", "price"]


class AvailabilityResponse(BaseModel):
    status: AvailabilityStatus
    is_open_flag: bool
    is_within_open_hours: bool | None
    is_orderable: bool
    timezone: str = "Asia/Kolkata"
    clock_enforced: bool
    evaluated_at: datetime
    reason: str | None = None


class DishResponse(BaseModel):
    """Typed dish response containing ONLY real dataset fields (no fabricated description/ingredients)."""

    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    veg_type: DishVegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    allergen_metadata_status: AllergenMetadataStatus
    allergen_metadata_note: str | None = None
    price_inr: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    eta_minutes: int | None = None
    rating: float = Field(ge=0.0, le=5.0)
    safety_status: SafetyStatus
    safety_reasons: list[str]


class RestaurantListItem(BaseModel):
    id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    city: str
    cuisine: str
    description: str
    description_untrusted: bool = True
    rating: float = Field(ge=0.0, le=5.0)
    open_hours: str
    is_open: bool
    availability: AvailabilityResponse
    price_band: int = Field(ge=1, le=4)
    eta_minutes: int | None = None
    distance_km: float | None = None
    location_source: LocationSource | None = None
    within_profile_budget: bool | None = Field(
        default=None,
        description=(
            "True if at least one matching dish is <= authenticated user's profile.budget_inr; "
            "False if matching dishes exist and none fit within budget; "
            "null when anonymous, no profile budget is set, or no matching dishes exist."
        ),
    )
    matching_dishes: list[DishResponse] = Field(default_factory=list)


class RestaurantListResponse(BaseModel):
    items: list[RestaurantListItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=50)


class RestaurantDetailResponse(BaseModel):
    id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    city: str
    cuisine: str
    description: str
    description_untrusted: bool = True
    rating: float = Field(ge=0.0, le=5.0)
    open_hours: str
    is_open: bool
    availability: AvailabilityResponse
    price_band: int = Field(ge=1, le=4)
    dish_count: int = Field(ge=0)
    eta_minutes: int | None = None
    distance_km: float | None = None
    location_source: LocationSource | None = None


class RestaurantMenuResponse(BaseModel):
    restaurant: RestaurantDetailResponse
    dishes: list[DishResponse]
    allergen_disclaimer: str


class DishDetailResponse(DishResponse):
    restaurant_name: str
    restaurant_city: str
    restaurant_availability: AvailabilityResponse
