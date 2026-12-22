# Stage 9.0 — Order Lifecycle Implementation Audit (READ-ONLY)

**Date:** 2026-12-22
**Branch:** `main`
**Base Commit:** `6d58209 feat: complete stage 8 centralized safety guardrails`
**Mode:** Strictly READ-ONLY (zero application code, test, migration, dependency, config, or dataset changes).

---

## 1. Executive Summary

The **database schema, pricing math, safety policy engine, and cart-side invalidation hooks** required for Stage 9 are already built and verified (`164 passed` at commit `6d58209`). Every Stage 9 PostgreSQL table (`order_confirmations`, `high_value_approvals`, `orders`, `order_items`, `order_status_events`) is already present in `0001_initial_schema.py` and mapped in `backend/app/db/models.py` with strong cryptographic-hash, uniqueness, check, and partial-index constraints.

However, **no Stage 9 runtime code exists yet**: there is no `app/schemas/order.py`, no `app/services/order_service.py`, no `app/services/simulator_service.py`, and no `app/api/orders.py` router registered in `app/main.py`.

**Readiness Verdict:** **READY FOR STAGE 9 IMPLEMENTATION** without any required database migration (one optional minor check-constraint enhancement is noted in Section 9).

---

## 2. Existing Implementation Inventory

| Layer | Existing Asset | Status for Stage 9 |
| :--- | :--- | :--- |
| **DB Models** (`backend/app/db/models.py`) | `OrderConfirmation`, `HighValueApproval`, `Order`, `OrderItem`, `OrderStatusEvent`, `AuditLog` | Fully defined & migrated in `0001_initial_schema.py` (+ constraint-name cleanup in `0002_fix_check_constraint_names.py`). |
| **Enums** (`backend/app/core/constants.py`) | `OrderStatus` (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, `CANCELLED`), `ConfirmationStatus` (`PENDING`, `CONSUMED`, `INVALIDATED`, `EXPIRED`) | Ready. |
| **Pricing** (`backend/app/services/pricing_service.py`) | `compute_cart_pricing()`, `calculate_tax_inr()`, `CartPricingResult`, `PriceDeltaResponse` | Ready (integer INR, half-up basis-point tax, live-price drift detection). |
| **Policy Engine** (`backend/app/policy/`) | `engine.py` (`evaluate_cart_policies`, `assert_cart_policies`), `budget_policy.py` (`requires_high_value_approval`, `validate_high_value_approval_binding`), `dietary_policy.py`, `allergen_policy.py`, `trust_policy.py`, `authorization_policy.py` (`assert_resource_owner`, `assert_cart_owner`) | Ready. Full-cart invariant already enforced on cart `POST`/`PATCH`. |
| **Cart Service** (`backend/app/services/cart_service.py`) | `_invalidate_pending_confirmations()` (marks `PENDING` confirmations & linked `high_value_approvals` as `INVALIDATED`), `evaluate_cart_for_preview()` | Ready. |
| **Availability & ETA** (`backend/app/services/`) | `availability_service.py` (`evaluate_availability`), `eta_service.py` (`calculate_eta`), `profile_service.py` (`resolve_user_location`) | Ready. |
| **Config** (`backend/app/core/config.py`) | `delivery_fee_inr`, `tax_rate_bps`, `enforce_open_hours_clock` | Missing configurable confirmation TTL and simulator tick/stage durations. |
| **Order Schemas / Services / API / Simulator** | `app/schemas/order.py`, `app/services/order_service.py`, `app/services/simulator_service.py`, `app/api/orders.py` | **MISSING** (not yet implemented; not mounted in `app/main.py`). |

---

## 3. Requirement-by-Requirement Gap Analysis

