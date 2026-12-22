"""Strict Pydantic v2 schemas for Stage 9 Orders, Confirmations & Lifecycle."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import DishVegType, OrderStatus
from app.schemas.cart import PriceDeltaResponse


class OrderPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explicit_max_budget_inr: int | None = Field(default=None, gt=0)


class HighValueApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=16, max_length=256)
    expected_total_inr: int = Field(gt=0)

    @field_validator("confirmation_id")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("confirmation_id must not be blank.")
        return s


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=16, max_length=256)
    high_value_approval_token: str | None = Field(default=None, min_length=16, max_length=256)
    explicit_max_budget_inr: int | None = Field(default=None, gt=0)

    @field_validator("confirmation_id")
    @classmethod
    def strip_confirmation(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("confirmation_id must not be blank.")
        return s

    @field_validator("high_value_approval_token")
    @classmethod
    def strip_optional_token(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("high_value_approval_token must not be blank when provided.")
        return s


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="Cancelled by user", min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Cancellation reason must not be blank.")
        return s


class OrderPreviewItemResponse(BaseModel):
    dish_id: str
    name: str
    quantity: int = Field(gt=0)
    unit_price_inr: int = Field(gt=0)
    line_total_inr: int = Field(gt=0)


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    cart_version: int = Field(ge=1)
    restaurant_id: str
    restaurant_name: str
    delivery_city: str
    items: list[OrderPreviewItemResponse]
    subtotal_inr: int = Field(gt=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    location_source: str
    requires_high_value_approval: bool
    price_changed: bool
    price_deltas: list[PriceDeltaResponse] = Field(default_factory=list)
    expires_at: datetime
    warnings: list[str] = Field(default_factory=list)


class HighValueApprovalResponse(BaseModel):
    high_value_approval_token: str
    approved_total_inr: int = Field(gt=2000)
    cart_version: int = Field(ge=1)
    expires_at: datetime


class OrderItemResponse(BaseModel):
    dish_id: str
    dish_name_snapshot: str
    veg_type_snapshot: DishVegType
    jain_friendly_snapshot: bool
    allergens_snapshot: list[str]
    unit_price_inr: int = Field(gt=0)
    quantity: int = Field(gt=0)
    line_total_inr: int = Field(gt=0)


class OrderStatusEventResponse(BaseModel):
    from_status: OrderStatus | None
    to_status: OrderStatus
    actor: str
    note: str | None = None
    created_at: datetime


class OrderSummaryResponse(BaseModel):
    order_id: uuid.UUID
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


class OrderDetailResponse(OrderSummaryResponse):
    items: list[OrderItemResponse]
    timeline: list[OrderStatusEventResponse]


class OrderListResponse(BaseModel):
    items: list[OrderSummaryResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=50)
