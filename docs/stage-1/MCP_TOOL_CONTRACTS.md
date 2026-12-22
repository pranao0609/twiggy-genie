# MCP TOOL CONTRACTS — Twiggy Genie (Stage 1)

- **Endpoint:** `/mcp`
- **Transport:** **Streamable HTTP** (official Python MCP SDK)
- **Authentication:** `Authorization: Bearer <token>` validated on every HTTP request (`401 Unauthorized` when missing/invalid/expired). User identity is derived strictly from the validated Bearer token — **never** from a tool argument.
- **Exact Tool Count:** **8 tools ONLY.** No extra debug, admin, or convenience tools may be registered on `/mcp`.
- **Prompt-Injection Exclusion:** Restaurant `description` text is **omitted completely** from model-facing MCP `search_restaurants` and `get_menu` outputs. Descriptions are served solely via REST endpoints for escaped plain-text UI rendering.
- **Schema Strictness:** Every input and output schema below corresponds to an exact **Pydantic v2** model (`model_config = ConfigDict(extra="forbid")`) with **zero generic `object` placeholders**. Actual tool output serialization must be validated against its Pydantic output model before returning.

---

## Shared Pydantic Models (Referenced by Tools Below)

### `McpErrorPayload` (`isError: true`)
```python
class McpErrorPayload(BaseModel):
    error_code: Literal[
        "UNAUTHORIZED", "RESTAURANT_NOT_FOUND", "DISH_NOT_FOUND",
        "RESTAURANT_CLOSED", "CITY_MISMATCH", "CART_EMPTY",
        "CART_RESTAURANT_CONFLICT", "DIET_VIOLATION", "ALLERGEN_VIOLATION",
        "UNCERTAIN_ALLERGEN_ACK_REQUIRED", "INVALID_QUANTITY",
        "PRICE_CHANGED", "CONFIRMATION_INVALID", "CONFIRMATION_EXPIRED",
        "CONFIRMATION_STALE", "CONFIRMATION_ALREADY_USED",
        "HIGH_VALUE_APPROVAL_REQUIRED", "HIGH_VALUE_APPROVAL_INVALID",
        "ORDER_NOT_FOUND", "ORDER_NOT_CANCELLABLE", "INVALID_INPUT",
    ]
    message: str
    retryable: bool
    field_errors: list[FieldErrorItem]  # [] when none

class FieldErrorItem(BaseModel):
    field: str
    reason: str
```

### `DishSummary`
```python
class DishSummary(BaseModel):
    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    allergens_incomplete_warning: bool  # True when allergens == [] or uncertain metadata
    price_inr: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    rating: float = Field(ge=0.0, le=5.0)
    safety_status: Literal["safe", "blocked", "uncertain"]
    safety_reasons: list[str]
```

### `AppliedConstraints`
```python
class AppliedConstraints(BaseModel):
    city: str
    profile_diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    excluded_allergens: list[str]
    fish_keyword_block_active: bool
    profile_budget_inr: int | None
    explicit_max_price_inr: int | None
    max_eta_minutes: int | None
    only_open: bool
```

### `RestaurantSearchItem`
```python
class RestaurantSearchItem(BaseModel):
    id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    city: str
    cuisine: str
    is_open: bool
    open_hours: str
    rating: float = Field(ge=0.0, le=5.0)
    price_band: int = Field(ge=1, le=4)
    eta_minutes: int = Field(gt=0)
    distance_km: float = Field(ge=0.0)
    matching_dishes: list[DishSummary]  # NO description field exposed to LLM
```

### `RestaurantHeader`
```python
class RestaurantHeader(BaseModel):
    id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    city: str
    cuisine: str
    is_open: bool
    open_hours: str
    rating: float = Field(ge=0.0, le=5.0)
    price_band: int = Field(ge=1, le=4)
    # description intentionally excluded from model-facing MCP output
```

### `CartLineItem`
```python
class CartLineItem(BaseModel):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[str]
    unit_price_inr: int = Field(gt=0)
    quantity: int = Field(ge=1, le=50)
    line_total_inr: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
```

### `CartSnapshot`
```python
class CartSnapshot(BaseModel):
    cart_id: str  # UUID string
    version: int = Field(ge=1)
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_city: str | None
    is_open: bool | None
    items: list[CartLineItem]
    subtotal_inr: int = Field(ge=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(ge=0)
    eta_minutes: int | None
    location_source: Literal["user_coordinates", "city_centroid_fallback"] | None
    warnings: list[str]
```

### `PriceDeltaItem`
```python
class PriceDeltaItem(BaseModel):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    previous_unit_price_inr: int = Field(gt=0)
    current_unit_price_inr: int = Field(gt=0)
```

### `OrderItemSnapshot`
```python
class OrderItemSnapshot(BaseModel):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[str]
    unit_price_inr: int = Field(gt=0)
    quantity: int = Field(ge=1)
    line_total_inr: int = Field(gt=0)
```

