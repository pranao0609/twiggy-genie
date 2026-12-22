# STAGE 6 AUDIT REPORT — Restaurant Discovery & ETA Engine (`M2`)

**Audit Type:** Read-only requirements-to-implementation audit  
**Date:** December 22, 2026  
**Overall Verdict:** **PARTIALLY SATISFIED** (10 of 12 core capabilities are already implemented in Stage 5/5.1; **budget-aware discovery/ranking** and **direct ETA coordinate validation + missing tests** are the only genuine gaps).

---

## 1. Requirement Traceability Matrix (All 12 Stage 6 Tasks)

| # | Stage 6 Requirement | Status | Source File / Function / Line | Evidence & Gaps |
|---|---|---|---|---|
| 1 | Multi-filter restaurant search | **Fully implemented and tested** | `backend/app/api/catalogue.py:50–96`, `backend/app/services/catalogue_service.py:190–350` | Supports `city`, `cuisine`, `query`, `diet`, `veg_type`, `jain_friendly`, `min_price_inr`, `max_price_inr`, `max_eta_minutes`, `min_rating`, `spice_min`, `spice_max`, `exclude_allergens`, `only_open`. Tested in `test_stage5_catalogue.py`. |
| 2 | Cuisine matching | **Fully implemented and tested** | `backend/app/services/catalogue_service.py:210–211` | Case-insensitive `func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower()`. Tested including empty result (`Hyderabad` + `Chinese`). |
| 3 | Diet matching | **Fully implemented and tested** | `backend/app/policy/safety.py:28–43`, `backend/app/services/catalogue_service.py:203` | Exact `ProfileDiet` ↔ `DishVegType` mapping (`veg`, `jain`, `eggetarian`, `nonveg`). Never infers Jain from dish name. Explicit `?diet=` override documented as REST browsing-only. |
| 4 | Budget-aware restaurant discovery | **Partially implemented** | `backend/app/services/catalogue_service.py:150–153` | Explicit `?min_price_inr` / `?max_price_inr` filtering works. **Gap:** `profile.budget_inr` is **never read** by `list_restaurants()` — neither for budget-aware ranking nor for `within_budget` signaling. |
| 5 | Rating-based sorting | **Fully implemented and tested** | `backend/app/services/catalogue_service.py:317–318` | `(-item.rating, eta_minutes, item.id)`. Monotonic ordering + `id ASC` tie-breaker verified in `test_monotonic_sorting_with_id_tie_breaker`. |
| 6 | Availability filtering | **Fully implemented and tested** | `backend/app/services/availability_service.py:51–135`, `backend/app/services/catalogue_service.py:240–242` | `only_open=true` filters by `is_orderable` (ADR-004). `closed_explicit` always non-orderable; overnight `18:00-02:00`, `outside_hours`, `unknown_hours`, and naive `at_time` rejection all tested. |
| 7 | Distance calculation | **Implemented but insufficiently tested** | `backend/app/services/eta_service.py:13–22` (`haversine_distance_km`) | Exact Haversine (`R=6371.0 km`) multiplied by `ROAD_DETOUR_FACTOR = 1.30`. **Gap:** No direct range/`NaN`/`Inf` validation inside `eta_service.py` (relies on Pydantic/PG constraints). |
| 8 | Preparation-time retrieval | **Fully implemented and tested** | `backend/app/services/catalogue_service.py:257`, `288–292`, `362` | Uses dish `prep_minutes` (search uses `min` of matching dishes; detail uses median). Never invents missing prep times when dishes exist (`15` min fallback only if dishless). |
| 9 | Travel-time calculation | **Fully implemented and tested** | `backend/app/services/eta_service.py:34` | `math.ceil(max(5.0, (road_km / 22.0) * 60.0))`. Numerically tested in `test_calculate_eta_formula_and_five_minute_floor`. |
| 10 | ETA calculation | **Fully implemented and tested** | `backend/app/services/eta_service.py:25–36` (`calculate_eta`) | `eta_minutes = prep_minutes + travel_minutes`. Verified numerically for both same-point (`5 min` floor) and Bengaluru coordinates. |
| 11 | Delivery-time filtering (`max_eta_minutes`) | **Implemented but insufficiently tested** | `backend/app/services/catalogue_service.py:159–161`, `257–258` | Correctly compares against **complete ETA** (`prep_minutes + travel_minutes`), not just `prep_minutes`. **Gap:** No API test in `test_stage5_catalogue.py` asserts `max_eta_minutes` filtering. |
| 12 | Restaurant ranking | **Partially implemented** | `backend/app/services/catalogue_service.py:313–327` | Deterministic composite score (`0.45 * text_score + 0.25 * (rating / 5.0) + 0.20 * eta_component`) with `id ASC` tie-breaker. **Gaps:** (a) score is **not exposed** (not explainable in response), (b) no budget component, (c) `0.10 * pref_cuisine_boost` from Stage 1 `ETA_AND_SEARCH_DESIGN.md` is omitted (`user_preferences` CRUD not built yet). |

---

## 2. Specific Verification Checks

