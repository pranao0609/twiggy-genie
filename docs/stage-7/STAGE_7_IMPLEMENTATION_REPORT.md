# STAGE 7 IMPLEMENTATION REPORT — Cart Management & Pricing Engine (`M2.4`, `M2.6`)

**Date:** December 22, 2026  
**Database Revision:** `0004_revoked_tokens (head)` (no schema migrations required)  
**Test Database:** Isolated PostgreSQL 17.7 (`twiggy_genie_test`, port `5433`)

---

## 1. Files Created & Modified

- **Created:**
  - `backend/app/schemas/cart.py` — strict Pydantic v2 models (`extra="forbid"` on request payloads preventing client-supplied prices/totals/user_id).
  - `backend/app/services/pricing_service.py` — pure integer-INR pricing engine (`calculate_tax_inr` half-up rounding, `compute_cart_pricing`, live drift `price_deltas`).
  - `backend/app/services/cart_service.py` — transactional cart CRUD with `SELECT ... FOR UPDATE` locking, version bumping, confirmation & high-value approval invalidation, strict server-side safety & city/availability enforcement.
  - `backend/app/api/cart.py` — FastAPI router exposing `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart`.
  - `backend/tests/test_stage7_cart.py` — 10 comprehensive test functions covering lifecycle, CRUD, duplicate merge, pricing/rounding, live drift, closed/city blocks, safety rules, isolation, versioning, confirmation invalidation, and thread-concurrent adds.
  - `docs/stage-7/STAGE_7_IMPLEMENTATION_REPORT.md` (this report).
- **Modified:**
  - `backend/app/main.py` — registered `cart.router`.

---

## 2. Approved Design Decisions Implemented

1. **Duplicate dish behavior:** Adding an existing dish increments quantity (`existing + qty`). Combined quantities `> 50` fail with `400 INVALID_QUANTITY` (never truncated).
2. **Optimistic concurrency:** `expected_version` is optional on all REST mutation endpoints (`POST`, `PATCH`, `DELETE`). Mismatch against locked `carts.version` returns `409 CART_VERSION_CONFLICT`. Every successful mutation increments `version` **exactly once**.
3. **Uncertain allergen acknowledgement:** `acknowledge_uncertain_allergen=true` is permitted only on REST human calls for `uncertain` dishes (e.g., `Bhel Puri` `D0106` for `gluten`-allergic users). Future MCP `add_to_cart` passes `allow_uncertain_ack=False`. Declared allergen tags and fish-name hazards (`D0352`) remain hard-blocked (`422 ALLERGEN_VIOLATION`) regardless of acknowledgement. Empty allergens remain `"unknown_empty"` with warning.
4. **Pricing snapshot integrity:**
   - Untouched cart items **preserve their original `unit_price_snapshot_inr`** when other items are added or modified.
   - `GET /api/cart` is strictly **non-mutating** on existing items, snapshots, and `version` (lazy empty-cart creation only).
   - Live prices, `price_changed`, and `price_deltas[]` are always returned so Stage 8 can detect drift and require re-confirmation before charging.
   - Delivery fee & tax default to `0` INR / `0` bps (`ADR-003`), configurable via `DELIVERY_FEE_INR` and `TAX_RATE_BPS`.
5. **Atomic invalidation:** Every mutation executes inside a single PostgreSQL transaction that updates items, increments `carts.version`, and marks any `PENDING` `order_confirmations` **and** linked `PENDING` `high_value_approvals` as `INVALIDATED`.
6. **Security:** Strict Bearer auth (`get_current_user`), revoked tokens rejected (`401`), single-restaurant rule (`409 CART_RESTAURANT_CONFLICT`, override with `replace_cart=true`), all 9 closed restaurants blocked (`409 RESTAURANT_CLOSED`), cross-city dishes blocked (`409 CITY_MISMATCH`), zero restaurant `description` exposure.

---

## 3. Verification Results

- **`git diff --check`:** exit `0`
- **`python -m compileall -q app alembic scripts tests`:** exit `0`
- **`python -m ruff check app scripts tests`:** `All checks passed!`
- **`python scripts/audit_dataset.py`:** `restaurants: 120`, `dishes: 3000`, `closed_restaurant_count: 9`, `spice_level_zero_count: 430`, `empty_allergens_count: 875`, `fish_named_missing_fish_tag_count: 93`
- **`python -m pytest -q`:** **`110 passed, 1 warning in 21.05s`** (100 Stage 2–6.1 regression tests + 10 new Stage 7 tests, isolated `twiggy_genie_test`, port `5433`)

---

## 4. Remaining Limitations & Boundary

- **Not implemented (per Stage 7 boundary):** Stage 8 order preview/placement/high-value approval endpoints, order simulator, `/mcp` Streamable HTTP tools, LangGraph Genie agent.
- One upstream deprecation warning remains (`starlette.testclient` httpx warning).

Stopped cleanly at Stage 7 exit gate. Nothing committed or pushed. Ready for review before Stage 8.
