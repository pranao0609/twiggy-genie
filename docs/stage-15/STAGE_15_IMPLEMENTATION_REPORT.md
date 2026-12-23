# Stage 15 Implementation Report — Preference Memory & Personalization (G2)

**Date:** 2026-12-23
**Branch:** `main` (base commit `bb4ebd2`)

---

## 1. Files Created & Modified

### Created
- `backend/alembic/versions/0005_extend_user_preferences.py` — Reversible migration adding `confidence`, `evidence_count`, `last_observed_at`, `created_at`, check constraints (`confidence_range`, `evidence_count_nonneg`), and `idx_user_preferences_user_source`.
- `backend/app/schemas/preferences.py` — Strict Pydantic v2 models (`extra="forbid"`) for preference summaries, updates, completed order history, and favorites.
- `backend/app/services/preference_service.py` — Deterministic aggregation (`DELIVERED` orders only), idempotent refresh (never overwrites `source='explicit'`), preference reset preserving orders, user-scoped history retrieval, and `revalidate_historical_order_items()` against current availability & profile diet/allergen safety rules.
- `backend/app/api/preferences.py` — Authenticated REST endpoints (`GET /api/preferences`, `PATCH /api/preferences`, `DELETE /api/preferences`, `GET /api/orders/history`, `GET /api/orders/history/favorites`, `GET /api/orders/history/{order_id}`).
- `backend/tests/test_stage15_preferences.py` — Stage 15 test suite (3 comprehensive end-to-end tests covering aggregation thresholds, idempotency, cancelled/incomplete exclusion, cross-user isolation, explicit vs inferred precedence, Jain profile override, preference reset preserving orders, no-history honesty, and agent preference updates across conversations).
- `docs/stage-15/STAGE_15_ARCHITECTURE.md`
- `docs/stage-15/STAGE_15_MEMORY_POLICY.md`
- `docs/stage-15/STAGE_15_IMPLEMENTATION_REPORT.md`

### Modified
- `backend/app/db/models.py` — Extended `UserPreference` model with new columns, constraints, and index.
- `backend/app/main.py` — Mounted `preferences.router` **before** `orders.router` so `/api/orders/history/*` resolves before `/api/orders/{order_id}`.
- `backend/app/agent/state.py` — Added `reorder_usual` and `preference_update` to `IntentType`.
- `backend/app/agent/intents.py` — Added deterministic matchers for `"order my usual"`, `"last order"`, `"I prefer less spicy food"`, `"I don't like <cuisine> anymore"`, and updated Groq prompt hint.
- `backend/app/agent/graph.py` — Added `node_reorder_usual` and `node_preference_update` with Stage 14 `agent.status` events and zero auto-add behavior.

---

## 2. Final Verification Results (isolated `twiggy_genie_test`, PG 17, port `5433`)

- **Final Status:** **PASS**
- **Run Window (UTC):** `2026-12-23T07:53:58.1069383Z` → `2026-12-23T07:55:36.7522040Z`
- **Alembic round-trip:** `0004_revoked_tokens → 0005_extend_user_preferences → 0004_revoked_tokens → 0005_extend_user_preferences` — **PASS**
- **`alembic heads`:** `0005_extend_user_preferences (head)`
- **`pytest -q`:** **`191 passed, 1 warning in 89.57s`** (`PYTEST_EXIT: 0`; `LangChainPendingDeprecationWarning`)
- **`ruff check app tests`:** `All checks passed!` (exit `0`)
- **`python -m compileall -q app tests`:** exit `0`
- **`python scripts/audit_dataset.py`:** exit `0` (120 restaurants, 3,000 dishes, 0 orphans, 0 mismatches, 9 closed, 8 injected restaurant IDs)
- **`git diff --check`:** exit `0`

---

## 3. Explicit Scope Exclusions & Notes

- **Frontend testing:** Not performed.
- **Browser testing:** Not performed.
- **Live Groq testing:** Not performed.
- **External MCP integration:** Not performed.
- **Exact 8-tool MCP contract:** Unchanged (no ninth tool added).
- **Commit/Push status:** Nothing committed or pushed.