| # | Requirement | Status | Existing Code / Model | Missing / Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Generate order preview | **PARTIALLY IMPLEMENTED** | `cart_service.evaluate_cart_for_preview()`, `pricing_service.compute_cart_pricing()` | Implement `POST /api/orders/preview` + `order_service.preview_order()` persisting `order_confirmations` (and syncing snapshots/version on price drift). |
| 2 | Calculate final bill | **IMPLEMENTED** | `pricing_service.compute_cart_pricing()` | Reuse directly inside preview and placement transactions. |
| 3 | Generate cryptographically secure confirmation ID | **MISSING** | DB column `OrderConfirmation.token_hash` (`CHAR(64)`, unique) | Generate with `secrets.token_urlsafe(32)`, store only `hashlib.sha256(token.encode()).hexdigest()`. |
| 4 | Bind confirmation to authenticated user | **PARTIALLY IMPLEMENTED** | `OrderConfirmation.user_id` FK | Enforce `confirmation.user_id == current_user.id` via `assert_resource_owner()` / `404` or `409 CONFIRMATION_INVALID`. |
| 5 | Bind confirmation to cart version | **PARTIALLY IMPLEMENTED** | `OrderConfirmation.cart_version`, `idx_confirmations_cart_version`, `_invalidate_pending_confirmations()` | Lock cart `FOR UPDATE` and assert `cart.version == confirmation.cart_version` at placement. |
| 6 | Confirmation expiration policy | **PARTIALLY IMPLEMENTED** | `OrderConfirmation.expires_at` (`TIMESTAMPTZ NOT NULL`) | Add `confirmation_ttl_minutes: int = 10` to `Settings`; reject `expires_at <= now()` with `409 CONFIRMATION_EXPIRED`. |
| 7 | Track confirmation consumption | **PARTIALLY IMPLEMENTED** | `OrderConfirmation.status` (`ConfirmationStatus`), `consumed_at` | Atomically set `status = CONSUMED, consumed_at = now()` inside placement TX; reject non-`PENDING` with `409 CONFIRMATION_ALREADY_USED` / `CONFIRMATION_INVALID`. |
| 8 | Require explicit user approval | **PARTIALLY IMPLEMENTED** | `OrderConfirmation` table & architecture contract | Implement `place_order` requiring non-empty `confirmation_id` token; never auto-confirm on preview. |
| 9 | Additional approval for totals `> ₹2,000` | **PARTIALLY IMPLEMENTED** | `budget_policy.requires_high_value_approval()`, `validate_high_value_approval_binding()`, `HighValueApproval` table, `Order` check constraint | Implement `POST /api/orders/high-value-approval` (REST-only, non-MCP) issuing distinct CSPRNG token; validate & consume atomically in `place_order()`. |
| 10 | Validate confirmation during placement | **MISSING** | `OrderConfirmation` schema | Lock `OrderConfirmation` row `FOR UPDATE`, verify hash, owner, `PENDING`, unexpired, `cart_version`, `grand_total_inr`. |
| 11 | Revalidate safety & restaurant availability at placement | **PARTIALLY IMPLEMENTED** | `policy/engine.py`, `availability_service.py`, `cart_service._enforce_restaurant_orderable_and_city()` | Re-run inside placement `FOR UPDATE` TX against live `Dish`, `Restaurant`, and `UserProfile` rows. |
| 12 | Process order transaction atomically | **MISSING** | PostgreSQL/SQLAlchemy session infrastructure | Single transaction creating `orders`, `order_items`, `order_status_events(PLACED)`, consuming confirmation (+ HV approval), clearing cart, incrementing `cart.version`, writing `audit_logs`. |
| 13 | Prevent duplicate order placement | **PARTIALLY IMPLEMENTED** | `uq_orders_user_idempotency (user_id, idempotency_key)`, `orders.confirmation_id` UNIQUE, `orders.high_value_approval_id` UNIQUE | Require `Idempotency-Key` header on `POST /api/orders`; return existing order (`200 OK`) on replay for same `(user_id, key)`. |
| 14 | Cancellation rules | **PARTIALLY IMPLEMENTED** | `OrderStatus.CANCELLED`, `Order.cancelled_reason` | Implement `POST /api/orders/{order_id}/cancel` locking order `FOR UPDATE`; allow only `PLACED` or `ACCEPTED`; reject others with `409 ORDER_NOT_CANCELLABLE`. |
| 15 | Order-status simulator | **PARTIALLY IMPLEMENTED** | `Order.next_transition_at`, partial index `idx_orders_sim_due`, `OrderStatusEvent` UNIQUE `(order_id, to_status)` | Implement `simulator_service.py` using `FOR UPDATE SKIP LOCKED`, atomic status+event writes, and configurable stage durations. |

