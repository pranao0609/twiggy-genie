# STAGE 5 IMPLEMENTATION REPORT — Restaurant & Menu Catalogue API (`M2`)

**Date:** December 22, 2026  
**Database Revision:** `0004_revoked_tokens (head)` (no schema migrations required)  
**Test Database:** Isolated PostgreSQL 17.7 (`twiggy_genie_test`, port `5433`)

---

## 1. Implemented Endpoints (All 5 Approved)

| Method | Path | Auth | Behavior |
|---|---|---|---|
| `GET` | `/api/restaurants` | Optional Bearer | Search, filter, sort (`relevance\|eta\|rating\|price` with `id ASC` tie-breaker), paginate (`page`, `page_size <= 50`). `only_open=true` filters by `is_orderable`. |
| `GET` | `/api/restaurants/{restaurant_id}` | Optional Bearer | Single restaurant detail with `availability`, `dish_count`, ETA, distance, `location_source`, UI-only `description` + `description_untrusted: true`. |
| `GET` | `/api/restaurants/{restaurant_id}/availability` | Optional Bearer | Exact `Asia/Kolkata` availability evaluation with optional timezone-aware `?at_time=...` parameter (naive timestamps rejected with `422`). |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Optional Bearer | Full restaurant menu (25 dishes for `R001`–`R120`, optional dish filters) with `safety_status`, `allergen_metadata_status`, `allergen_metadata_note`, and `allergen_disclaimer`. |
| `GET` | `/api/restaurants/{restaurant_id}/dishes/{dish_id}` | Optional Bearer | Single dish detail enforcing `dish.restaurant_id == restaurant_id` (cross-restaurant mismatch returns `404 DISH_NOT_FOUND`). |

---

## 2. Files Created & Modified

- **Created:**
  - `backend/app/services/eta_service.py` — Haversine (`R=6371.0`), road factor `1.30`, urban speed `22.0 km/h`, `5 min` buffer.
  - `backend/app/services/availability_service.py` — `ZoneInfo("Asia/Kolkata")` operating-hours parser supporting overnight schedules (`18:00-02:00`), `closed_explicit`, `outside_hours`, `unknown_hours`.
  - `backend/app/policy/__init__.py` & `backend/app/policy/safety.py` — deterministic `ProfileDiet` ↔ `DishVegType` mapping, canonical allergen overlap, fish-name hard block, empty-allergen `"unknown_empty"`, uncertain `Bhel Puri`/gluten flagging.
  - `backend/app/schemas/catalogue.py` — strict Pydantic v2 models containing ONLY real dataset fields (no fabricated dish descriptions/ingredients).
  - `backend/app/services/catalogue_service.py` — reusable read-only query/filter/sort/paginate service layer.
  - `backend/app/api/catalogue.py` — FastAPI router registering the 5 approved endpoints.
  - `backend/tests/test_stage5_catalogue.py` — 12 test functions covering all planned Stage 5 cases.
  - `docs/stage-5/STAGE_5_IMPLEMENTATION_REPORT.md` (this report).
- **Modified:**
  - `backend/app/auth/dependencies.py` — added `get_optional_auth` (reads raw `Authorization` header directly so non-Bearer schemes like `Basic ...` return `401`, while omitted header returns `None`).
  - `backend/app/main.py` — registered `catalogue.router`.
  - `README.md` — documented Stage 5 endpoints and current status.

---

## 3. Filter, Availability & Safety Behavior

- **Filters:** `city` (defaults to authenticated profile city), `cuisine`, `query` (never searches `restaurants.description`), `diet`, `veg_type`, `jain_friendly` (never inferred from dish name), `min_price_inr`/`max_price_inr`, `max_eta_minutes`, `min_rating`, `spice_min`/`spice_max` (`0..5`, preserving `430` `spice_level=0` dishes), `exclude_allergens` (canonicalized & merged with profile allergens), `only_open` (filters by `is_orderable`), `sort_by`, `page`, `page_size`.
- **Availability (`ENFORCE_OPEN_HOURS_CLOCK=false` default, `Asia/Kolkata`):**
  - `is_open: false` → `closed_explicit`, **always** `is_orderable: false` (all 9 closed restaurants).
  - Outside hours → `outside_hours`, `is_orderable: true` when clock enforcement is off; `false` when enabled.
  - Missing/invalid hours → `unknown_hours`, `is_within_open_hours: null`, `is_orderable: true` when clock enforcement is off; `false` when enabled.