### `OrderTimelineEvent`
```python
class OrderTimelineEvent(BaseModel):
    from_status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"] | None
    to_status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    actor: Literal["user", "simulator", "system"]
    note: str | None
    created_at: datetime
```

---

## Tool 1: `search_restaurants`

```python
class SearchRestaurantsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, max_length=120)
    city: str | None = None
    cuisine: str | None = None
    max_price_inr: int | None = Field(default=None, ge=1)
    max_eta_minutes: int | None = Field(default=None, ge=1)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    spice_min: int | None = Field(default=None, ge=0, le=5)
    spice_max: int | None = Field(default=None, ge=0, le=5)
    only_open: bool = True
    sort_by: Literal["relevance", "eta", "rating", "price"] = "relevance"
    limit: int = Field(default=10, ge=1, le=25)

class SearchRestaurantsOutput(BaseModel):
    results: list[RestaurantSearchItem]
    total: int = Field(ge=0)
    location_source: Literal["user_coordinates", "city_centroid_fallback"]
    applied_constraints: AppliedConstraints
```

---

## Tool 2: `get_menu`

```python
class GetMenuInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")

class GetMenuOutput(BaseModel):
    restaurant: RestaurantHeader
    dishes: list[DishSummary]
    location_source: Literal["user_coordinates", "city_centroid_fallback"]
    allergen_disclaimer: str
```

---

## Tool 3: `add_to_cart`

```python
class AddToCartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False

# Output: CartSnapshot
```
- **Errors:** `DISH_NOT_FOUND`, `RESTAURANT_CLOSED`, `CITY_MISMATCH`, `CART_RESTAURANT_CONFLICT`, `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `UNCERTAIN_ALLERGEN_ACK_REQUIRED`, `INVALID_QUANTITY`.
- **Safety:** No override flag to bypass diet/allergen/closed-restaurant/city blocks. Does not auto-add uncertain allergen dishes.

---

## Tool 4: `view_cart`

```python
class ViewCartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

# Output: CartSnapshot
```

---

## Tool 5: `preview_order`

```python
class PreviewOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

class PreviewOrderOutput(BaseModel):
    confirmation_id: str
    cart_version: int = Field(ge=1)
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    restaurant_name: str
    delivery_city: str
    items: list[CartLineItem]
    subtotal_inr: int = Field(gt=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    location_source: Literal["user_coordinates", "city_centroid_fallback"]
    requires_high_value_approval: bool  # True iff grand_total_inr > 2000
    price_changed: bool
    price_deltas: list[PriceDeltaItem]
    expires_at: datetime
    warnings: list[str]
```
- **Errors:** `CART_EMPTY`, `RESTAURANT_CLOSED`, `CITY_MISMATCH`, `DIET_VIOLATION`, `ALLERGEN_VIOLATION`.

---

## Tool 6: `place_order`

```python
class PlaceOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str = Field(min_length=16)
    idempotency_key: str = Field(min_length=1, max_length=128)
    high_value_approval_token: str | None = Field(
        default=None,
        min_length=16,
        description="Distinct single-use server-issued token required when grand_total_inr > 2000. Cannot be spoofed via boolean.",
    )

class PlaceOrderOutput(BaseModel):
    order_id: str  # UUID string
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    delivery_city: str
    items: list[OrderItemSnapshot]
    subtotal_inr: int = Field(gt=0)
    delivery_fee_inr: int = Field(ge=0)
    tax_inr: int = Field(ge=0)
    grand_total_inr: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    location_source: Literal["user_coordinates", "city_centroid_fallback"]
    high_value_approved: bool
    idempotent_replay: bool
    created_at: datetime
```
- **Errors:** `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_STALE`, `CONFIRMATION_ALREADY_USED`, `PRICE_CHANGED`, `HIGH_VALUE_APPROVAL_REQUIRED`, `HIGH_VALUE_APPROVAL_INVALID`, `RESTAURANT_CLOSED`, `CITY_MISMATCH`, `DIET_VIOLATION`, `ALLERGEN_VIOLATION`.

---

## Tool 7: `track_order`

```python
class TrackOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str  # UUID string

class TrackOrderOutput(BaseModel):
    order_id: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    delivery_city: str
    grand_total_inr: int = Field(gt=0)
    eta_minutes: int = Field(gt=0)
    cancellable: bool
    timeline: list[OrderTimelineEvent]
```
- **Errors:** `ORDER_NOT_FOUND` (including cross-user IDs).

---

## Tool 8: `cancel_order`

```python
class CancelOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str  # UUID string
    reason: str | None = Field(default=None, max_length=240)

class CancelOrderOutput(BaseModel):
    order_id: str
    status: Literal["CANCELLED"]
    cancelled_at: datetime
    reason: str | None
```
- **Errors:** `ORDER_NOT_FOUND`, `ORDER_NOT_CANCELLABLE`.