---

## 4. Confirmation Security Audit

- **Storage:** `OrderConfirmation.token_hash` is `CHAR(64) UNIQUE NOT NULL` — enforces SHA-256 hash storage; raw confirmation tokens are never stored in DB or logs.
- **Invalid / fabricated / missing token:** Must return `400`/`409 CONFIRMATION_INVALID` without leaking whether another user's token exists.
- **Expired confirmation:** Check `expires_at <= now(UTC)`; update to `EXPIRED` and commit before returning `409 CONFIRMATION_EXPIRED` (or keep stateless check + periodic cleanup).
- **Previously consumed / invalidated:** `status != PENDING` → `409 CONFIRMATION_ALREADY_USED` (if `CONSUMED`) or `409 CONFIRMATION_STALE` (if `INVALIDATED`).
- **Cart modified / cleared after preview:** `_invalidate_pending_confirmations()` already runs inside `cart_service` mutations, AND `place_order` must double-check `cart.version == confirmation.cart_version` under `FOR UPDATE`.
- **Cross-user confirmation:** Return `409 CONFIRMATION_INVALID` (or `404`/`403`) — never consume another user's confirmation.

---

## 5. High-Value Approval Audit

- **Database enforcement already present:**
  - `high_value_approvals`: `approval_token_hash CHAR(64) UNIQUE`, `confirmation_id UNIQUE FK`, `CHECK (approved_total_inr > 2000)`, `cart_version`, `status`, `expires_at`, `consumed_at`.
  - `orders`: `CHECK (grand_total_inr <= 2000 OR (high_value_approved = true AND high_value_approval_id IS NOT NULL))`, `high_value_approval_id UNIQUE`.
- **Policy enforcement already present:**
  - `budget_policy.requires_high_value_approval(grand_total_inr)` strictly checks `> 2000` (`2000 → False`, `2001 → True`).
  - `budget_policy.validate_high_value_approval_binding()` validates `user_id`, `confirmation_id`, `status == PENDING`, `cart_version`, `approved_total_inr`, and timezone-aware `expires_at`.
- **Critical note on `POST /api/orders/high-value-approval`:**
  - Must be REST-only (never exposed as an MCP tool).
  - Must reject totals `<= 2000` with `409 HIGH_VALUE_NOT_REQUIRED`.
  - If a `PENDING` approval already exists for the same `confirmation_id`, handle the `uq_hv_approval_confirmation` unique constraint explicitly (reject duplicate issuance or rotate atomically — document decision before coding).
  - At placement, verify the SHA-256 hash of the supplied `high_value_approval_token` matches `approval.approval_token_hash` (in addition to `validate_high_value_approval_binding()`).

---

## 6. Atomic Transaction and Concurrency Audit

| Failure Scenario | Existing DB/Code Protection | Additional Enforcement Required in Stage 9 |
| :--- | :--- | :--- |
| Duplicate simultaneous `place_order` | `uq_orders_user_idempotency`, `orders.confirmation_id UNIQUE`, `orders.high_value_approval_id UNIQUE` | Lock order: `order_confirmations` → `carts` → `high_value_approvals` (`FOR UPDATE`) in a consistent global lock order to prevent deadlocks. Catch `IntegrityError` on idempotency race and return existing order. |
| Database failure mid-order creation | PostgreSQL ACID transaction | Wrap order + items + status event + consumption + cart clear + audit log in one `db.commit()` with `db.rollback()` on any exception. |
| Price change between preview & placement | `cart_items.unit_price_snapshot_inr`, `compute_cart_pricing()` | Inside `FOR UPDATE` TX, compare live `Dish.price_inr` and `grand_total_inr` against `OrderConfirmation`. If changed: update cart snapshots, bump `cart.version`, mark confirmation + HV approval `INVALIDATED`, **commit the invalidation**, return `409 PRICE_CHANGED`. |
| Cancellation racing with simulator | `Order.status`, `uq_order_events_order_to_status` | Both `cancel_order()` and simulator tick lock the `orders` row (`FOR UPDATE` / `FOR UPDATE SKIP LOCKED`) and guard `WHERE status IN (...)`. |
| Duplicate simulator workers | `idx_orders_sim_due`, `uq_order_events_order_to_status` | Use `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 50` + `ON CONFLICT (order_id, to_status) DO NOTHING`. |