- **Safety:**
  - `restaurants.description` excluded from search queries and flagged `description_untrusted: true` (REST UI-only; excluded from future MCP outputs).
  - Empty `allergens: []` reported as `allergen_metadata_status: "unknown_empty"` with explicit disclaimer (`"No allergens listed in source dataset; not verified allergen-free."`).
  - Fish-named dishes (e.g., `D0352` `Fish Fry`, `allergens: []`) blocked for `fish`-allergic users (`safety_status: "blocked"`).
  - `Bhel Puri` (e.g., `D0106`) marked `safety_status: "uncertain"` for `gluten`-allergic users.
  - Non-Bearer, malformed, invalid, expired, and revoked `Authorization` headers all return `401`.

---

## 4. Verification Results

- **`python -m compileall -q app alembic scripts tests`:** exit `0`
- **`python -m ruff check app scripts tests`:** `All checks passed!`
- **Dataset audit (`python scripts/audit_dataset.py`):** `restaurants: 120`, `dishes: 3000`, `closed_restaurant_count: 9`, `spice_level_zero_count: 430`, `empty_allergens_count: 875`, `fish_named_missing_fish_tag_count: 93` (source records untouched)
- **OpenAPI verification:** all 5 catalogue routes registered cleanly alongside existing `/health`, `/ready`, `/api/auth/*`, `/api/eval/token`, `/api/profile`, `/api/addresses`
- **`python -m pytest -q`:** **`87 passed, 1 warning in 19.00s`** (49 Stage 2–4 regression tests + 12 Stage 5 tests + 26 Stage 5.1 hardening assertions)
- **`git diff --check`:** exit `0` (clean whitespace; LF/CRLF notices only)

---

## 5. Stage 5.1 Targeted Hardening Pass

1. **Direct naive-datetime rejection (`backend/app/services/availability_service.py`):**
   - `evaluate_availability()` now independently raises `ValueError` when `at_time.tzinfo is None or at_time.utcoffset() is None`.
   - `get_restaurant_availability()` mirrors the `utcoffset() is None` check and preserves HTTP `422 INVALID_INPUT` for REST callers.
2. **REST browsing `diet` override semantics (`docs/stage-1/REST_API_CONTRACT.md`, `backend/app/services/catalogue_service.py`):**
   - Explicitly documented that `?diet=...` override is permitted **for human REST catalogue browsing only**.
   - `exclude_allergens` always **merges** with profile allergens and never weakens profile restrictions.
   - Future cart, order, and MCP operations **must** strictly enforce profile `diet` and `allergens` server-side with zero widening.
3. **New targeted tests (`backend/tests/test_stage5_catalogue.py`):**
   - `test_calculate_eta_formula_and_five_minute_floor` (exact Haversine × `1.30` / `22.0 km/h` × `60` + `prep_minutes`, plus `5 min` floor).
   - `test_monotonic_sorting_with_id_tie_breaker` (verified monotonic `rating DESC`, `eta ASC`, `price ASC`, `id ASC`).
   - `test_authenticated_allergen_merge_cannot_weaken_profile` (profile `peanut` + query `soy` excludes both).
   - `test_menu_endpoint_filters_and_invalid_ranges` (`veg_type`, `jain_friendly`, price, spice, `exclude_allergens`, invalid range `422`).
   - `test_catalogue_endpoints_are_read_only_405` (`POST`/`PUT`/`PATCH`/`DELETE` across all 5 endpoints → 20 parametrized cases).
   - `test_evaluate_availability_rejects_naive_datetime_directly` (direct `ValueError`).
   - `test_rest_browsing_explicit_diet_override_is_intentional`.
   - Removed unused `timedelta` assertion.

---

## 6. Outstanding Limitations & Boundary

- **Not implemented (per Stage 5 boundary):** carts, orders, order simulator, `/mcp` Streamable HTTP tools, LangGraph Genie agent.
- **Real-world note:** `ENFORCE_OPEN_HOURS_CLOCK` defaults to `false` per Stage 1 ADR-004; enable in deployments requiring live clock-time gating.
- One upstream deprecation warning remains (`starlette.testclient` httpx warning).

Stopped cleanly at Stage 5 exit gate. Ready for review before starting Stage 6.
