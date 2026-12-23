# Stage 14 Implementation Report — Streaming & Tool-Call Observability (G1)

**Date:** 2026-12-23
**Branch:** `main` (base commit `b15a08e`)

---

## 1. Files Created & Modified

### Backend
- Created: `backend/app/agent/events.py` — Versioned `1.0` `StreamEvent` contract, 11 typed Pydantic payload models (`extra="forbid"`), thread-safe bounded `EventEmitter`, SSE framing/keepalive helpers, safe argument/result/error redaction helpers, and word-safe reply chunking (`delivery_mode="chunked_reply"`).
- Modified: `backend/app/agent/mcp_adapter.py` — Added optional `event_callback` emitting real `tool.started`, `tool.retry`, `tool.completed`, and `tool.failed` events with `latency_ms` and safe redacted summaries; retry-safety rules unchanged.
- Modified: `backend/app/agent/graph.py` — Added optional `event_emitter` to `AgentRuntimeContext`, emitting real `agent.status`, `cart.updated` (without `cart_id`), and `approval.required` (without `confirmation_id`/`high_value_approval_token`) events from actual node execution.
- Modified: `backend/app/api/agent.py` — Preserved `POST /api/agent/chat` unchanged; added authenticated `POST /api/agent/chat/stream` returning `StreamingResponse(media_type="text/event-stream")` with `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`, dedicated worker DB session (never holding transactions open across client yields), PostgreSQL advisory lock serialization, `~10s` `: keepalive` heartbeats, disconnect cancellation, and guaranteed terminal `stream.completed` or sanitized `stream.error`.
- Created: `backend/tests/test_stage14_streaming.py` — Tests covering event schema/sequence/redaction, SSE headers & auth (`401`) & ownership (`404`), full streaming disambiguation → `add_to_cart` (`cart.updated`) → `preview_order` (`approval.required`), non-streaming compatibility, MCP retry/failure visibility (`tool.retry` on read-only, no retry on `add_to_cart`), and sanitized `stream.error`.

### Frontend
- Modified: `frontend/lib/types.ts` — Added `StreamEventType`, `AgentStreamEvent`, `LiveTimelineEntry`.
- Modified: `frontend/lib/api.ts` — Added `agentApi.streamChat()` using native `fetch` + `ReadableStream` SSE parser with `AbortController` support.
- Modified: `frontend/app/globals.css` — Added compact `.timeline-live` styles matching the existing light design system.
- Modified: `frontend/app/genie/page.tsx` — Switched to `streamChat` with live execution timeline (`running`, `completed`, `failed`, `retrying` + tool latency + safe summaries), streamed `response.delta` text, live `cart.updated` pill sync, **Stop** button (`AbortController`), duplicate-submission lock, and full preservation of clickable candidate buttons, preview confirmation, in-memory high-value approval, order-placed card, and recent conversations.

### Documentation
- `docs/stage-14/STAGE_14_ARCHITECTURE.md`
- `docs/stage-14/STAGE_14_EVENT_CONTRACT.md`
- `docs/stage-14/STAGE_14_IMPLEMENTATION_REPORT.md`

---

## 2. Backend-Only Verification Results (2026-12-23)

**Final Status:** **PASS** — Backend-only verification passed.

| Check | Result |
|---|---|
| `pytest -q` (full suite, isolated `twiggy_genie_test`, PG 17, port `5433`) | **`188 passed, 1 warning in 85.28s`** (exit `0`; `LangChainPendingDeprecationWarning`) |
| `ruff check app tests` | `All checks passed!` (exit `0`) |
| `python -m compileall -q app tests` | exit `0` |
| `python scripts/audit_dataset.py` | exit `0` (120 restaurants, 3,000 dishes, 0 orphans, 0 mismatches, 9 closed, 8 injected restaurant IDs) |
| `alembic heads` | `0004_revoked_tokens (head)` |
| `git diff --check` | exit `0` |

### Coverage Summary (`backend/tests/test_stage14_streaming.py` — 5 tests)
- **Event contract (`events.py`):** All 11 event types validated against strict Pydantic schemas (`extra="forbid"` on both envelope and payload models), `event_id` (`<stream_id>:<sequence>`), `stream_id`, monotonic `sequence`, UTC timezone-aware timestamps, multiline JSON SSE framing, `: keepalive\n\n` heartbeats, bounded buffer (`max_buffer=2`) preserving terminal events, and post-close emission suppression.
- **MCP adapter (`mcp_adapter.py`):** Mocked timeout/retry tests verifying `tool.started` → `tool.retry` → `tool.started` → `tool.failed` for read-only `view_cart`, and `tool.started` → `tool.failed` ONLY (no retry) for non-idempotent `add_to_cart`; malformed adversarial error response mapped safely to `MCP_TOOL_ERROR` without leaking raw text.
- **Security & redaction:** Verified zero Bearer tokens, `confirmation_id`, `idempotency_key`, `high_value_approval_token`, `cart_id`, or raw stack traces appear in any emitted event or SSE wire frame.
- **LangGraph & SSE endpoint (`POST /api/agent/chat/stream`):** Auth (`401`), cross-user ownership (`404`), SSE headers (`text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`), strict event ordering, `agent.status`, `tool.*`, `response.delta`, `cart.updated`, `approval.required`, terminal `stream.completed` & sanitized `stream.error`, disconnect cancellation (`emitter.cancel()`), concurrent stream serialization via PostgreSQL advisory lock, and unchanged non-streaming `POST /api/agent/chat` contract.

### Explicit Scope Exclusions
- **Frontend testing:** Not performed.
- **Browser testing:** Not performed.
- **Live Groq testing:** Not performed.
- **External MCP integration:** Not performed.

---

## 3. Notes & Remaining Limitations

- **Response streaming honesty:** `response.delta` emits word-safe chunks (`delivery_mode="chunked_reply"`) of the completed structured reply rather than claiming to stream private LLM reasoning tokens.
- **No database schema changes:** Existing 16 tables and Alembic head `0004_revoked_tokens` are untouched.
- **Exact 8-tool MCP contract:** Unchanged.
- **Commit/Push status:** Nothing committed or pushed.
