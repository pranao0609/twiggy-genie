# STAGE 7 IMPLEMENTATION PLAN — Cart Management & Pricing Engine (`M2.4`, `M2.6`)

**Status:** Read-only architecture audit & implementation plan — **no application code, tests, or migrations modified.**  
**Date:** December 22, 2026  
**Database Revision:** `0004_revoked_tokens (head)` (**zero migrations required**)

---

## 1. Current-State Inspection

Inspected source files & docs:
- `docs/stage-1/{DATA_MODEL,REST_API_CONTRACT,ARCHITECTURE_DECISIONS,THREAT_MODEL,ORDER_STATE_MACHINE}.md`
- `docs/stage-5/STAGE_5_IMPLEMENTATION_REPORT.md` & `docs/stage-6/STAGE_6_IMPLEMENTATION_REPORT.md`
- `backend/app/db/models.py` (`Cart` lines 202–220, `CartItem` lines 222–241, `OrderConfirmation` lines 243–275, `HighValueApproval` lines 277–300)
- `backend/app/core/config.py` (`delivery_fee_inr=0`, `tax_rate_bps=0`, `enforce_open_hours_clock=False`)
- `backend/app/auth/dependencies.py`, `backend/app/policy/safety.py`, `backend/app/services/{availability_service,eta_service,profile_service,catalogue_service}.py`

### Already Exists
- **Schema (`0004_revoked_tokens`):** `carts` (1:1 `UNIQUE (user_id)`, `version >= 1`, nullable `restaurant_id`), `cart_items` (`UNIQUE (cart_id, dish_id)`, `quantity 1..50`, `unit_price_snapshot_inr > 0`), `order_confirmations`, `high_value_approvals`, `audit_logs`.
- **Config:** `delivery_fee_inr=0`, `tax_rate_bps=0`, `enforce_open_hours_clock=False`.
- **Reusable Services:** `get_current_user`, `evaluate_availability`, `calculate_eta`, `resolve_user_location`, `evaluate_dish_safety`, `normalize_allergens`.

### Missing (To Build in Stage 7)
- Cart pricing helper (`backend/app/services/pricing_service.py`)
- Cart service layer (`backend/app/services/cart_service.py`) — reusable by REST and future MCP (`add_to_cart`, `view_cart`)
- Cart Pydantic v2 schemas (`backend/app/schemas/cart.py`)
- Cart REST router (`backend/app/api/cart.py`) registered in `backend/app/main.py`
- Comprehensive Stage 7 Pytest suite (`backend/tests/test_stage7_cart.py`)

---

## 2. Requirements Traceability Matrix

| # | Requirement | Stage 7 Design |
|---|---|---|
| 1 | Create cart | Implicit lazy `get_or_create` on `GET /api/cart` or first mutation (`INSERT ... ON CONFLICT (user_id) DO NOTHING`). |
| 2 | Retrieve active cart | `GET /api/cart` returns persistent snapshot, live prices/deltas, ETA, and warnings. |
| 3 | Add items | `POST /api/cart/items` (single-restaurant enforcement, `replace_cart`, duplicate dish merges qty up to 50). |
| 4 | Update quantities | `PATCH /api/cart/items/{dish_id}` (`0` removes item; `1..50` updates). |
| 5 | Remove items | `DELETE /api/cart/items/{dish_id}` *(convenience extension)* or `PATCH` with `quantity: 0`. |
| 6 | Clear cart | `DELETE /api/cart` empties items, sets `restaurant_id = NULL`, bumps `version`, invalidates pending confirmations. |
| 7 | Calculate subtotal | Integer INR sum of `unit_price_inr * quantity` computed strictly server-side. |
| 8 | Fees & taxes | From config: `delivery_fee_inr` (`0` default) and `tax_inr` (`(subtotal * tax_rate_bps) // 10000`, `0` default) — **zero charges invented**. |
| 9 | Final total | `grand_total_inr = subtotal_inr + delivery_fee_inr + tax_inr`. |
| 10 | Revalidate current prices | Recomputes live `dishes.price_inr` on read/mutation; returns `price_changed` + `price_deltas[]` and never trusts client prices. |
| 11 | Handle unavailable dishes | Checks `evaluate_availability()`; `closed_explicit` always blocked (`409 RESTAURANT_CLOSED`); clock-enforced `outside_hours`/`unknown_hours` blocked. |
| 12 | Cart versioning | Every successful mutation increments `carts.version` by `1` inside `SELECT ... FOR UPDATE`; optional `expected_version` optimistic lock returns `409 CART_VERSION_CONFLICT`. |
| 13 | Enforce cart ownership | Strict `Bearer` auth (`get_current_user`); queries scoped to `user_id = current_user.id`; never trusts caller-supplied `user_id`. |
| 14 | Persist cart state | Persisted in PostgreSQL `carts` + `cart_items` across sessions and restarts. |

