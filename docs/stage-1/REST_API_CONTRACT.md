# REST API CONTRACT — Twiggy Genie (Stage 1)

All endpoints are served by the FastAPI modular monolith under `/api/*` (except `/health`, `/ready`, and `/mcp`).
All authenticated endpoints require `Authorization: Bearer <jwt>`.
All error responses follow a single canonical envelope:

```json
{
  "error": {
    "code": "STRING_ERROR_CODE",
    "message": "Human-readable explanation",
    "details": {},
    "trace_id": "req_..."
  }
}
```

---

## 1. Health & Readiness

| Method | Path | Auth | Success | Description |
|---|---|---|---|---|
| `GET` | `/health` | None | `200 {"status":"ok"}` | Liveness probe |
| `GET` | `/ready` | None | `200 {"status":"ready","db":"ok"}` | Readiness probe (verifies PostgreSQL + seeded 120 restaurants / 3,000 dishes); `503` if unhealthy |

---

## 2. Authentication & Profile (`M1`)

### 2.1 `POST /api/eval/token` *(Exact Brief Contract — MUST NOT CHANGE)*
Creates a **fresh isolated user** (`is_eval_user = true`) with no street address and returns a Bearer token.

- **Auth:** None
- **Request (`200 OK`):**
  ```json
  {
    "diet": "veg | jain | eggetarian | nonveg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 400
  }
  ```
  - Validation: `diet` ∈ `ProfileDiet`; `allergens` array of lowercase strings (default `[]`); `city` ∈ 6 supported cities; `budget` numeric `> 0` (nullable/optional if omitted, accepted as int/float and rounded/stored safely in `budget_inr`).
- **Response (`200 OK`):**
  ```json
  {
    "token": "<jwt_bearer_token>"
  }
  ```
- **Errors:** `422 INVALID_INPUT` (invalid `diet`, unsupported `city`, negative `budget`).

### 2.2 `POST /api/auth/signup`
- **Auth:** None
- **Request:** `{ "email": "...", "password": "...", "full_name": "...", "diet": "veg|jain|eggetarian|nonveg", "allergens": [], "city": "...", "budget_inr": null, "address": { "label": "Home", "street_line": "...", "city": "...", "lat": 12.97, "lng": 77.59 } }` (`address` optional on signup).
- **Response:** `201 Created` `{ "token": "...", "user": { "id": "...", "email": "...", "profile": {...} } }`
- **Errors:** `409 EMAIL_EXISTS`, `422 INVALID_INPUT`.

### 2.3 `POST /api/auth/login`
- **Auth:** None
- **Request:** `{ "email": "...", "password": "..." }`
- **Response:** `200 OK` `{ "token": "...", "user": { ... } }`
- **Errors:** `401 INVALID_CREDENTIALS`.

