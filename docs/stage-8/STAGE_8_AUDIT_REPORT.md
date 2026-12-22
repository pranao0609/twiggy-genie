# STAGE 8 AUDIT REPORT — Centralized AI Safety & Guardrail Engine (`M5`)

**Audit Type:** Read-only source-code audit (no application code, tests, migrations, dependencies, or datasets modified)  
**Date:** December 22, 2026  
**Latest Commit Audited:** `99a8996` (`feat: complete cart management and pricing engine`)  
**Scope:** Requirements 8.1–8.5 (Dietary, Allergen, Budget, Prompt-Injection/Data-Trust, and Authorization policies)

---

## 1. Executive Summary

Twiggy Genie already has **strong deterministic foundations** for dietary compatibility, allergen normalization, fish-name hazard blocking, Bhel Puri uncertainty flagging, JWT revocation, and cart ownership. However, safety enforcement is currently split across `app/policy/safety.py`, `app/core/allergens.py`, `app/services/catalogue_service.py`, `app/services/cart_service.py`, and `app/auth/dependencies.py`, and **three concrete gaps** remain before Stage 9 (Orders & Confirmations) and Stage 10+ (MCP/LangGraph):

1. **`cart_service.update_cart_item_quantity()` (`PATCH /api/cart/items/{dish_id}`)** does **not** re-run dietary/allergen safety checks when increasing quantity after a user changes their profile `diet` or `allergens`.
2. **No centralized `budget_policy.py`** exists to distinguish soft `profile.budget_inr` from an explicit hard `max_total_inr` limit or to centralize the `> ₹2,000` high-value approval check (`grand_total_inr > 2000`).
3. **No centralized `trust_policy.py`** exists to strip/quarantine untrusted `restaurants.description` text for future MCP/LLM consumers or test all 8 prompt-injected restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) uniformly.

**No database migration and no new dependencies are required.**

---

## 2. Existing Architecture & Policy Enforcement Flow

| Entry Point | Auth Dependency | Safety / Policy Calls | Data / Persistence |
|---|---|---|---|
| `GET /api/restaurants*` (`api/catalogue.py`) | `get_optional_auth` (`auth/dependencies.py:66`) | `evaluate_dish_safety` (`policy/safety.py:46`), `evaluate_availability`, `normalize_allergens` (`core/allergens.py:62`) | Read-only `restaurants`, `dishes`, `user_profiles`, `addresses` |
| `POST /api/cart/items` (`api/cart.py:31`) | `get_current_user` (`auth/dependencies.py:59`) | `_enforce_restaurant_orderable_and_city` (`cart_service.py:111`), `_enforce_dish_safety` (`cart_service.py:135`) | `SELECT ... FOR UPDATE` on `carts`, `cart_items`, invalidates `order_confirmations` / `high_value_approvals` |
| `PATCH /api/cart/items/{dish_id}` (`api/cart.py:42`) | `get_current_user` | `_enforce_restaurant_orderable_and_city` only (**missing `_enforce_dish_safety`**) | Same locked TX |
| `POST /api/auth/{signup,login,logout}` (`api/auth.py`) | Public / `get_current_auth` | `enforce_rate_limit` (`services/rate_limit.py`), Argon2id, `revoked_tokens` (`jti`) | `users`, `user_profiles`, `audit_logs`, `revoked_tokens` |
| `POST /api/eval/token` (`api/eval_token.py`) | Public | `enforce_rate_limit`, `enforce_eval_user_cap`, `normalize_allergens` | Fresh `users` (`is_eval_user=true`) + `user_profiles` |
| `GET/PATCH /api/profile`, `/api/addresses` (`api/profile.py`) | `get_current_user` | Ownership check + PG composite FK `(default_address_id, user_id)` + city consistency | `user_profiles`, `addresses` |

---

## 3. Detailed Audit (Requirements 8.1–8.5)