---

## 3. Architecture & Ownership Lifecycle

- **One active cart per user** (`carts.user_id UNIQUE`, ADR-002).
- **Empty cart retention:** Clearing a cart (or removing the last item) retains the `carts` row with `restaurant_id = NULL` and increments `version` (prevents losing version monotonicity for confirmation invalidation).
- **Single-restaurant rule:** Adding a dish from another restaurant returns `409 CART_RESTAURANT_CONFLICT` unless `replace_cart=true` (which atomically clears old items, sets new `restaurant_id`, adds the dish, and bumps `version`).
- **Delivery-city rule (ADR-013):** `restaurant.city == profile.city` enforced on every `add_to_cart` (`409 CITY_MISMATCH`).
- **Duplicate dish behavior:** Adding a dish already in the cart increments quantity (`existing_qty + added_qty`). If the combined total exceeds `50`, reject with `400 INVALID_QUANTITY`.

---

## 4. REST API Contracts (`M2.4`, `M2.6`)

All endpoints **require Bearer auth** (`get_current_user` — returns `401` on missing/invalid/expired/revoked token).

| Method | Path | Body / Params | Success | Key Error Codes |
|---|---|---|---|---|
| `GET` | `/api/cart` | — | `200 CartSnapshotResponse` | `401` |
| `POST` | `/api/cart/items` | `{ "dish_id": "D0001", "quantity": 1, "replace_cart": false, "acknowledge_uncertain_allergen": false, "expected_version": null }` | `200 CartSnapshotResponse` | `400 INVALID_QUANTITY`, `401`, `404 DISH_NOT_FOUND`, `409 RESTAURANT_CLOSED`, `409 CITY_MISMATCH`, `409 CART_RESTAURANT_CONFLICT`, `409 CART_VERSION_CONFLICT`, `422 DIET_VIOLATION`, `422 ALLERGEN_VIOLATION`, `422 UNCERTAIN_ALLERGEN_ACK_REQUIRED` |
| `PATCH` | `/api/cart/items/{dish_id}` | `{ "quantity": 2, "expected_version": null }` (`0` removes item) | `200 CartSnapshotResponse` | `400 INVALID_QUANTITY`, `401`, `404 CART_ITEM_NOT_FOUND`, `409 RESTAURANT_CLOSED`, `409 CART_VERSION_CONFLICT` |
| `DELETE` | `/api/cart/items/{dish_id}` | optional `?expected_version=...` | `200 CartSnapshotResponse` | `401`, `404 CART_ITEM_NOT_FOUND`, `409 CART_VERSION_CONFLICT` |
| `DELETE` | `/api/cart` | optional `?expected_version=...` | `200 CartSnapshotResponse` | `401`, `409 CART_VERSION_CONFLICT` |

*(Strict Pydantic v2 `extra="forbid"` on request models so client-supplied `price`, `subtotal`, `tax`, `user_id`, etc. are rejected with `422`.)*

### Canonical `CartSnapshotResponse`
```json
{
  "cart_id": "uuid",
  "version": 3,
  "restaurant_id": "R001",
  "restaurant_name": "Chaat Hub 1",
  "restaurant_city": "Bengaluru",
  "is_open": true,
  "availability": { ... },
  "items": [
    {
      "dish_id": "D0001",
      "name": "Mysore Masala Dosa",
      "veg_type": "veg",
      "jain_friendly": false,
      "allergens": [],
      "allergen_metadata_status": "unknown_empty",
      "unit_price_inr": 343,
      "previous_unit_price_inr": null,
      "quantity": 2,
      "line_total_inr": 686,
      "prep_minutes": 10
    }
  ],
  "subtotal_inr": 686,
  "delivery_fee_inr": 0,
  "tax_inr": 0,
  "grand_total_inr": 686,
  "currency": "INR",
  "eta_minutes": 25,
  "location_source": "city_centroid_fallback",
  "price_changed": false,
  "price_deltas": [],
  "warnings": ["No allergens listed in source dataset; not verified allergen-free."]
}
```

