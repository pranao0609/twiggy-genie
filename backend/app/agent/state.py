"""Strongly typed LangGraph state & structured intent schemas for Twiggy Genie (Stage 12).

Security invariant:
- Raw Bearer tokens, passwords, and API keys are NEVER stored in GenieState or checkpoints.
- `user_id` is trusted server-side context only; never accepted from LLM output.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

IntentType = Literal[
    "restaurant_discovery",
    "dish_search",
    "quantity_modify",
    "item_remove",
    "dish_replace",
    "cheaper_alternative",
    "view_cart",
    "preview_order",
    "confirm_order",
    "deny_order",
    "cancel_order",
    "track_order",
    "reorder_usual",
    "preference_update",
    "time_recommendation",
    "ambiguous",
]

WorkflowStatus = Literal[
    "idle",
    "clarifying",
    "browsing",
    "cart_updated",
    "awaiting_confirmation",
    "awaiting_high_value_approval",
    "order_placed",
    "order_cancelled",
    "tracking",
    "error",
]


class ExtractedEntities(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str | None = None
    cuisine: str | None = None
    restaurant_query: str | None = None
    dish_query: str | None = None
    quantity: int | None = Field(default=None, ge=1, le=50)
    max_price_inr: int | None = Field(default=None, gt=0)
    spice_max: int | None = Field(default=None, ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    order_id: str | None = None
    relative_reference: str | None = None


class ExtractedIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: IntentType
    confidence: float = Field(ge=0.0, le=1.0)
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)


class GenieState(TypedDict, total=False):
    messages: list[dict[str, Any]]
    thread_id: str
    user_id: str  # Server-side context only; never authorization proof
    trace_id: str
    user_message: str
    language: str | None
    intent: IntentType
    intent_confidence: float
    entities: dict[str, Any]
    dietary_preferences: str | None
    allergens: list[str]
    city: str | None
    budget: int | None
    restaurant_candidates: list[dict[str, Any]]
    selected_restaurant: dict[str, Any] | None
    menu_candidates: list[dict[str, Any]]
    pending_dish_query: str | None
    pending_quantity: int | None
    pending_max_price_inr: int | None
    pending_spice_max: int | None
    selected_dishes: list[dict[str, Any]]
    cart_snapshot: dict[str, Any] | None
    cart_version: int | None
    pending_confirmation_id: str | None
    pending_preview: dict[str, Any] | None
    pending_approval_state: str | None
    high_value_approval_token: str | None  # transient per-turn input; stripped before persistence
    current_order: dict[str, Any] | None
    tracking_state: dict[str, Any] | None
    workflow_status: WorkflowStatus
    requires_clarification: bool
    clarification_question: str | None
    assistant_reply: str
    tool_trace: list[dict[str, Any]]
    error: dict[str, Any] | None