---

## 7. Safety and Availability Revalidation Audit

- At `place_order` time, `order_service` MUST load current `UserProfile`, `Restaurant`, and `Dish` rows inside the transaction and invoke:
  1. `cart_service._enforce_restaurant_orderable_and_city()` (explicit closure, clock policy, `restaurant.city == active_delivery_city`).
  2. `policy.engine.assert_cart_policies()` (dietary, declared allergens, fish-name heuristic, fail-closed `unknown_empty` when user has allergens, explicit max budget if supplied).
  3. **Zero LLM involvement** and **zero reliance on `restaurant.description`** (trusted structured fields only).
  4. **Discrepancy / decision needed:** `REST_API_CONTRACT.md` defines `acknowledge_uncertain_allergen` on `POST /api/cart/items`, not on `POST /api/orders/preview` or `POST /api/orders`. Decide whether human REST `preview`/`place_order` accepts `acknowledge_uncertain_allergen` (default `False`) or strictly rejects unacknowledged uncertain items unless acknowledged at cart add (and never on MCP).

---

## 8. Order Lifecycle and Simulator Audit

- **Allowed transitions (per `ORDER_STATE_MACHINE.md`):**
  - `PLACED → ACCEPTED` (default `+20s`)
  - `ACCEPTED → PREPARING` (default `+30s`)
  - `PREPARING → OUT_FOR_DELIVERY` (default `+30s`)
  - `OUT_FOR_DELIVERY → DELIVERED` (default `+30s`, sets `next_transition_at = NULL`)
  - `PLACED` / `ACCEPTED` → `CANCELLED` (owner only, sets `next_transition_at = NULL`)
- **Crash recovery:** Purely DB-driven via `orders.next_transition_at`. Restarted/surviving workers pick up overdue rows on the next tick.
- **SSE stream (`GET /api/orders/{order_id}/stream`):** Should poll DB cleanly until terminal state (`DELIVERED` or `CANCELLED`) with `404` for non-owners. (Can be implemented in Stage 9.4 alongside tracking or kept minimal.)

---

## 9. Proposed Database Changes

**No blocking migration is required.** All 5 tables (`order_confirmations`, `high_value_approvals`, `orders`, `order_items`, `order_status_events`) and all required foreign keys, unique constraints, check constraints, and partial indexes already exist at Alembic head `0004_revoked_tokens`.

Optional non-blocking note:
- `OrderItem` stores immutable snapshots (`dish_name_snapshot`, `veg_type_snapshot`, `jain_friendly_snapshot`, `allergens_snapshot`, `unit_price_inr`, `quantity`, `line_total_inr = unit_price_inr * quantity`).
- `OrderConfirmation` does **not** store line-item snapshots directly; comparing `cart.version` + live `dishes.price_inr` + `grand_total_inr` inside the `FOR UPDATE` TX prevents silent drift.

---

## 10. Proposed API and Schema Design (Aligned with `REST_API_CONTRACT.md`)

New files proposed for Stage 9:
- `backend/app/schemas/order.py` (strict Pydantic v2, `extra="forbid"` on request models)
- `backend/app/services/order_service.py`
- `backend/app/services/simulator_service.py`
- `backend/app/api/orders.py` (mounted in `backend/app/main.py`)

Endpoints matching `docs/stage-1-2/REST_API_CONTRACT.md`:
1. `POST /api/orders/preview` (Bearer) → `200 OrderPreviewResponse`
2. `POST /api/orders/high-value-approval` (Bearer, REST-only, non-MCP) → `200 HighValueApprovalResponse`
3. `POST /api/orders` (Bearer + required `Idempotency-Key` header) → `201 OrderResponse` (`200` on idempotent replay)
4. `GET /api/orders` (Bearer, paginated) → `200 OrderListResponse`
5. `GET /api/orders/{order_id}` (Bearer, owner only, `404` otherwise) → `200 OrderDetailResponse` (with `timeline[]`)
6. `POST /api/orders/{order_id}/cancel` (Bearer, owner only) → `200 OrderResponse`
7. `GET /api/orders/{order_id}/stream` (Bearer, SSE, owner only — optional Stage 9.4)

