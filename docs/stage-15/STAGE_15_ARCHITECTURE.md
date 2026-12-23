# Stage 15 Architecture — Preference Memory & Personalization (G2)

## Overview
Stage 15 adds persistent, user-scoped preference memory backed by PostgreSQL (`user_preferences` + existing `orders`/`order_items`), integrated into the LangGraph Genie agent and Stage 14 SSE observability stream while keeping **exactly 8 MCP tools** unchanged.

## Database Design
- Reuses `orders`, `order_items`, and `order_status_events` as the authoritative source of completed purchase history (no duplicate order-history table).
- Extends existing `user_preferences` via reversible Alembic migration `0005_extend_user_preferences`:
  - `confidence` (`FLOAT`, nullable, `0 <= confidence <= 1`)
  - `evidence_count` (`INTEGER`, NOT NULL, default `0`, `>= 0`)
  - `last_observed_at` (`TIMESTAMPTZ`, nullable)
  - `created_at` (`TIMESTAMPTZ`, NOT NULL, default `now()`)
  - Index `idx_user_preferences_user_source (user_id, source)`
  - Preserves existing `uq_user_pref_key (user_id, pref_key)` constraint.

## REST API Endpoints (`backend/app/api/preferences.py`)
Mounted **before** `orders.router` so `/api/orders/history/*` resolves cleanly before `/api/orders/{order_id}`.
- `GET /api/preferences` — structured summary (profile constraints, explicit & inferred memory, frequent dishes, favourites, cuisines, spice preference, typical budget)
- `PATCH /api/preferences` — explicit preference corrections (`preferred_spice_max`, `preferred_cuisines`, `disliked_cuisines`)
- `DELETE /api/preferences` — clears `user_preferences` rows for current user while preserving all completed orders
- `GET /api/orders/history` — completed (`DELIVERED`) orders list (optional `restaurant_id`, `limit`)
- `GET /api/orders/history/favorites` — frequently ordered dishes, favourite restaurants, preferred cuisines
- `GET /api/orders/history/{order_id}` — completed order detail (`404` if not found, not completed, or owned by another user)

## Agent & MCP Boundaries
- MCP server keeps **exactly the 8 existing tools**. No ninth tool added.
- Added `reorder_usual` and `preference_update` intents/nodes in `backend/app/agent/`:
  - `node_reorder_usual`: fetches user's most recent completed order, revalidates every dish against current restaurant availability + current `UserProfile` diet/allergen safety engine (`evaluate_dish_safety`), lists excluded dishes honestly, and asks for explicit selection before adding anything to cart.
  - `node_preference_update`: persists explicit lasting preference corrections (`source="explicit"`), never altering diet/allergen safety rules.
- Emits safe Stage 14 `agent.status` events during memory retrieval, safety revalidation, and preference updates.
