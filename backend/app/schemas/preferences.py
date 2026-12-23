"""Strict Pydantic v2 schemas for Stage 15 Preference Memory & Completed Order History (G2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import DishVegType, OrderStatus


class FrequentDishItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    order_count: int = Field(ge=1)
    total_quantity: int = Field(ge=1)
    last_ordered_at: datetime


class FavouriteRestaurantItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str
    restaurant_name: str
    cuisine: str
    completed_order_count: int = Field(ge=1)
    last_ordered_at: datetime
    score: float = Field(ge=0.0)


class PreferredCuisineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cuisine: str
    completed_order_count: int = Field(ge=1)
    last_ordered_at: datetime


class SpicePreference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferred_max_spice: int | None = Field(default=None, ge=0, le=5)
    preferred_level: float | None = Field(default=None, ge=0.0, le=5.0)
    source: Literal["explicit", "inferred", "none"] = "none"
    evidence_count: int = Field(default=0, ge=0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class TypicalBudget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    average_order_total_inr: int = Field(gt=0)
    median_order_total_inr: int = Field(gt=0)
    latest_order_total_inr: int = Field(gt=0)
    completed_order_count: int = Field(ge=1)


class PreferenceEntryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pref_key: str
    pref_value: Any
    source: Literal["explicit", "inferred", "profile"]
    confidence: float | None = None
    evidence_count: int = 0
    last_observed_at: datetime | None = None
    updated_at: datetime


class ProfileConstraintsSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: str
    allergens: list[str]
    city: str
    budget_inr: int | None = None


class PreferencesSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frequently_ordered_items: list[FrequentDishItem] = Field(default_factory=list)
    favourite_restaurants: list[FavouriteRestaurantItem] = Field(default_factory=list)
    preferred_cuisines: list[PreferredCuisineItem] = Field(default_factory=list)
    spice_preference: SpicePreference
    typical_budget: TypicalBudget | None = None
    explicit_preferences: list[PreferenceEntryResponse] = Field(default_factory=list)
    inferred_preferences: list[PreferenceEntryResponse] = Field(default_factory=list)
    profile_constraints: ProfileConstraintsSummary
    completed_order_count: int = Field(default=0, ge=0)
    last_updated_at: datetime | None = None


class UpdatePreferencesRequest(BaseModel):
    """Explicit user preference corrections (cannot weaken dietary or allergen safety)."""

    model_config = ConfigDict(extra="forbid")

    preferred_spice_max: int | None = Field(default=None, ge=0, le=5)
    preferred_cuisines: list[str] | None = Field(default=None, max_length=10)
    disliked_cuisines: list[str] | None = Field(default=None, max_length=10)


class HistoricalOrderItemSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str
    dish_name_snapshot: str
    veg_type_snapshot: DishVegType
    jain_friendly_snapshot: bool
    allergens_snapshot: list[str]
    unit_price_inr: int
    quantity: int
    line_total_inr: int


class HistoricalOrderSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    status: OrderStatus
    grand_total_inr: int
    completed_at: datetime
    items_count: int


class HistoricalOrderDetail(HistoricalOrderSummary):
    subtotal_inr: int
    delivery_fee_inr: int
    tax_inr: int
    delivery_city: str
    items: list[HistoricalOrderItemSummary]


class FavoritesHistoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frequently_ordered_items: list[FrequentDishItem] = Field(default_factory=list)
    favourite_restaurants: list[FavouriteRestaurantItem] = Field(default_factory=list)
    preferred_cuisines: list[PreferredCuisineItem] = Field(default_factory=list)
    completed_order_count: int = Field(default=0, ge=0)