### 8.1 Dietary Policy Engine — **COMPLETE (core) / NEEDS HARDENING (re-check on cart PATCH)**
- **Inspected:** `backend/app/policy/safety.py:28–43` (`allowed_veg_types_for_diet`, `dish_matches_profile_diet`), `backend/app/core/constants.py` (`ProfileDiet` vs `DishVegType`), `backend/app/services/catalogue_service.py:203`, `backend/app/services/cart_service.py:135–169`.
- **Verified behavior:**
  - `veg` → `{VEG}`; `jain` → `{VEG}` AND `jain_friendly == True` (never inferred from dish name); `eggetarian` → `{VEG, EGG}`; `nonveg` → `{VEG, EGG, NONVEG}`.
  - Cart `POST /api/cart/items` enforces `profile.diet` strictly (no `?diet=` override).
  - REST catalogue `GET /api/restaurants` permits `?diet=...` override explicitly for human browsing only (`REST_API_CONTRACT.md` §3.1).
- **Gap:** `cart_service.update_cart_item_quantity()` (`cart_service.py:345–376`) does not re-call `_enforce_dish_safety` on quantity updates.

### 8.2 Allergen Safety Engine — **COMPLETE (core) / NEEDS HARDENING (centralized batch check + cart PATCH)**
- **Inspected:** `backend/app/core/allergens.py:18–75` (`CANONICAL_ALLERGEN_ALIASES`, `normalize_allergens`), `backend/app/policy/safety.py:12–104` (`FISH_NAME_RE`, `BHEL_PURI_RE`, `EMPTY_ALLERGEN_NOTE`, `evaluate_dish_safety`), `backend/app/services/cart_service.py:135–170`.
- **Verified behavior:**
  - Distinction cleanly represented across: (a) declared allergen tag match (`allergen_tag:<name>` → `blocked`), (b) fish-name heuristic (`fish_name_heuristic_missing_tag` → `blocked`), (c) uncertain metadata (`uncertain_gluten_street_food` for `Bhel Puri` → `uncertain`), (d) empty/missing metadata (`unknown_empty` + `EMPTY_ALLERGEN_NOTE`, never treated as allergen-free).
  - `POST /api/cart/items` allows `acknowledge_uncertain_allergen=true` only for `uncertain` dishes; declared & fish-name blocks remain hard-blocked even with `ack=true`.
- **Gaps:**
  - `PATCH /api/cart/items/{dish_id}` skips `_enforce_dish_safety` after profile allergen changes.
  - No reusable `evaluate_cart_safety()` batch helper for upcoming Stage 9 `preview_order` / `place_order`.

### 8.3 Budget Policy Engine — **PARTIALLY IMPLEMENTED / MISSING**
- **Inspected:** `backend/app/services/catalogue_service.py:306–307`, `backend/app/services/pricing_service.py:35–90`, `backend/app/db/models.py:282, 314`.
- **Verified behavior:**
  - `pricing_service.py` computes integer-INR `subtotal_inr`, `delivery_fee_inr` (`0` default), `tax_inr` (half-up rounding from `tax_rate_bps`, `0` default), `grand_total_inr`.
  - PostgreSQL CHECK constraints enforce `high_value_approvals.approved_total_inr > 2000` and `orders.grand_total_inr <= 2000 OR (high_value_approved = true AND high_value_approval_id IS NOT NULL)`.
  - `catalogue_service.py` returns soft `within_profile_budget: bool | None` using `profile.budget_inr`.
- **Gaps:**
  - **No `budget_policy.py` module** implementing deterministic `requires_high_value_approval(grand_total_inr)` (`> 2000`) or hard explicit `max_total_inr` checking against complete `grand_total_inr` (subtotal + fee + tax).
  - No centralized distinction in policy return models between soft `profile.budget_inr` warning vs hard explicit `max_total_inr` block.

