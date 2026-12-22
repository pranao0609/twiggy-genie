# STAGE 8.1 IMPLEMENTATION REPORT — Dietary Policy Engine (`M5`)

**Date:** December 22, 2026  
**Scope:** Stage 8.1 ONLY (Dietary Policy Engine + cart `PATCH` dietary vulnerability fix).  
**Test Database:** Isolated PostgreSQL 17.7 (`twiggy_genie_test`, port `5433`)

---

## 1. Files Created & Modified

- **Created:**
  - `backend/app/policy/dietary_policy.py` — independent, pure, LLM-free dietary policy module (`DietaryEvaluation`, `allowed_veg_types_for_diet`, `dish_matches_profile_diet`, `evaluate_dietary_compatibility`, `assert_dietary_compatibility`).
  - `backend/tests/test_stage8_1_dietary_policy.py` — 9 focused test cases covering all 4 mappings, Jain vs veg, egg/nonveg, invalid diet values, `assert_dietary_compatibility` `422`, cart `PATCH` rollback after profile change, client diet override rejection, compatible dish `PATCH`, and cross-user isolation.
  - `docs/stage-8/STAGE_8_1_IMPLEMENTATION_REPORT.md` (this report).
- **Modified:**
  - `backend/app/policy/safety.py` — delegates `allowed_veg_types_for_diet`, `dish_matches_profile_diet`, and `evaluate_dietary_compatibility` directly to `dietary_policy.py` with zero duplicated mapping logic and preserved public imports/signatures.
  - `backend/app/services/cart_service.py` — `update_cart_item_quantity()` now calls `assert_dietary_compatibility(...)` before mutating `item.quantity` or bumping `cart.version`.

*(No database migrations, no new dependencies, no dataset changes.)*

---

## 2. Dietary Mappings Implemented

- `veg` → `{DishVegType.VEG}`
- `jain` → `{DishVegType.VEG}` AND `jain_friendly == True` (never inferred from dish name or vegetarian classification)
- `eggetarian` → `{DishVegType.VEG, DishVegType.EGG}`
- `nonveg` → `{DishVegType.VEG, DishVegType.EGG, DishVegType.NONVEG}`
- Invalid/unknown `profile_diet` or `veg_type` values raise `ValueError` and never silently widen permissions.

---

## 3. Cart `PATCH` Vulnerability Fix

- Previously, `update_cart_item_quantity()` skipped dietary validation when updating an existing item's quantity.
- Now, when `quantity > 0`, it calls `assert_dietary_compatibility()` against the user's **current** `profile.diet` before changing `item.quantity`, `unit_price_snapshot_inr`, or `cart.version`.
- Verified scenario: add veg non-Jain `D0001` → update profile to `jain` → `PATCH /api/cart/items/D0001` returns `422 DIET_VIOLATION` with both quantity (`1`) and cart version unchanged; client-supplied `diet` override on `PATCH` is rejected (`422` via `extra="forbid"`); Jain-friendly `D0005` remains editable.

---

## 4. Verification Results

- **`git diff --check`:** exit `0`
- **`python -m compileall -q app alembic scripts tests`:** exit `0`
- **`python -m ruff check app scripts tests`:** `All checks passed!`
- **`python scripts/audit_dataset.py`:** `restaurants: 120`, `dishes: 3000`, `closed_restaurant_count: 9`, `spice_level_zero_count: 430`, `empty_allergens_count: 875`, `fish_named_missing_fish_tag_count: 93`
- **`python -m pytest -q`:** **`119 passed, 1 warning in 26.12s`** (110 regression tests + 9 new Stage 8.1 tests)

---

## 5. Remaining Limitations & Boundary Confirmation

- **Confirmed NOT started:** Stage 8.2 (allergen policy module & cart `PATCH` allergen re-check), budget policy, prompt-injection trust policy, authorization-policy refactor, and Stage 9 (orders/confirmations).
- One upstream deprecation warning remains (`starlette.testclient` httpx warning).

Stopped cleanly after Stage 8.1 verification. Nothing committed or pushed. Waiting for review before continuing.