---

## 5. Pricing Engine Rules (`pricing_service.py`)

- **Currency:** Whole integer **INR** (`_inr`), matching `dishes.price_inr`.
- **Unit price:** Always fetched from `dishes.price_inr` server-side.
- **Line total:** `unit_price_inr * quantity`.
- **Subtotal:** `sum(line_total_inr for item in items)` (`0` when cart empty).
- **Delivery fee:** `settings.delivery_fee_inr` when cart non-empty, else `0` (default **`0`** per ADR-003).
- **Tax:** Integer half-up rounding when `settings.tax_rate_bps > 0`: `(subtotal_inr * tax_rate_bps + 5000) // 10000` (default **`0`** per ADR-003).
- **Grand total:** `subtotal_inr + delivery_fee_inr + tax_inr`.
- **Price revalidation:**
  - On `GET /api/cart`: compare live `dishes.price_inr` against `cart_items.unit_price_snapshot_inr`. If changed, report `price_changed: true`, populate `price_deltas[]`, compute totals from live prices, and include a clear warning. (Option: keep read-only `GET /api/cart` non-mutating, and sync snapshots on next mutation or Stage 8 `preview_order` — clean & side-effect-free!).
  - On mutations (`POST`/`PATCH`): always write live `dishes.price_inr` into `unit_price_snapshot_inr` and include `price_deltas[]` if existing items drifted.

---

## 6. Versioning, Concurrency & Stage 8 Integration

- Every cart mutation runs in a single PostgreSQL transaction:
  1. Ensure cart row exists (`INSERT ... ON CONFLICT (user_id) DO NOTHING`).
  2. Lock row with **`SELECT ... FROM carts WHERE user_id = :uid FOR UPDATE`**.
  3. If `expected_version is not None` and `cart.version != expected_version` → rollback, return **`409 CART_VERSION_CONFLICT`** with `current_version`.
  4. Apply validations & item mutations.
  5. Increment `cart.version = cart.version + 1` (even when clearing to empty).
  6. Mark any `PENDING` `order_confirmations` for `cart.id` **and** any linked `PENDING` `high_value_approvals` as `INVALIDATED`.
  7. `COMMIT`.
- **Stage 8 hook:** `preview_order` binds `confirmation_id` to `(user_id, cart_id, cart_version, grand_total_inr)`. Any cart mutation invalidates pending confirmations automatically via step 6.

---

## 7. Backend Safety Enforcement (Zero Client/LLM Trust)

Every `POST /api/cart/items` (and `PATCH` increase) enforces **strict authenticated server-side `user_profiles`**:
- **Diet:** Uses `profile.diet` strictly — **no `?diet=` override exists on cart**.
- **Allergens:** Uses `profile.allergens` (normalized via `normalize_allergens()`); declared tag overlap → `422 ALLERGEN_VIOLATION`.
- **Fish heuristic:** Fish-named dishes (e.g., `D0352`) → `422 ALLERGEN_VIOLATION` for `fish`-allergic users.
- **Empty allergens:** Never treated as allergen-free; emits warning in `CartSnapshotResponse.warnings`.
- **Uncertain allergen (`Bhel Puri` / `gluten`):** Requires explicit `acknowledge_uncertain_allergen=true` on REST (or future MCP returns `422 UNCERTAIN_ALLERGEN_ACK_REQUIRED` with zero override flag).
- **Closed restaurant:** `closed_explicit` (`is_open: false`) **always** returns `409 RESTAURANT_CLOSED`. Clock-enforced `outside_hours` / `unknown_hours` also return `409 RESTAURANT_CLOSED`.
- **City:** `restaurant.city != profile.city` → `409 CITY_MISMATCH`.
- **No prompt-injection surface:** `restaurants.description` is never returned in cart responses or logged.