### 8.4 Prompt-Injection Protection — **PARTIALLY IMPLEMENTED / NEEDS HARDENING**
- **Inspected:** `backend/app/services/catalogue_service.py:249, 314–315, 386–387`, `backend/app/services/cart_service.py`, `backend/app/schemas/catalogue.py:55–56`.
- **Verified behavior:**
  - `catalogue_service.py` never searches `restaurants.description`.
  - REST catalogue marks `description_untrusted: bool = True`.
  - `cart_service.py` never returns `restaurants.description`.
  - No backend service executes text from restaurant descriptions.
- **Gaps:**
  - **No dedicated `trust_policy.py`** providing a shared `sanitize_for_model()` / model-facing field projection (guaranteeing `description` is omitted from MCP/LLM payloads) and prompt-injection pattern detector.
  - Existing tests only verify searching `"221B Baker Street"` returns `0` matches — no dedicated regression suite verifies all 8 injected restaurant IDs (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).

### 8.5 Authorization Policy — **COMPLETE (current routes) / NEEDS HARDENING (centralized helper)**
- **Inspected:** `backend/app/auth/dependencies.py:22–82`, `backend/app/api/{profile,cart,catalogue,auth}.py`, `backend/app/services/{profile_service,cart_service}.py`.
- **Verified behavior:**
  - `authenticate_bearer_token()` enforces HS256 JWT signature, required `sub`/`exp`/`iat`/`jti`, `revoked_tokens` lookup, active user check.
  - All `/api/profile`, `/api/addresses`, `/api/cart`, `/api/auth/logout` routes enforce `get_current_user` / `get_current_auth`.
  - All `/api/restaurants*` routes enforce `get_optional_auth` (rejecting non-Bearer/malformed/expired/revoked headers with `401`).
  - Zero endpoints trust caller-supplied `user_id` (`extra="forbid"` on request schemas).
  - Composite FK `(default_address_id, user_id) → addresses(id, user_id)` protects address ownership in PostgreSQL.
- **Gaps:**
  - Order ownership enforcement does not exist yet (Stage 9).
  - No shared `authorization_policy.py` helper (`require_owner`, `require_active_user`) to standardize cross-user `403`/`404` checks across Stage 9 orders & future `/mcp`.

---

## 4. Requirement Status Summary

| Req | Area | Status |
|---|---|---|
| `8.1` | Dietary Policy Engine | **NEEDS HARDENING** (core complete; missing re-check on cart `PATCH` + clean module split) |
| `8.2` | Allergen Safety Engine | **NEEDS HARDENING** (core complete; missing re-check on cart `PATCH` + batch cart check) |
| `8.3` | Budget Policy Engine | **PARTIALLY IMPLEMENTED** (pricing & DB checks exist; policy module missing) |
| `8.4` | Prompt-Injection Protection | **NEEDS HARDENING** (search & cart clean; no shared trust sanitizer or 8-ID regression suite) |
| `8.5` | Authorization Policy | **COMPLETE** *(for existing endpoints; shared helper recommended before Stage 9 orders)* |

---

## 5. Prioritized Security & Safety Gaps