---

## 11. Detailed Test Matrix

All tests must run against isolated `twiggy_genie_test`:
- **Preview:** empty cart (`400`), closed restaurant (`409`), city mismatch (`409`), diet/allergen violation (`422`), price drift bumps version & returns `price_changed=true`, `> ₹2,000` sets `requires_high_value_approval=true`, `₹2,000` sets `false`.
- **Confirmation security:** missing ID, fabricated ID, expired ID, consumed ID, invalidated ID (cart modified/cleared), cross-user ID, SHA-256 hash stored (never raw token).
- **High-value approval:** `R004`/`D0076` × 10 = `₹3,430` missing approval (`409`), invalid/expired/consumed/cross-user approval, `₹2,000` rejects HV endpoint (`409 HIGH_VALUE_NOT_REQUIRED`), price change invalidates HV approval.
- **Placement atomicity & concurrency:** duplicate `Idempotency-Key` returns same order (`200`), simultaneous placements with same confirmation create exactly 1 order, mid-TX DB failure rolls back completely, profile change after preview blocks placement (`422`), closed restaurant after preview blocks placement (`409`), price change after preview invalidates confirmation & commits invalidation (`409 PRICE_CHANGED`).
- **Cancellation & simulator:** cancel from `PLACED`/`ACCEPTED` succeeds, cancel from `PREPARING`/`OUT_FOR_DELIVERY`/`DELIVERED`/`CANCELLED` returns `409 ORDER_NOT_CANCELLABLE`, simulator advances through all 4 stages with no duplicate events, two concurrent simulator ticks (`FOR UPDATE SKIP LOCKED`) produce zero duplicates, cancel vs simulator race resolves cleanly, overdue recovery after restart works.
- **Authorization:** User B receives `404` on User A's `GET /api/orders/{id}`, `cancel`, and `stream`; revoked/expired tokens return `401`.

---

## 12. Recommended Implementation Substages

1. **Stage 9.1 — Preview & Confirmation Issuance:** `Settings` TTL/simulator fields, `app/schemas/order.py`, `preview_order()`, `POST /api/orders/preview`, tests.
2. **Stage 9.2 — High-Value Approval:** `issue_high_value_approval()`, `POST /api/orders/high-value-approval`, hash validation, tests.
3. **Stage 9.3 — Atomic Placement & Idempotency:** `place_order()`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{id}`, lock ordering, price-drift commit-invalidation, concurrency tests.
4. **Stage 9.4 — Cancellation, Simulator & Tracking:** `cancel_order()`, `POST /api/orders/{id}/cancel`, `simulator_service.py` (`FOR UPDATE SKIP LOCKED`), optional SSE `/stream`, race/recovery tests.

---

## 13. Risks and Unresolved Decisions

1. **Re-issuing HV approval on same `confirmation_id`:** `uq_hv_approval_confirmation` allows only one row per confirmation. Decide whether calling `POST /api/orders/high-value-approval` twice returns `409` or rotates the existing `PENDING` row.
2. **Uncertain allergen acknowledgement on preview/place:** Decide whether REST preview/place rejects unacknowledged `unknown_empty` / `Bhel Puri` items by default or accepts an explicit human REST flag (never exposed on MCP).
3. **Simulator execution model:** Confirm whether simulator ticks are invoked via an in-process background task in FastAPI lifespan or an explicit callable/worker loop (tests should invoke `advance_due_orders(db, now=...)` deterministically without sleeping).
4. **Error code consistency:** `budget_policy.validate_high_value_approval_binding()` currently raises `422 HIGH_VALUE_APPROVAL_REQUIRED`, whereas `REST_API_CONTRACT.md` lists `409 HIGH_VALUE_APPROVAL_REQUIRED`. Standardize the HTTP status code when wiring Stage 9.2/9.3.

---

## 14. Final Readiness Assessment

- **Database schema:** Complete and verified (`0004_revoked_tokens`).
- **Safety & policy layer:** Complete and verified (`164 passed` at `6d58209`).
- **Stage 9 runtime code:** Not started.
- **Assessment:** **Approved to proceed to Stage 9.1** once the four minor decisions in Section 13 are confirmed.
