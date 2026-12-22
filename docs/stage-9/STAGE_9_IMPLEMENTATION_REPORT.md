# Stage 9 Implementation Report — Order Confirmation, Transaction Processing & Lifecycle Simulator (M2 + M5)

**Date:** 2026-12-22
**Branch:** `main` (base commit `6d58209 feat: complete stage 8 centralized safety guardrails`)
**Alembic Head:** `0004_revoked_tokens` (no migration required)

---

## 1. Executive Summary

Implemented the complete Stage 9 runtime layer reusing all existing PostgreSQL tables (`order_confirmations`, `high_value_approvals`, `orders`, `order_items`, `order_status_events`), `pricing_service.py`, Stage 8 `policy/engine.py`, `cart_service.py`, `availability_service.py`, and `eta_service.py`.

---

## 2. Files Created and Modified

| Status | File | Description |
| :--- | :--- | :--- |
| Modified | `backend/app/core/config.py` | Added `confirmation_ttl_minutes`, simulator stage duration settings, and `simulator_batch_limit`. |
| Created | `backend/app/schemas/order.py` | Strict Pydantic v2 schemas (`extra="forbid"` on all request models) for preview, high-value approval, placement, list/detail, timeline, and cancellation. |
| Created | `backend/app/services/simulator_service.py` | DB-driven lifecycle simulator (`advance_due_orders(db, now=..., limit=...)`) using `FOR UPDATE SKIP LOCKED` and `ON CONFLICT (order_id, to_status) DO NOTHING`. |
| Created | `backend/app/services/order_service.py` | `preview_order`, `issue_high_value_approval`, `place_order`, `list_orders`, `get_order_detail`, `cancel_order` with deadlock-free global locking order. |
| Created | `backend/app/api/orders.py` | Authenticated REST router (`/api/orders/...`) including SSE `/stream`. |
| Modified | `backend/app/main.py` | Registered `orders.router`. |
| Created | `backend/tests/test_stage9_orders.py` | Comprehensive tests covering confirmation security, HV approval (`R004`/`D0076` × 10 = ₹3,430), price drift, availability/profile revalidation, idempotency, cancellation, simulator progression, crash recovery, and `FOR UPDATE SKIP LOCKED` concurrency. |
| Created | `docs/stage-9/STAGE_9_IMPLEMENTATION_REPORT.md` | This report. |

---

## 3. REST API Reference

| Method | Path | Auth | Notes |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/orders/preview` | Bearer | Creates CSPRNG confirmation token (SHA-256 stored), syncs snapshots on price drift, runs Stage 8 engine. |
| `POST` | `/api/orders/high-value-approval` | Bearer (REST-only, non-MCP) | Issues distinct CSPRNG approval token for orders strictly `> ₹2,000` (`409 HIGH_VALUE_NOT_REQUIRED` if `<= ₹2,000`, `409 HIGH_VALUE_APPROVAL_ALREADY_EXISTS` on duplicate). |
| `POST` | `/api/orders` | Bearer + `Idempotency-Key` | Atomic order placement (`201 Created`, `200 OK` on idempotent replay). |
| `GET` | `/api/orders` | Bearer | Paginated user-owned order history. |
| `GET` | `/api/orders/{order_id}` | Bearer | Order detail + immutable item snapshots + status timeline (`404` for non-owners). |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Owner cancellation allowed only from `PLACED` or `ACCEPTED` (`409 ORDER_NOT_CANCELLABLE` otherwise). |
| `GET` | `/api/orders/{order_id}/stream` | Bearer | SSE status stream terminating at `DELIVERED` or `CANCELLED`. |

---

## 4. Security & Transaction Guarantees

- **Global locking order:** `order_confirmations` → `carts` → `high_value_approvals` → `orders`.
- **Tokens:** Generated via `secrets.token_urlsafe(32)`, stored strictly as SHA-256 hex digests, verified with `hmac.compare_digest()`.
- **High-value threshold:** Strictly `> ₹2,000` (`₹2,000` → no extra approval, `₹2,001` / `₹3,430` → distinct approval token required).
- **Revalidation at placement:** Re-runs Stage 8 `assert_cart_policies(..., acknowledge_uncertain_allergen=False)` and restaurant availability/city checks inside the `FOR UPDATE` transaction.
- **Price drift:** Commits invalidation of confirmation + linked HV approval, updates cart snapshots, bumps cart version, and returns `409 PRICE_CHANGED`.
- **Idempotency:** Enforced by `(user_id, idempotency_key)` + unique confirmation/HV approval references + `IntegrityError` replay handling.
- **Simulator:** `PLACED → ACCEPTED (+20s) → PREPARING (+30s) → OUT_FOR_DELIVERY (+30s) → DELIVERED (+30s)`, DB-scheduled via `orders.next_transition_at`, crash-recoverable, multi-worker safe via `FOR UPDATE SKIP LOCKED`.

---

## 5. Verification Results (isolated `twiggy_genie_test`, PostgreSQL 17.7, port `5433`)

- `python -m compileall -q app alembic scripts tests` — passed (exit 0)
- `python -m ruff check app scripts tests` — `All checks passed!`
- `python scripts/audit_dataset.py` — passed (120 restaurants, 3,000 dishes, 40 intents, 9 closed, 430 `spice_level=0`, 875 empty `allergens`, 93 fish-named missing `fish` tag, 64 `Bhel Puri` missing `gluten` tag, 2 duplicate pairs, 8 injected restaurant IDs)
- `python -m alembic heads` — `0004_revoked_tokens (head)` (no migration required)
- `python -m pytest -q` — **`168 passed, 1 warning in 30.91s`** (4 comprehensive Stage 9 test suites + 164 prior tests; only pre-existing `StarletteDeprecationWarning` for `httpx`)
- `git diff --check` — passed (exit 0)
- Also fixed two real defects during verification:
  1. `order_service.py`: flushed `CONSUMED` status before bulk `_invalidate_pending_confirmations()` so consumed tokens are never overwritten as `INVALIDATED`.
  2. `tests/conftest.py`: added `DELETE FROM orders` before `DELETE FROM users` inside `cleanup_test_tables` (strictly within the isolated `twiggy_genie_test` guard).
  3. `api/orders.py`: switched `SessionLocal` to `get_session_factory()`.
  4. `order_service.py`: aligned `calculate_eta(rest_lat, rest_lng, user_lat, user_lng, prep_minutes)` call signature.
