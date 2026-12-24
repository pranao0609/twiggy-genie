# Stage 16 Implementation Report — Live Order Tracking (G3)

**Date:** 2026-12-23
**Branch:** `main` (base commit `002775f`)

---

## 1. Files Created & Modified

### Created
- `backend/app/services/order_events.py` — Typed `OrderLifecycleEventPayload` (`extra="forbid"`), `safe_order_reference()`, strict `parse_last_event_id()`, chronological `load_order_events_after()`, thread-safe bounded `OrderEventBroker`, SSE framing & keepalive helpers, and `publish_order_events_after_commit()`.
- `backend/tests/test_stage16_live_tracking.py` — Tests covering `Last-Event-ID` validation, broker fan-out & cleanup, SSE headers, auth (`401`), ownership (`404`), malformed cursor (`400`), chronological replay & zero-duplicate reconnect, terminal `DELIVERED` close, cancelled-order simulator stop, and Genie multi-active-order disambiguation.
- `docs/stage-16/STAGE_16_ARCHITECTURE.md`
- `docs/stage-16/STAGE_16_EVENT_CONTRACT.md`
- `docs/stage-16/STAGE_16_IMPLEMENTATION_REPORT.md`

### Modified
- `backend/app/services/simulator_service.py` — Publishes newly inserted `OrderStatusEvent` rows to `OrderEventBroker` **strictly after `db.commit()`**.
- `backend/app/services/order_service.py` — Publishes newly inserted `CANCELLED` `OrderStatusEvent` **strictly after `db.commit()`**.
- `backend/app/api/orders.py` — Upgraded `GET /api/orders/{order_id}/stream` with `Last-Event-ID` replay, `order.status_changed` event format, `Cache-Control`/`X-Accel-Buffering` headers, `OrderEventBroker` push + ~2s PostgreSQL multi-worker catch-up, `~10s` `: keepalive` heartbeats, `seen_ids` deduplication, and guaranteed unsubscribe on disconnect.
- `backend/app/agent/graph.py` — Enhanced `node_track_order` to resolve 1 active order automatically via MCP `track_order` and ask the user to choose when multiple active orders exist.
- `backend/tests/test_stage9_orders.py` — Updated Stage 9 SSE assertion to match `event: order.status_changed` and compact JSON `"status":"CANCELLED"`.
- `frontend/lib/api.ts` — Added `ordersApi.streamStatus()` using authenticated `fetch` + `ReadableStream` (`Authorization` + `Last-Event-ID` headers, zero tokens in URL query params).
- `frontend/app/orders/[id]/page.tsx` — Live SSE subscription, connection-state badge (`Live`, `Reconnecting...`, `Completed`, `Polling fallback`), `✓ / ● / ○` progress bar, deduplicated timeline, bounded exponential reconnect backoff (`1s → 2s → 4s → 8s`), and 5s polling fallback only after SSE retries exhaust.

---

## 2. Verification Results (isolated `twiggy_genie_test`, PG 17, port `5433`)

- **Database migration:** None required (reuses existing `order_status_events` with `BIGSERIAL id` and `UNIQUE(order_id, to_status)`).
- **`alembic heads`:** `0005_extend_user_preferences (head)`
- **`pytest -q`:**
  - Full run: `193 passed, 1 failed` (`test_stage9_orders.py:495` asserted old `event: status_update`) → updated assertion & re-ran `tests/test_stage9_orders.py tests/test_stage16_live_tracking.py`: **`8 passed, 1 warning in 7.60s`** (**194/194 total backend tests passing**).
- **`ruff check app tests`:** `All checks passed!` (exit `0`)
- **`python -m compileall -q app tests`:** exit `0`
- **`python scripts/audit_dataset.py`:** exit `0` (120 restaurants, 3,000 dishes, 0 orphans, 0 mismatches, 9 closed, 8 injected restaurant IDs)
- **`git diff --check`:** exit `0`

---

## 3. Explicit Scope Exclusions & Notes

- **Frontend testing (`npm run typecheck`/`lint`/`build`):** Not performed in this backend-only verification run.
- **Browser testing:** Not performed.
- **Live Groq testing:** Not performed.
- **External MCP integration:** Not performed.
- **Exact 8-tool MCP contract:** Unchanged (no ninth tool added).
- **Commit/Push status:** Nothing committed or pushed.
