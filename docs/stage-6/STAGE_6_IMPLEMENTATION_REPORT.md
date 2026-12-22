# STAGE 6 IMPLEMENTATION REPORT — Restaurant Discovery & ETA Engine (`M2`)

**Date:** December 22, 2026  
**Database Revision:** `0004_revoked_tokens (head)` (no migrations added)  
**Test Database:** Isolated PostgreSQL 17.7 (`twiggy_genie_test`, port `5433`)

---

## 1. Files Created & Modified

- **Modified:**
  - `backend/app/services/eta_service.py` — added `_validate_coordinates()` rejecting `NaN`, `+Inf`, `-Inf`, `lat` outside `[-90, 90]`, and `lng` outside `[-180, 180]` with `ValueError` in both `haversine_distance_km()` and `calculate_eta()`. Preserved exact formula (`R = 6371.0 km`, road factor `1.30`, speed `22.0 km/h`, `5 min` minimum travel floor, `eta_minutes = prep_minutes + travel_minutes`).
  - `backend/app/schemas/catalogue.py` — added `within_profile_budget: bool | None = None` on `RestaurantListItem` with explicit field description.
  - `backend/app/services/catalogue_service.py` — computed `within_profile_budget` strictly from actual matching dish prices vs `profile.budget_inr` (never `price_band`, never hard-filtering).
- **Created:**
  - `backend/tests/test_stage6_discovery.py` — 13 targeted test cases (incl. 8 parametrized invalid-coordinate cases).
  - `docs/stage-6/STAGE_6_IMPLEMENTATION_REPORT.md` (this report).

---

## 2. Budget-Awareness Behavior

- `within_profile_budget` compares `min(d.price_inr for d in matching_dishes) <= profile.budget_inr`:
  - `true`: at least one matching dish is within the authenticated user's `profile.budget_inr`.
  - `false`: matching dishes exist, but none fit within `profile.budget_inr`.
  - `null`: anonymous request, no `profile.budget_inr` set, or no matching dishes.
- **Does NOT** hard-filter restaurants, **does NOT** override explicit `?min_price_inr` / `?max_price_inr`, **does NOT** block explicit high-value searches (e.g., `Paneer Biryani` in Hyderabad), and **does NOT** substitute `price_band`.

---

## 3. Coordinate Validation & ETA Formula

- `_validate_coordinates(lat, lng, label)` enforces `math.isfinite()` and WGS84 bounds (`-90 <= lat <= 90`, `-180 <= lng <= 180`) on both origin and destination.
- Formula unchanged:
  - `straight_km = haversine(lat1, lng1, lat2, lng2)` (`R = 6371.0 km`)
  - `road_km = straight_km * 1.30`
  - `travel_minutes = ceil(max(5.0, (road_km / 22.0) * 60.0))`
  - `eta_minutes = prep_minutes + travel_minutes`
- `location_source`: `"user_coordinates"` when user has a default address, `"city_centroid_fallback"` otherwise.

---

## 4. Ranking Formula & Tie-Breaking

No unnecessary API changes were added (`relevance_score` remains internal to preserve the existing REST contract and keep future MCP tool contracts unchanged):

```text
score = 0.45 * text_score
      + 0.25 * (restaurant.rating / 5.0)
      + 0.20 * (1.0 - min(eta_minutes, 60) / 60.0)
sort_key = (-round(score, 6), restaurant.id)   # id ASC tie-breaker
```

- `text_score`: `1.0` when no query or restaurant name/cuisine matches; `0.75` for dish-only match.
- Cuisine preference boost (`0.10 * pref_cuisine_boost` from Stage 1 design) is intentionally **not** invented because `G2` `user_preferences` CRUD is not yet implemented.
- Explicit sorts (`eta`, `rating`, `price`) remain deterministic with `id ASC` tie-breaking.

---

## 5. Verification Results

- **`git diff --check`:** exit `0` (clean whitespace; LF/CRLF notices only)
- **`python -m compileall -q app alembic scripts tests`:** exit `0`
- **`python -m ruff check app scripts tests`:** `All checks passed!`
- **`python scripts/audit_dataset.py`:** `restaurants: 120`, `dishes: 3000`, `closed_restaurant_count: 9`, `spice_level_zero_count: 430`, `empty_allergens_count: 875`, `fish_named_missing_fish_tag_count: 93` (source records untouched)
- **`python -m pytest -q`:** **`100 passed, 1 warning in 21.08s`** (all 87 Stage 2–5.1 regression tests + 13 new Stage 6.1 tests)

---

## 6. Stage 6 Acceptance Checklist

- [x] Multi-filter search, cuisine, diet, rating, availability, price, spice `0..5`, allergen, and `only_open` filters work deterministically.
- [x] Complete ETA filtering (`max_eta_minutes`) verified to exclude dishes where `prep_minutes <= max_eta < prep + travel`.
- [x] `user_coordinates` vs `city_centroid_fallback` ETA verified via API tests.
- [x] Direct `eta_service` coordinate validation rejects `NaN`, `+Inf`, `-Inf`, and out-of-range lat/lng.
- [x] Anonymous multi-city search verified against live DB open-restaurant count across multiple cities.
- [x] Relevance ranking verified monotonic descending with `id ASC` tie-breaker.
- [x] Budget awareness (`within_profile_budget`: `true` / `false` / `null`) verified without hard exclusion.
- [x] No dataset modifications, no DB migrations, no Stage 7+ features added.

## 7. Remaining Limitations

- `0.10 * pref_cuisine_boost` awaits `G2` (`user_preferences` CRUD).
- Anonymous multi-city `sort_by="eta"` computes ETA against each restaurant's own city centroid.
- One upstream deprecation warning remains (`starlette.testclient` httpx warning).

**Conclusion:** **All Stage 6 acceptance criteria pass.** Stopped cleanly before Stage 7 (Cart Management).