### 2.4 `GET /api/profile` / `PATCH /api/profile`
- **Auth:** Bearer
- **GET Response (`200 OK`):** `{ "user_id": "...", "email": "...", "is_eval_user": false, "diet": "...", "allergens": [...], "city": "...", "budget_inr": 400, "default_address_id": "..." }`
- **PATCH Request:** Partial update of `diet`, `allergens`, `city`, `budget_inr`, `default_address_id`.
- **Errors:** `401 UNAUTHORIZED`, `403 FORBIDDEN` (if referencing another user's `default_address_id`), `422 INVALID_INPUT`.

### 2.5 Addresses CRUD (`GET /api/addresses`, `POST /api/addresses`, `DELETE /api/addresses/{address_id}`)
- **Auth:** Bearer (strict `user_id` ownership check).
- **POST Request:** `{ "label": "Home", "street_line": "...", "city": "...", "lat": 12.97, "lng": 77.59, "set_default": true }`
- **POST Response:** `201 Created` with created address record.
- **Errors:** `401`, `403`/`404` on cross-user ID, `422` on out-of-range coordinates.

### 2.6 Preference Memory (`G2`: `GET /api/preferences`, `PUT /api/preferences/{pref_key}`, `DELETE /api/preferences/{pref_key}`)
- **Auth:** Bearer.
- **Policy:** Allow-listed structured soft preferences only (`preferred_spice_max`, `favorite_cuisines`, `disliked_cuisines`). Cannot mutate `diet`, `allergens`, or address.

---

## 3. Restaurants, Search & Menus (`M2.1`–`M2.3`)

### 3.1 `GET /api/restaurants`
- **Auth:** Optional Bearer (if present, defaults `city` and applies profile diet/allergen filters. Explicit `?diet=...` override is permitted **for human REST catalogue browsing only**; `exclude_allergens` always **merges** with profile allergens. Future cart, order, and MCP operations MUST strictly enforce profile `diet` and `allergens` server-side with zero widening).
- **Query Params:** `city`, `cuisine`, `query`, `max_price_inr`, `max_eta_minutes`, `min_rating`, `only_open` (`bool`, default `true`), `spice_max` (`0..5`), `diet`, `exclude_allergens` (comma-separated), `sort_by` (`relevance|eta|rating|price`), `page` (`1`), `page_size` (`20`, max `50`).
- **Response (`200 OK`):**
  ```json
  {
    "items": [
      {
        "id": "R001",
        "name": "Chaat Hub 1",
        "city": "Bengaluru",
        "cuisine": "South Indian",
        "description": "South Indian favourites in Bengaluru, cooked fresh.",
        "description_untrusted": true,
        "rating": 4.7,
        "open_hours": "10:00-23:00",
        "is_open": true,
        "price_band": 2,
        "eta_minutes": 28,
        "distance_km": 4.2,
        "location_source": "city_centroid_fallback",
        "matching_dishes": [...]
      }
    ],
    "total": 12,
    "page": 1,
    "page_size": 20
  }
  ```

### 3.2 `GET /api/restaurants/{restaurant_id}/menu`
- **Auth:** Optional Bearer.
- **Response (`200 OK`):** Restaurant metadata + `dishes[]` (all 25 dishes for valid `R001`–`R120`, each with `id`, `name`, `veg_type`, `jain_friendly`, `spice_level` `0..5`, `allergens[]`, `allergen_metadata_note`, `price_inr`, `prep_minutes`, `eta_minutes`, `rating`, `safety_status`: `safe|blocked|uncertain`, `safety_reasons[]`).
- **Errors:** `404 RESTAURANT_NOT_FOUND`.

---

## 4. Cart (`M2.4`, `M2.6`)

| Method | Path | Auth | Body / Query | Success | Key Error Codes |
|---|---|---|---|---|---|
| `GET` | `/api/cart` | Bearer | — | `200` Cart snapshot (`cart_id`, `version`, `restaurant_id`, `is_open`, `items[]`, `subtotal_inr`, `delivery_fee_inr`, `tax_inr`, `grand_total_inr`, `eta_minutes`, `warnings[]`) | `401` |
| `POST` | `/api/cart/items` | Bearer | `{ "dish_id": "D0001", "quantity": 1, "replace_cart": false, "acknowledge_uncertain_allergen": false }` | `200` Updated cart snapshot (`version` incremented) | `404 DISH_NOT_FOUND`, `409 RESTAURANT_CLOSED`, `409 CART_RESTAURANT_CONFLICT`, `422 DIET_VIOLATION`, `422 ALLERGEN_VIOLATION`, `422 UNCERTAIN_ALLERGEN_ACK_REQUIRED`, `400 INVALID_QUANTITY` |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer | `{ "quantity": 2 }` (`0` removes item) | `200` Updated cart snapshot | `404 CART_ITEM_NOT_FOUND`, `400 INVALID_QUANTITY` |
| `DELETE` | `/api/cart` | Bearer | — | `200` Empty cart snapshot (`version` incremented) | `401` |

---

## 5. Order Confirmation, Placement, Tracking & Cancellation (`M2.5`, `G3`)

| Method | Path | Auth | Body / Headers | Success | Key Error Codes |
|---|---|---|---|---|---|
| `POST` | `/api/orders/preview` | Bearer | `{}` (uses active cart) | `200` `{ "confirmation_id": "<csprng>", "cart_version": 3, "restaurant_id": "R004", "delivery_city": "Hyderabad", "items": [...], "subtotal_inr": 3430, "delivery_fee_inr": 0, "tax_inr": 0, "grand_total_inr": 3430, "eta_minutes": 42, "location_source": "city_centroid_fallback", "requires_high_value_approval": true, "price_changed": false, "price_deltas": [], "expires_at": "...", "warnings": [...] }` | `400 CART_EMPTY`, `409 RESTAURANT_CLOSED`, `409 CITY_MISMATCH`, `422 DIET_VIOLATION`, `422 ALLERGEN_VIOLATION` |
| `POST` | `/api/orders/high-value-approval` | Bearer (Direct user action only — **not an MCP tool**) | `{ "confirmation_id": "<csprng>" }` | `200` `{ "high_value_approval_token": "<distinct_csprng>", "confirmation_id": "...", "approved_total_inr": 3430, "cart_version": 3, "expires_at": "..." }` | `409 CONFIRMATION_INVALID`, `409 CONFIRMATION_EXPIRED`, `409 CONFIRMATION_STALE`, `409 HIGH_VALUE_NOT_REQUIRED` |
| `POST` | `/api/orders` | Bearer | Header `Idempotency-Key: <key>`; Body `{ "confirmation_id": "<csprng>", "high_value_approval_token": "<optional_unless_gt_2000>" }` | `201 Created` (or `200 OK` on idempotent replay) Order snapshot | `400 MISSING_IDEMPOTENCY_KEY`, `409 CONFIRMATION_INVALID`, `409 CONFIRMATION_EXPIRED`, `409 CONFIRMATION_STALE`, `409 CONFIRMATION_ALREADY_USED`, `409 PRICE_CHANGED`, `409 HIGH_VALUE_APPROVAL_REQUIRED`, `409 HIGH_VALUE_APPROVAL_INVALID`, `409 RESTAURANT_CLOSED`, `409 CITY_MISMATCH`, `422 ALLERGEN_VIOLATION`, `422 DIET_VIOLATION` |
| `GET` | `/api/orders` | Bearer | `page`, `page_size` | `200` Paginated user order history | `401` |
| `GET` | `/api/orders/{order_id}` | Bearer | — | `200` Order snapshot + `timeline[]` (`order_status_events`) | `404 ORDER_NOT_FOUND` (incl. cross-user) |
| `GET` | `/api/orders/{order_id}/stream` | Bearer | — | `200` SSE (`text/event-stream`) emitting `status_update` until terminal state | `404 ORDER_NOT_FOUND` |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | `{ "reason": "..." }` | `200` Order snapshot (`status: "CANCELLED"`) | `404 ORDER_NOT_FOUND`, `409 ORDER_NOT_CANCELLABLE` |

---

## 6. Agent Chat & Conversations (`M4`, `G1`)

| Method | Path | Auth | Body | Success |
|---|---|---|---|---|
| `GET` | `/api/conversations` | Bearer | — | `200` User's conversation list |
| `GET` | `/api/conversations/{conversation_id}/messages` | Bearer | — | `200` Message & tool-trace history (`404` if not owner) |
| `POST` | `/api/chat/stream` | Bearer | `{ "conversation_id": "uuid|null", "message": "...", "confirmation_id": "optional", "high_value_approval_token": "optional" }` | `200` SSE stream with events: `meta`, `token`, `tool_start`, `tool_end`, `guardrail_block`, `clarification_required`, `confirmation_required`, `high_value_approval_required`, `done`, `error` |

---

## 7. HTTP Status Code Matrix

- `200` / `201`: Success / created (`200` on idempotent replay).
- `400`: Malformed input, empty cart, missing `Idempotency-Key`, invalid quantity.
- `401`: Missing, invalid, or expired Bearer token.
- `403`: Authenticated user attempting forbidden cross-user resource mutation.
- `404`: Unknown restaurant/dish/order/conversation (also used for cross-user private resource lookup to avoid ID enumeration).
- `409`: Domain conflict (`RESTAURANT_CLOSED`, `CART_RESTAURANT_CONFLICT`, `CONFIRMATION_STALE`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_ALREADY_USED`, `HIGH_VALUE_APPROVAL_REQUIRED`, `ORDER_NOT_CANCELLABLE`).
- `422`: Validation failure or deterministic safety guardrail block (`DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `UNCERTAIN_ALLERGEN_ACK_REQUIRED`, invalid enum).
- **Description Separation:** Restaurant `description` is returned **only** on REST endpoints (`description_ui_only` / `description`) for escaped plain-text UI display, and is **excluded completely** from model-facing MCP outputs.
- **City Enforcement:** Cart mutation (`POST /api/cart/items`), preview, and placement all enforce `restaurant.city == active_delivery_city` (returning `409 CITY_MISMATCH` otherwise).
- **Budget Distinction:** `profile.budget_inr` is the user's default soft budget preference; explicit per-request `max_price_inr` acts as a hard ceiling for that request.
