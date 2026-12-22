# Stage 8.6 Implementation Report — Centralized Policy Engine (M5)

**Date:** 2026-12-22
**Branch:** `main` (base commit `5f0e26b feat: implement stages 8.3-8.5 budget, trust, and auth policies`)
**Scope:** Stage 8.6 ONLY (Centralized Policy Engine + Cart Service Integration)

---

## 1. Summary

Created [engine.py](file:///d:/twiggy-genie/backend/app/policy/engine.py) as the single, deterministic, synchronous, LLM-free orchestrator across all five Stage 8 policy modules, and integrated it directly into [cart_service.py](file:///d:/twiggy-genie/backend/app/services/cart_service.py) for `add_cart_item`, `update_cart_item_quantity`, and read-only `evaluate_cart_for_preview`.

Zero duplicated business rules, zero circular imports, zero new dependencies, zero database migrations, zero dataset modifications, and zero Stage 9 / MCP / agent / frontend changes.

---

## 2. Files Created and Modified

| Status | File | Description |
| :--- | :--- | :--- |
| Created | `backend/app/policy/engine.py` | Orchestrates dietary, allergen, budget, trust, and authorization policies into `PolicyItemDecision` and `PolicyEvaluationResult`. |
| Modified | `backend/app/services/cart_service.py` | `_enforce_dish_safety()` delegates to `assert_dish_policy()`; added `_assert_resulting_cart_valid()` to validate the **complete resulting cart** via `assert_cart_policies()` (with `db.rollback()` on failure) before committing `add_item_to_cart()` and non-removal `update_cart_item_quantity()`; removal (`quantity=0` / `DELETE`) and `clear_cart()` remain unblocked; added read-only `evaluate_cart_for_preview()`. |
| Created | `backend/tests/test_stage8_6_policy_engine.py` | 7 focused integration tests including the full-cart mutation invariant regression test (veg → jain profile change blocks add & PATCH of compatible dishes while `D0001` remains, preserves version/qty/price snapshot, allows removal of `D0001`, then permits PATCH of `D0005`). |
| Modified | `backend/tests/test_stage8_1_dietary_policy.py` | Strengthened PATCH regression test to assert `D0005` PATCH is blocked while incompatible `D0001` remains, then succeeds after removing `D0001`. |
| Modified | `backend/tests/test_stage8_2_allergen_policy.py` | Strengthened PATCH regression test to assert `D0010` PATCH is blocked while incompatible `D0003` remains, then succeeds after removing `D0003`. |
| Created | `docs/stage-8/STAGE_8_6_IMPLEMENTATION_REPORT.md` | This report. |
| Created | `docs/stage-8/STAGE_8_COMPLETION_REPORT.md` | Stage 8 (M5) exit summary covering Stages 8.1–8.6. |

---

## 3. Central Policy Engine Interfaces

- `PolicyViolation`, `PolicyItemDecision`, `PolicyEvaluationResult` (frozen dataclasses).
- `evaluate_dish_policy(*, dish, restaurant, profile, current_user=None, acknowledge_uncertain_allergen=False) -> PolicyItemDecision`
  - Uses `project_restaurant_for_mcp(restaurant)` so `restaurant.description` is never consumed or trusted.
  - Enforces `assert_profile_owner(profile, current_user)` when `current_user` is provided.
  - Delegates to `evaluate_allergen_compatibility()` and `evaluate_dietary_compatibility()`.
  - `acknowledge_uncertain_allergen=True` only suppresses `allergen_uncertain`; never bypasses `allergen` or `diet` violations.
- `assert_dish_policy(...) -> PolicyItemDecision`
  - Raises canonical `422 AppError` with precedence: `ALLERGEN_VIOLATION` → `DIET_VIOLATION` → `UNCERTAIN_ALLERGEN_ACK_REQUIRED` → `BUDGET_EXCEEDED`.
- `evaluate_cart_policies(*, cart, items_with_dishes, profile, current_user, pricing, explicit_max_budget_inr=None, acknowledge_uncertain_allergen=False) -> PolicyEvaluationResult`
  - Enforces `assert_cart_owner()` and `assert_profile_owner()`.
  - Evaluates **every** item in deterministic `(dish.id, restaurant.id)` order without short-circuiting.
  - Evaluates full server-calculated `pricing.grand_total_inr` via `evaluate_cart_budget()`.
- `assert_cart_policies(...) -> PolicyEvaluationResult`

---

## 4. Verification Results

All checks ran from `backend/` using `backend\.venv\Scripts\python.exe` against isolated `twiggy_genie_test` (PostgreSQL 17.7, port `5433`).

- `python -m compileall -q app alembic scripts tests` — passed (exit 0)
- `python -m ruff check app scripts tests` — `All checks passed!`
- `python scripts/audit_dataset.py` — passed (120 restaurants, 3,000 dishes, 40 intents, 9 closed, 430 `spice_level=0`, 875 empty `allergens`, 93 fish-named missing `fish` tag, 64 `Bhel Puri` missing `gluten` tag, 2 duplicate pairs, 8 injected restaurant IDs)
- `python -m pytest -q` — **`164 passed, 1 warning in 32.42s`** (7 Stage 8.6 tests + 157 prior tests; only pre-existing `StarletteDeprecationWarning` for `httpx`)
- `git diff --check` — passed (exit 0)

---

## 5. Boundary & Known Limitations

- **Stage 9 was NOT started:** no order confirmation token issuance, high-value approval token issuance/consumption, order placement, or order lifecycle simulator was implemented.
- **No migrations, no new dependencies, no dataset edits, no auto-commit or push.**
- Empty allergen metadata remains `unknown_empty` due to the absence of ingredient lists in the v1 dataset; regex heuristics cover known `fish` and `Bhel Puri` dataset hazards.
