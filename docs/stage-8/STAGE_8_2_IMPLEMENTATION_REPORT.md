# Stage 8.2 Implementation Report — Centralized Allergen Safety Engine (M5)

**Date:** 2026-12-22
**Branch:** `main` (base commit `7dc8bb1 feat: implement stage 8.1 dietary policy engine`)
**Scope:** Stage 8.2 ONLY (Allergen Safety Engine + Cart `PATCH` allergen revalidation fix)

---

## 1. Summary

Implemented an independent, pure, synchronous, LLM-free allergen safety policy module in [allergen_policy.py](file:///d:/twiggy-genie/backend/app/policy/allergen_policy.py), refactored [safety.py](file:///d:/twiggy-genie/backend/app/policy/safety.py) into a backward-compatible facade delegating to both `dietary_policy.py` and `allergen_policy.py`, and fixed the cart `PATCH` vulnerability in [cart_service.py](file:///d:/twiggy-genie/backend/app/services/cart_service.py) so quantity updates revalidate the dish against the user's current allergen profile.

Zero database migrations, zero new dependencies, zero dataset modifications, and zero Stage 8.3–8.6 or Stage 9 changes were made.

---

## 2. Files Created and Modified

| Status | File | Description |
| :--- | :--- | :--- |
| Created | `backend/app/policy/allergen_policy.py` | Pure, deterministic allergen policy module reusing `app.core.allergens.normalize_allergens` (no duplicate alias tables). |
| Modified | `backend/app/policy/safety.py` | Backward-compatible facade re-exporting constants/types and delegating `evaluate_dish_safety()` to `dietary_policy.py` and `allergen_policy.py`. |
| Modified | `backend/app/services/cart_service.py` | Simplified `_enforce_dish_safety()` to delegate to `assert_allergen_compatibility()` and `assert_dietary_compatibility()`, and added `assert_allergen_compatibility(..., acknowledge_uncertain_allergen=False)` to `update_cart_item_quantity()`. |
| Created | `backend/tests/test_stage8_2_allergen_policy.py` | 9 focused unit and API integration tests covering normalization, `unknown_empty` (no restrictions vs fail-closed with one or more restrictions + REST ack), `D0352` fish heuristic, `D0003` declared conflict, `D0106` Bhel Puri uncertainty, cart `PATCH` rollback (both declared conflict and `unknown_empty`), and cross-user isolation. |
| Created | `docs/stage-8/STAGE_8_2_IMPLEMENTATION_REPORT.md` | This report. |

---

## 3. Policy Decision Rules

`evaluate_allergen_compatibility()` and `assert_allergen_compatibility()` in `backend/app/policy/allergen_policy.py` enforce:

1. **Canonical normalization (reused, not duplicated):**
   - Both `dish_allergens` and `excluded_allergens` are normalized via `app.core.allergens.normalize_allergens`.
   - Plural/alias forms (e.g., `PEANUTS` / `groundnut` → `peanut`, `Tree Nuts` / `treenut` → `tree_nut`) normalize deterministically.
   - Unknown allergen strings are preserved (lowercased/trimmed) and never silently discarded as safe.
2. **Declared allergen conflicts (`status = "blocked"`):**
   - Any overlap between normalized excluded allergens and normalized dish allergens produces `allergen_tag:<allergen>` in `blocked_reasons`.
   - Raises `422 ALLERGEN_VIOLATION`.
   - **Cannot** be bypassed by `acknowledge_uncertain_allergen=True`.
3. **Fish-name heuristic (`status = "blocked"`):**
   - Matches `FISH_NAME_RE = r"\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b"` (case-insensitive) when `fish` is excluded.
   - Produces `fish_name_heuristic_missing_tag` in `blocked_reasons` (protects against the 93 fish-named dishes missing the `fish` tag in the v1 dataset, including `D0352`).
   - Raises `422 ALLERGEN_VIOLATION`.
   - **Cannot** be bypassed by `acknowledge_uncertain_allergen=True`.
4. **Bhel Puri / gluten uncertainty (`status = "uncertain"`):**
   - Matches `BHEL_PURI_RE = r"\bbhel puri\b"` (case-insensitive) when `gluten` is excluded (protects against the 64 `Bhel Puri` dishes lacking the `gluten` tag, including `D0106`).
   - Produces `uncertain_gluten_street_food` in `uncertain_reasons` and sets `requires_acknowledgement = True`.
   - Raises `422 UNCERTAIN_ALLERGEN_ACK_REQUIRED` unless `acknowledge_uncertain_allergen=True` (REST human `POST /api/cart/items` only; never exposed on MCP).
5. **Empty allergen metadata (`metadata_status = "unknown_empty"` — FAIL CLOSED):**
   - An empty `dish_allergens` list is **never** treated as verified allergen-free.
   - Always sets `metadata_status = "unknown_empty"` and `metadata_note = "No allergens listed in source dataset; not verified allergen-free."`.
   - **When the user has no allergen restrictions (`excluded_allergens` is empty):** remains permissible (`status = "safe"`, `requires_acknowledgement = False`) while preserving `metadata_status = "unknown_empty"`.
   - **When the user has one or more allergen restrictions (`excluded_allergens` is non-empty):** fails closed by default — appends `unknown_empty_allergen_metadata` to `uncertain_reasons`, sets `status = "uncertain"` (or keeps `"blocked"` if a hard block like `fish_name_heuristic_missing_tag` also applies), sets `requires_acknowledgement = True`, and raises `422 UNCERTAIN_ALLERGEN_ACK_REQUIRED` unless `acknowledge_uncertain_allergen=True` on human REST `POST /api/cart/items`.
   - Acknowledgement **cannot** override declared allergen conflicts or fish-name hard blocks, and is **not** available on `PATCH` or future MCP/agent tools.

---

## 4. Cart `PATCH` Vulnerability Fix

- **Before:** `cart_service.update_cart_item_quantity()` revalidated dietary compatibility (added in Stage 8.1) but did **not** revalidate allergen compatibility against the user's current profile. A user could add a dish before updating their profile allergens, then increase its quantity via `PATCH /api/cart/items/{dish_id}`.
- **After:** `update_cart_item_quantity()` calls `assert_allergen_compatibility(..., acknowledge_uncertain_allergen=False)` right before `assert_dietary_compatibility(...)`, prior to mutating `item.quantity`, `unit_price_snapshot_inr`, or `cart.version`.
  - Declared allergen matches and fish-name heuristic matches fail with `422 ALLERGEN_VIOLATION`.
  - Uncertain allergen matches (`Bhel Puri` with `gluten` excluded, or `unknown_empty` dishes when the user has any allergen restriction) fail closed with `422 UNCERTAIN_ALLERGEN_ACK_REQUIRED`.
  - Failed `PATCH` leaves `quantity`, `unit_price_snapshot_inr`, and `cart.version` unchanged.
  - Compatible dishes continue to update normally.
  - Cross-user cart isolation remains intact.

---

## 5. Verification Results

All checks ran from `backend/` using `backend\.venv\Scripts\python.exe` against the **isolated PostgreSQL 17.7 test database (`twiggy_genie_test`, port `5433`)**. The scratch cluster was stopped cleanly after the test run.

| Check | Command | Result |
| :--- | :--- | :--- |
| Bytecode compile | `python -m compileall -q app alembic scripts tests` | Exit 0 (passed) |
| Lint | `python -m ruff check app scripts tests` | `All checks passed!` |
| Dataset audit | `python scripts/audit_dataset.py` | Exit 0 — 120 restaurants, 3,000 dishes, 40 intents, 9 closed, 430 `spice_level=0`, 875 empty `allergens`, 93 fish-named missing `fish` tag, 64 `Bhel Puri` missing `gluten` tag, 2 duplicate pairs (`D0763`/`D0774`, `D2284`/`D2286`), 8 injected restaurant IDs, `raw_archive_exists: true` |
| Full test suite | `python -m pytest -q` | **`128 passed, 1 warning in 21.67s`** (9 Stage 8.2 tests + 119 prior tests) |
| Whitespace check | `git diff --check` | Exit 0 (clean) |

**Warning note:** The single warning is the pre-existing `StarletteDeprecationWarning` about `httpx` in `fastapi/testclient.py`.

---

## 6. Stage Boundary & Remaining Limitations

- **Confirmed NOT started:** Stage 8.3 (budget policy), Stage 8.4 (prompt-injection trust policy), Stage 8.5 (authorization-policy refactor), Stage 8.6 (central policy engine), Stage 9 (order confirmation/lifecycle), MCP tools, Genie agent, frontend changes.
- **No migrations / no new deps / no dataset changes / no auto-commit or push.**
- **Remaining limitations:**
  - The dataset has no ingredient lists or dish descriptions; dishes with `allergens: []` remain classified as `unknown_empty` and cannot be verified allergen-free programmatically.
  - Fish-name and Bhel Puri checks rely on conservative regex heuristics over dish names for known v1 dataset gaps.
  - Order preview/placement (Stage 9) will need to invoke `assert_allergen_compatibility(..., acknowledge_uncertain_allergen=False)` again at transaction time.
