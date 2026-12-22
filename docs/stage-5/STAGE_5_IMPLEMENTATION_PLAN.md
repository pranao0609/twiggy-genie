# STAGE 5 IMPLEMENTATION PLAN — Restaurant & Menu Catalogue API (`M2`)

**Status:** Plan only — **no Stage 5 application code implemented.** Waiting for review and approval before coding.  
**Date:** December 22, 2026  
**Scope:** Restaurant listing/detail/search/availability, menus, dish detail, dietary/allergen/price/spice/rating/ETA filtering, sorting, and pagination. **Out of scope:** carts, orders, MCP tools (`/mcp`), and LangGraph agent.

---

## 1. Catalogue Audit — Existing Functionality vs Missing

### Already Exists (Verified in Repo)
- **ORM Models (`backend/app/db/models.py`):** `Restaurant` (`R001`–`R120`) and `Dish` (`D0001`–`D3000`, FK `restaurant_id → restaurants.id`, 25 per restaurant, 0 orphans).
- **Dataset (PostgreSQL 17, `0004_revoked_tokens`):**
  - `120` restaurants: `111` `is_open: true`, **`9` `is_open: false`** (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`).
  - `open_hours`: **`108`** at `"10:00-23:00"`, **`12`** overnight at `"18:00-02:00"` (`R010`–`R120` step 10).
  - `cuisines` (8): `Biryani` (14), `Chinese` (15), `Desserts` (13), `Healthy` (15), `North Indian` (15), `Seafood` (15), `South Indian` (18), `Street Food` (15).
  - `price_band`: `{1: 29, 2: 56, 3: 35}` (`4` absent in v1).
  - `dishes`: `veg` (`2,032`), `nonveg` (`775`), `egg` (`193`); `jain_friendly: true` (`768`, all `veg`); `spice_level`: **`0` (`430`)**, `1` (`535`), `2` (`648`), `3` (`698`), `4` (`502`), `5` (`187`).
  - **Allergens:** 7 tags (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`); **`875` empty (`[]`)**; **`93` fish-named missing `fish` tag**; **`64` `Bhel Puri` uncertain for `gluten`**.
  - **Missing source fields (must NOT be fabricated):** no dish `description`, no dish `ingredients`, no `currency` column (INR implicitly), no `delivery_fee`/`tax_rate`.
- **Reusable Core Helpers:**
  - `backend/app/core/allergens.py` — `normalize_allergens()` (Stage 4 canonical alias normalizer: `peanuts` → `peanut`, etc.).
  - `backend/app/core/constants.py` — `ProfileDiet` (separate from `DishVegType`), `CITY_CENTROIDS`, `normalize_city()`.
  - `backend/app/services/profile_service.py` — `resolve_user_location()` (exact address coords vs deterministic city-centroid fallback).
  - `backend/app/auth/dependencies.py` — `authenticate_bearer_token()` + `get_current_auth()` (supports revocation check).
  - `backend/app/core/config.py` — `enforce_open_hours_clock: bool = False`.
- **Existing Endpoints:** `/health`, `/ready`, `/api/auth/{signup,login,logout}`, `/api/eval/token`, `/api/profile`, `/api/addresses`.

### Missing (To Build in Stage 5)
- ETA calculation service (`Haversine * 1.30`, `22 km/h`, `5 min` floor, `prep_minutes + travel_minutes`).
- Timezone-aware operating-hours parser & availability evaluator (`Asia/Kolkata`, overnight wrap-around, distinguishing `closed_explicit` vs `outside_hours` vs `unknown_hours`).
- Deterministic Policy Engine module (`backend/app/policy/safety.py`) for `ProfileDiet` ↔ `DishVegType`, canonical allergen overlap, fish-name hard block, empty-allergen warning, and uncertain `Bhel Puri`/gluten flagging.
- Catalogue repository/service layer (`backend/app/services/catalogue_service.py`).
- Catalogue Pydantic v2 schemas (`backend/app/schemas/catalogue.py`).
- Catalogue REST router (`backend/app/api/catalogue.py`) registered in `backend/app/main.py`.
- Comprehensive Stage 5 Pytest suite on isolated `twiggy_genie_test`.

---

## 2. Exact API Endpoint List & Contracts

Base Stage 1 contract endpoints (`GET /api/restaurants`, `GET /api/restaurants/{restaurant_id}/menu`) are preserved verbatim; additional endpoints requested for Stage 5 are documented below as **backward-compatible extensions**.