---

## 8. Database Migration Plan

**No migration required.** Existing schema at `0004_revoked_tokens` already contains:
- `carts` (`UNIQUE (user_id)`, `CHECK (version >= 1)`, `restaurant_id FK`)
- `cart_items` (`UNIQUE (cart_id, dish_id)`, `CHECK (quantity > 0 AND quantity <= 50)`, `CHECK (unit_price_snapshot_inr > 0)`)
- `order_confirmations` & `high_value_approvals` (status `INVALIDATED` supported)

---

## 9. File-by-File Implementation Plan

1. Create `backend/app/schemas/cart.py` — strict Pydantic v2 models (`extra="forbid"` on requests).
2. Create `backend/app/services/pricing_service.py` — pure integer INR pricing + rounding + price-delta builder.
3. Create `backend/app/services/cart_service.py` — transactional cart CRUD, `FOR UPDATE` locking, version bump, confirmation invalidation, safety & availability enforcement.
4. Create `backend/app/api/cart.py` — thin FastAPI router for the 5 endpoints above.
5. Modify `backend/app/main.py` — register `cart.router`.
6. Create `backend/tests/test_stage7_cart.py` — full test matrix below.

---

## 10. Test Matrix (`backend/tests/test_stage7_cart.py`)

1. Cart lifecycle: lazy creation on `GET /api/cart`, persistence across fresh client/session, empty cart retained with `version` incremented on clear.
2. Item CRUD: add (`D0001`), duplicate dish merges qty, update qty, qty `0` removes item, delete item, clear cart.
3. Quantity validation: `0` (on add), `-1`, `51`, merged `30 + 25 = 55 > 50` → `400`/`422`.
4. Single-restaurant rule: adding `D0026` (`R002`) after `D0001` (`R001`) → `409 CART_RESTAURANT_CONFLICT`; `replace_cart=true` succeeds and bumps version.
5. Pricing & rounding: default ₹0 fee / ₹0 tax (`2 × ₹343 = ₹686`), configurable non-zero fee & `tax_rate_bps` rounding check, client-supplied `price` rejected (`422 extra="forbid"`).
6. Price change revalidation: update a test dish's DB price in `twiggy_genie_test`, call `GET /api/cart`, verify `price_changed == true` and `price_deltas` populated (restore price in test cleanup).
7. Closed & city enforcement: all 9 `is_open: false` restaurants rejected (`409 RESTAURANT_CLOSED`); cross-city dish rejected (`409 CITY_MISMATCH`).
8. Diet enforcement: `veg` rejects `nonveg`/`egg`; `jain` rejects `jain_friendly=false`; `eggetarian` allows `egg` and rejects `nonveg`.
9. Allergen enforcement: declared allergen blocked (`422 ALLERGEN_VIOLATION`); `D0352` (`Fish Fry`, `allergens: []`) blocked for `fish`-allergic user; `D0001` (`allergens: []`) carries empty-allergen warning; `Bhel Puri` (`D0106`) requires `acknowledge_uncertain_allergen=true` for `gluten`-allergic user.
10. User isolation & auth: missing/revoked JWT → `401`; User A cannot read/modify User B's cart.
11. Versioning & concurrency: version increments on every mutation; stale `expected_version` → `409 CART_VERSION_CONFLICT`; concurrent adds serialize safely via `FOR UPDATE` (no lost updates); pending `OrderConfirmation` & `HighValueApproval` rows are marked `INVALIDATED` on cart mutation.
12. Regression: existing 100 tests pass unchanged.

---

## 11. Risks & Unresolved Decisions

1. **Duplicate-dish add when cart already has dish:** Proposed behavior increments existing quantity (`existing + qty`, failing if `> 50`). Confirm if you prefer *increment* (standard UX) vs *replace*.
2. **Optional `expected_version` on REST:** Making `expected_version` optional keeps simple API/eval callers ergonomic while enabling strict optimistic locking for UI/concurrent clients.
3. **Explicit `acknowledge_uncertain_allergen` on REST only:** Keep REST flag available for human acknowledgement, while future MCP `add_to_cart` omits any override/ack flag per Stage 1 `MCP_TOOL_CONTRACTS.md`.
