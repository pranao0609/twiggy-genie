# Stage 16 Architecture — Live Order Tracking (G3)

## Overview
Stage 16 upgrades Twiggy Genie's order tracking to durable, authenticated, reconnect-safe SSE streaming backed by PostgreSQL `order_status_events` (no new database migration needed) and an in-process post-commit fan-out broker (`OrderEventBroker`).

## Architecture Components
1. **Durable Event Log (`order_status_events`):** Already enforces `UNIQUE(order_id, to_status)` and monotonic `BIGSERIAL id`, providing duplicate prevention and a natural `Last-Event-ID` cursor.
2. **Event Hub & Replay (`backend/app/services/order_events.py`):**
   - `OrderLifecycleEventPayload` (`extra="forbid"`)
   - `parse_last_event_id()` (strict integer cursor validation)
   - `load_order_events_after()` (chronological replay)
   - `OrderEventBroker` (bounded thread-safe queues with clean unsubscribe)
   - `publish_order_events_after_commit()` (invoked **strictly after `db.commit()`** in `simulator_service.advance_due_orders()` and `order_service.cancel_order()`)
3. **Authenticated SSE Endpoint (`GET /api/orders/{order_id}/stream`):**
   - Requires Bearer JWT (`get_current_user`; never query params).
   - Validates ownership upfront (`404` if nonexistent or owned by another user).
   - Replays missed persisted events for `Last-Event-ID`.
   - Subscribes to `OrderEventBroker` + periodic PostgreSQL catch-up (multi-worker safe) deduplicated by `seen_ids`.
   - Sends `: keepalive\n\n` every ~10s, closes cleanly on terminal states (`DELIVERED`, `CANCELLED`), and always unsubscribes on disconnect.
4. **Genie Integration (`node_track_order`):** Resolves 1 active order automatically via MCP `track_order`; asks user to choose when multiple active orders exist.
5. **Frontend (`frontend/app/orders/[id]/page.tsx` & `frontend/lib/api.ts`):**
   - Uses authenticated `fetch` + `ReadableStream` (`Authorization` + `Last-Event-ID`).
   - Shows connection state (`Live`, `Reconnecting...`, `Completed`, `Polling fallback`), `✓ / ● / ○` progress badges, deduplicated timeline, bounded exponential backoff (`1s → 2s → 4s → 8s`), and 5s polling fallback only after SSE retries exhaust.