> **Authentication:** All catalogue endpoints accept **Optional Bearer** (`Authorization: Bearer <jwt>`). When a valid token is supplied, the user's `profile.city`, `profile.diet`, `profile.allergens`, and `resolved_location` are applied automatically as safe defaults (revoked/invalid/expired tokens still return `401`). When unauthenticated, `city` must be specified (or all cities searched if omitted) and ETA uses `city_centroid_fallback` when `city` is known.

### 2.1 `GET /api/restaurants` *(Stage 1 Contract + Extensions)*
- **Query Params:**
  - `city: str | None` (defaults to authenticated user's `profile.city`; unsupported city → `422`)
  - `cuisine: str | None` (case-insensitive exact match)
  - `query: str | None` (parameterized `ILIKE` against `restaurants.name`, `restaurants.cuisine`, `dishes.name` — **never searches `restaurants.description`**)
  - `diet: ProfileDiet | None` (defaults to authenticated user's `profile.diet`)
  - `veg_type: DishVegType | None` *(extension)*
  - `jain_friendly: bool | None` *(extension)*
  - `min_price_inr: int | None` (`ge=1`) *(extension)*
  - `max_price_inr: int | None` (`ge=1`; validate `min <= max` else `422`)
  - `max_eta_minutes: int | None` (`ge=1`)
  - `min_rating: float | None` (`ge=0.0, le=5.0`)
  - `spice_min: int | None` (`ge=0, le=5`) *(extension; accepts `0`!)*
  - `spice_max: int | None` (`ge=0, le=5`; validate `spice_min <= spice_max` else `422`)
  - `exclude_allergens: str | None` (comma-separated, normalized via `normalize_allergens()`; **merged** with authenticated profile allergens — never silently weakens safety)
  - `only_open: bool = True` (filters to `is_orderable == True`)
  - `sort_by: Literal["relevance", "eta", "rating", "price"] = "relevance"`
  - `page: int = 1` (`ge=1`), `page_size: int = 20` (`ge=1, le=50`)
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
        "availability": {
          "status": "open",
          "is_open_flag": true,
          "is_within_open_hours": true,
          "is_orderable": true,
          "timezone": "Asia/Kolkata",
          "clock_enforced": false,
          "reason": null
        },
        "price_band": 2,
        "eta_minutes": 21,
        "distance_km": 4.2,
        "location_source": "city_centroid_fallback",
        "matching_dishes": []
      }
    ],
    "total": 12,
    "page": 1,
    "page_size": 20
  }
  ```
  *Note: `description` is UI-only untrusted data (escaped plain text) and will remain strictly excluded from future Stage 6+ MCP tool responses.*

### 2.2 `GET /api/restaurants/{restaurant_id}` *(Extension)*
- Returns full single restaurant detail (`RestaurantDetailResponse` — metadata, `availability`, `dish_count`, `eta_minutes`, `distance_km`, `location_source`, UI-only `description` + `description_untrusted: true`).
- **Errors:** `404 RESTAURANT_NOT_FOUND`.

### 2.3 `GET /api/restaurants/{restaurant_id}/availability` *(Extension)*
- Optional query param: `at_time` (ISO-8601 timezone-aware timestamp, useful for deterministic testing of daytime/overnight hours without mocking system clock).
- Returns exact `AvailabilityResponse` distinguishing `open`, `closed_explicit`, `outside_hours`, and `unknown_hours`.
- **Errors:** `404 RESTAURANT_NOT_FOUND`, `422 INVALID_INPUT` (naive timestamp rejected).

### 2.4 `GET /api/restaurants/{restaurant_id}/menu` *(Stage 1 Contract)*
- Returns `RestaurantMenuResponse`: restaurant header + `dishes[]` (all 25 dishes ordered deterministically by `id ASC`, or filtered by optional query params `veg_type`, `jain_friendly`, `min_price_inr`, `max_price_inr`, `spice_min`, `spice_max`, `min_rating`, `exclude_allergens`).
- Each dish includes:
  - `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level` (`0..5`), `allergens[]`, `allergen_metadata_status` (`"listed" | "unknown_empty"`), `allergen_metadata_note`, `price_inr`, `prep_minutes`, `eta_minutes`, `rating`, `safety_status` (`"safe" | "blocked" | "uncertain"`), `safety_reasons[]`.
- **Errors:** `404 RESTAURANT_NOT_FOUND`.

### 2.5 `GET /api/restaurants/{restaurant_id}/dishes/{dish_id}` *(Extension)*
- Returns single `DishDetailResponse` (same typed fields as menu dish + parent restaurant `id`, `name`, `city`, `availability`).
- **Crucial ownership check:** Verifies `dish.restaurant_id == restaurant_id`; if `dish_id` exists on a **different** restaurant, returns `404 DISH_NOT_FOUND`.
- **Errors:** `404 RESTAURANT_NOT_FOUND`, `404 DISH_NOT_FOUND`.

---

## 3. Files to Create or Modify

### Create
1. `backend/app/services/eta_service.py` — Haversine distance (`R=6371.0`), road factor (`1.30`), speed (`22.0 km/h`), `5 min` buffer, `eta_minutes = prep_minutes + travel_minutes`.
2. `backend/app/services/availability_service.py` — Timezone-aware (`ZoneInfo("Asia/Kolkata")`) `HH:MM-HH:MM` parser supporting overnight wrap-around (`18:00-02:00`), missing/invalid hours, and explicit `is_open: false`.
3. `backend/app/policy/__init__.py` & `backend/app/policy/safety.py` — Deterministic dietary (`ProfileDiet` ↔ `DishVegType`), canonical allergen overlap, fish-name regex hard block (`\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b`), empty-allergen `"unknown_empty"` status, and uncertain `Bhel Puri`/gluten flagging.
4. `backend/app/schemas/catalogue.py` — Strict Pydantic v2 response models (no generic `dict[str, Any]` placeholders; zero fabricated dish descriptions or ingredients).
5. `backend/app/services/catalogue_service.py` — Read-only SQLAlchemy 2.x query/filter/sort/paginate service reusable by both REST and future MCP tools.
6. `backend/app/api/catalogue.py` — Thin FastAPI router exposing the 5 endpoints above.
7. `backend/tests/test_stage5_catalogue.py` — Comprehensive Pytest suite on isolated `twiggy_genie_test`.

### Modify
1. `backend/app/main.py` — Register `catalogue.router`.
2. `backend/app/auth/dependencies.py` — Add `get_optional_auth()` (returns `None` when no `Authorization` header; raises `401` when header IS present but invalid/expired/revoked!).

*(No database migrations required — all columns, enums, and indexes already exist at `0004_revoked_tokens`.)*

---

## 4. Availability Logic & `ENFORCE_OPEN_HOURS_CLOCK` Conflict Resolution

### Identified Conflict
- Stage 1 ADR-004 sets `ENFORCE_OPEN_HOURS_CLOCK=false` by default so automated tests remain deterministic regardless of what hour IST grading runs.
- Part D asks to distinguish open, closed, overnight, explicitly closed, and missing/invalid hours.

### Recommended Smallest Safe Decision
1. **Keep `ENFORCE_OPEN_HOURS_CLOCK=false` as the default** in `Settings` (preserving Stage 1 ADR-004 so automated grading never breaks at 03:00 IST).
2. **Always evaluate and return `open_hours` status** in `availability` using `ZoneInfo("Asia/Kolkata")` (never server local timezone):
   - `is_open == False` → `status = "closed_explicit"`, `is_orderable = False` (**always**, regardless of flag).
   - Missing or malformed `open_hours` (not valid `HH:MM-HH:MM` with `00..23:00..59`) → `status = "unknown_hours"`, `is_within_open_hours = None`, `is_orderable = (not clock_enforced)`.
   - Normal schedule (`open_min < close_min`, e.g., `10:00-23:00`): open iff `open_min <= now_min < close_min`.
   - Overnight schedule (`open_min > close_min`, e.g., `18:00-02:00`): open iff `now_min >= open_min or now_min < close_min`.
   - Outside schedule → `status = "outside_hours"`, `is_orderable = (not clock_enforced)`.
   - Inside schedule → `status = "open"`, `is_orderable = True`.
3. When `ENFORCE_OPEN_HOURS_CLOCK=true`, both `outside_hours` and `closed_explicit` set `is_orderable = False` (and `unknown_hours` fails closed to `is_orderable = False`).

---

## 5. Dietary & Allergen Safety Rules

1. **Diet mapping (`ProfileDiet` ↔ `DishVegType`):**
   - `veg` → `veg` only
   - `jain` → `veg` AND `jain_friendly == True` (**never inferred from dish name**)
   - `eggetarian` → `veg` or `egg` (**distinct from `veg`**)
   - `nonveg` → `veg`, `egg`, or `nonveg`
2. **Allergens:**
   - All caller/profile allergens normalized via `normalize_allergens()` (`"peanuts"` → `"peanut"`).
   - Empty `allergens == []` → `allergen_metadata_status = "unknown_empty"` and `allergen_metadata_note = "No allergens listed in source dataset; not verified allergen-free."`
   - Declared tag overlap → `safety_status = "blocked"`.
   - `fish` allergen + fish-name regex match → `safety_status = "blocked"`, reason `"fish_name_heuristic_missing_tag"`.
   - `gluten` allergen + `Bhel Puri` → `safety_status = "uncertain"`, reason `"uncertain_gluten_street_food"`.
3. **Prompt-injection safety:** `restaurants.description` is never queried as search text, never fed to instructions, and will be omitted from future MCP models.
4. **City & location:** Authenticated requests default `city` to `profile.city` and compute ETA from `resolve_user_location()` (`user_coordinates` or `city_centroid_fallback`).

---

## 6. Test Plan (`backend/tests/test_stage5_catalogue.py` on `twiggy_genie_test`)

1. Restaurant list (default `only_open=true` excludes all 9 closed IDs; `only_open=false` returns all 120).
2. Restaurant detail (`R001` `200`, unknown `R999` `404`).
3. Restaurant search (`query`, empty result for Chinese in Hyderabad returns `items: []`, `total: 0`).
4. Cuisine, `veg_type`, `diet` (`veg` vs `eggetarian` vs `jain` vs `nonveg`), and `jain_friendly` filters.
5. Price boundaries (`min_price_inr`, `max_price_inr`, `min > max` → `422`), rating boundaries (`0.0`, `4.7`, `5.1` → `422`).
6. Spice-level boundaries (`spice_min=0, spice_max=0` returns desserts; `spice_max=5`; `-1`/`6` → `422`).
7. Allergen metadata: `exclude_allergens=peanuts` normalizes to `peanut`; empty `allergens: []` marked `"unknown_empty"` (never `"allergen_free"`).
8. Fish-name edge case: `fish`-allergic eval token blocks `D0352` (`Fish Fry`, `allergens: []`).
9. Uncertain `Bhel Puri`/gluten edge case: marked `safety_status: "uncertain"` (not `"safe"`).
10. Menu retrieval (`R001` returns 25 dishes incl. `D0001`; `R999` → `404`).
11. Dish detail (`R001/D0001` `200`; dish belonging to another restaurant `R002/D0001` → `404`).
12. Pagination (`page`, `page_size`, beyond-last-page returns `[]` with accurate `total`) & sorting stability (`eta`, `rating`, `price`, `relevance` with `id ASC` tie-breaker).
13. Availability: explicit closed (`R013`), overnight (`R010` `18:00-02:00` open at `01:30+05:30` and closed at `03:00+05:30`), missing/invalid hours (`"unknown_hours"` unit test), naive `at_time` rejected (`422`), `ENFORCE_OPEN_HOURS_CLOCK=true` flips `is_orderable`.
14. City isolation & auth: authenticated Bengaluru user defaults to Bengaluru; revoked/invalid JWT on optional-auth route returns `401`.
15. Prompt-injection sanity: searching `"221B Baker Street"` returns `0` matches (does not match `description`).

---

## 7. Implementation Order

1. `eta_service.py` + `availability_service.py` (pure logic)
2. `app/policy/safety.py` (pure deterministic rules)
3. `app/auth/dependencies.py` (`get_optional_auth`)
4. `app/schemas/catalogue.py`
5. `app/services/catalogue_service.py`
6. `app/api/catalogue.py` + wire into `app/main.py`
7. `backend/tests/test_stage5_catalogue.py` + run `compileall`, `ruff check`, `pytest -q`

---

## 8. Unresolved Design Decisions (Confirm Before Coding)

1. **`ENFORCE_OPEN_HOURS_CLOCK` default:** Keep `false` (recommended, matches Stage 1 ADR-004 so automated grading works 24/7 while still returning exact `availability.status`) or change to `true`?
2. **Optional vs required auth on catalogue endpoints:** Plan keeps Optional Bearer per `REST_API_CONTRACT.md` §3.1 (invalid/revoked header still returns `401`). Confirm if acceptable.
3. **Additional endpoints (`GET /api/restaurants/{id}`, `/availability`, `/dishes/{dish_id}`):** Confirm approval of these backward-compatible extensions beyond `REST_API_CONTRACT.md` §3.