| Check | Result | Evidence |
|---|---|---|
| Budget-aware ranking vs simple price filtering | **Gap** | Only explicit dish-level `min_price_inr` / `max_price_inr` filter exists; `profile.budget_inr` is unused in `catalogue_service.py`. |
| Deterministic & explainable ranking | **Deterministic / Not yet explainable** | Sorting always ends with `item.id` tie-break (`catalogue_service.py:315–327`), but `RestaurantListItem` returns no `relevance_score` or `ranking_reasons`. |
| `max_eta_minutes` uses complete ETA | **PASS** | `eta_min` returned by `calculate_eta(...)` (`prep + travel`) is stored on `dish_resp.eta_minutes` (`catalogue_service.py:257`) and compared at line `160`. |
| Coordinate validation & missing-coord fallback | **Partial** | `AddressCreateRequest` and PG `CHECK`s validate coordinates; `resolve_user_location()` (`profile_service.py:23–51`) falls back to `CITY_CENTROIDS`. Direct calls to `eta_service.calculate_eta()` do not guard `NaN`/`Inf`/out-of-range lat/lng. |
| City-centroid fallback used consistently | **PASS** | `CITY_CENTROIDS` (`constants.py`) used for eval-token users and anonymous city queries (`catalogue_service.py:67–72`). Note: anonymous multi-city search computes intra-city centroid ETA per restaurant. |
| Invalid coordinates rejected or safely handled | **Partial** | Rejected at REST address signup/create (`422`) and DB `CHECK`; not validated inside `eta_service.py` directly. |
| Sorting ties deterministic | **PASS** | Every sort branch (`eta`, `rating`, `price`, `relevance`) ends with `item.id` (`ASC`). |
| Authenticated profile constraints preserved | **PASS (allergens) / Documented browsing override (`diet`)** | `_merge_allergens` unions profile + query allergens. Explicit `?diet=` override documented as REST browsing-only (`REST_API_CONTRACT.md` §3.1). |
| Availability & explicit closed-state respected | **PASS** | `closed_explicit` (`is_open: false`) always yields `is_orderable: false` and is excluded when `only_open=true`. |

---

## 3. Test Coverage Gaps

1. **No API test for `max_eta_minutes` filtering** verifying complete ETA (`prep_minutes + travel_minutes`) excludes dishes whose `prep_minutes <= max_eta_minutes` but `prep_minutes + travel_minutes > max_eta_minutes`.
2. **No test for `user_coordinates` vs `city_centroid_fallback` ETA** on `GET /api/restaurants` (only eval-token fallback is currently tested).
3. **No test for `profile.budget_inr` awareness** (once implemented).
4. **No direct test for invalid/`NaN`/`Inf` coordinates in `calculate_eta()` / `haversine_distance_km()`**.
5. **No anonymous multi-city search test** verifying `city=None` returns restaurants from multiple cities (`total == 111`).
6. **No `relevance` ranking ordering test** asserting higher-scoring items precede lower-scoring items and tie-break by `id ASC`.

---

## 4. Minimum Recommended Tasks to Satisfy Stage 6 Exit Criteria (Priority Order)

1. **P1 — Wire `profile.budget_inr` into discovery (read-only metadata + optional soft signal):**
   - Return `within_profile_budget: bool | None` (comparing restaurant's min matching dish price against `profile.budget_inr`) without hard-blocking explicit user queries or high-value intent tests like `C-HV-01`.
2. **P1 — Validate coordinates inside `eta_service.py`:**
   - Guard `math.isfinite()` and `-90 <= lat <= 90`, `-180 <= lng <= 180` inside `haversine_distance_km()` / `calculate_eta()`, raising `ValueError`.
3. **P2 — Add minimal explainability field (`relevance_score` optional or ranking metadata) on `RestaurantListItem`** *(only if judges/UI need transparent scoring; keep MCP schemas strict and unchanged)*.
4. **P2 — Add the 6 missing tests above** in `backend/tests/test_stage5_catalogue.py` or `backend/tests/test_stage6_discovery.py`.
5. **Defer `0.10 * pref_cuisine_boost`** until `G2` (`user_preferences` CRUD) is implemented.

---

## 5. Exact Stage 6 Acceptance Criteria

- [x] Multi-filter search (`city`, `cuisine`, `query`, `diet`, `veg_type`, `jain_friendly`, price, spice `0..5`, rating, allergens, `only_open`, `max_eta_minutes`) works deterministically.
- [x] Haversine distance (`1.30` road factor, `22 km/h`, `5 min` floor) + `prep_minutes` = `eta_minutes`.
- [x] City-centroid fallback used transparently when user has no delivery address (`location_source: "city_centroid_fallback"`).
- [x] Deterministic sorting (`eta`, `rating`, `price`, `relevance`) with `id ASC` tie-breaker.
- [x] Explicit closed restaurants (`is_open: false`) never treated as orderable.
- [ ] `max_eta_minutes` API test proves complete ETA (not just `prep_minutes`) is enforced.
- [ ] `user_coordinates` vs `city_centroid_fallback` API ETA test passes.
- [ ] Direct `eta_service` coordinate validation rejects out-of-range / `NaN` / `Inf` values.
- [ ] `profile.budget_inr` budget-awareness behavior implemented & tested (or explicitly scoped out as explicit `max_price_inr` only).
- [ ] Anonymous multi-city search test (`total == 111`, multiple cities) passes.

**Final Audit Conclusion:** Stage 6 is **PARTIALLY SATISFIED** — Stage 5/5.1 already delivered ~85% of the required engine cleanly; only minimal hardening and targeted tests are needed before Stage 7 (Cart Management).