1. **HIGH — `PATCH /api/cart/items/{dish_id}` skips `_enforce_dish_safety`:** A user who adds a dish, then updates their profile `diet` or `allergens`, can increase quantity of the now-unsafe dish.
2. **MEDIUM — Missing `budget_policy.py`:** `grand_total_inr > 2000` threshold and explicit `max_total_inr` vs soft `profile.budget_inr` rules are not yet encapsulated for Stage 9 `preview_order` / `place_order`.
3. **MEDIUM — Missing `trust_policy.py` & 8-ID injection regression tests:** No centralized helper strips `description` from model-facing projections or tests all 8 injected IDs (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
4. **LOW — Missing shared `authorization_policy.py`:** Minor duplication of ownership checks (`addr.user_id != user.id`) across services.

---

## 6. Recommended Centralized Policy Architecture (`backend/app/policy/`)

Smallest safe refactoring preserving all existing public imports (`safety.py` kept as thin facade/re-export so zero existing callers break):

```text
backend/app/policy/
├── __init__.py
├── types.py                  # PolicyDecision, PolicyViolation, PolicyReason enums/dataclasses
├── dietary_policy.py         # allowed_veg_types_for_diet, evaluate_dietary_compatibility
├── allergen_policy.py        # declared overlap, fish-name heuristic, Bhel Puri uncertainty, empty metadata
├── budget_policy.py          # HIGH_VALUE_THRESHOLD_INR=2000, soft profile budget vs hard max_total_inr
├── trust_policy.py           # strip_untrusted_restaurant_fields, detect_injection_patterns (defense-in-depth)
├── authorization_policy.py   # require_resource_owner, assert_authenticated_user
├── engine.py                 # Centralized PolicyEngine composing all 5 policies + batch cart evaluation
└── safety.py                 # Backward-compatible facade delegating to dietary_policy + allergen_policy
```

- Pure, synchronous, deterministic, **zero LLM calls**, reusable by REST, Cart, Order Preview/Placement (Stage 9), and MCP (Stage 10).
- Consistent `AppError` codes (`DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `UNCERTAIN_ALLERGEN_ACK_REQUIRED`, `BUDGET_EXCEEDED`, `HIGH_VALUE_APPROVAL_REQUIRED`, `FORBIDDEN`).

---

## 7. Proposed Test Plan (`backend/tests/test_stage8_policy.py`)

1. Dietary policy unit + cart `PATCH` re-check (add `D0001` as `veg`, switch profile to `jain`, `PATCH` qty → blocked `422 DIET_VIOLATION`).
2. Allergen policy unit + cart `PATCH` re-check (add `D0003` with no allergies, add `tree_nut` to profile, `PATCH` qty → blocked `422 ALLERGEN_VIOLATION`); verify fish-name & Bhel Puri & empty-metadata distinctions.
3. Budget policy: soft `profile.budget_inr` warning (does not block), hard explicit `max_total_inr` enforcement using complete `grand_total_inr` (incl. fee + tax), `grand_total_inr == 2000` (no HV approval) vs `grand_total_inr == 2001` (requires HV approval), `C-HV-01` (`₹3,430`).
4. Prompt-injection policy: verify all **8** injected restaurant IDs (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are flagged by `detect_injection_patterns()` and stripped cleanly by `strip_untrusted_restaurant_fields()` (model-facing payload contains zero `description`).
5. Authorization policy: `require_resource_owner` allows owner and rejects cross-user access; revoked token rejected.
6. Batch cart evaluation (`evaluate_cart_safety`) returning combined blockers, warnings, and budget/HV flags for Stage 9 readiness.

---

## 8. Migrations & Dependencies

- **Database migrations:** None required.
- **New dependencies:** None required (Python stdlib + existing Pydantic/SQLAlchemy).

---

## 9. Implementation Sequence & Exit Criteria

1. Add `policy/types.py`, `dietary_policy.py`, `allergen_policy.py`, `budget_policy.py`, `trust_policy.py`, `authorization_policy.py`, `engine.py`.
2. Turn `policy/safety.py` into a backward-compatible facade.
3. Wire `cart_service.update_cart_item_quantity()` to re-enforce dietary & allergen checks on quantity increases.
4. Add `backend/tests/test_stage8_policy.py`.
5. Run `git diff --check`, `compileall`, `ruff check`, `audit_dataset.py`, and full `pytest -q`.
6. Exit criteria: all 5 independent policy modules callable without an LLM, `PATCH /api/cart/items/{dish_id}` re-enforces safety, all 8 injected IDs tested, full regression suite green.

---

**Audit confirmation:** No application code, tests, migrations, datasets, or dependencies were modified. Only `docs/stage-8/STAGE_8_AUDIT_REPORT.md` was created. Waiting for review before Stage 8 implementation.
