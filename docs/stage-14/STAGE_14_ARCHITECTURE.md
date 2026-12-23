# Stage 14 Architecture — Streaming & Tool-Call Observability (G1)

## Overview
Stage 14 adds real-time Server-Sent Events (SSE) streaming and safe MCP tool-call observability to Twiggy Genie while preserving:
- `POST /api/agent/chat` (unchanged synchronous contract)
- The exact 8-tool Streamable HTTP MCP server at `/mcp`
- Groq `openai/gpt-oss-120b` intent extraction with deterministic fallback
- All Stage 8–12 dietary, allergen, budget, confirmation, high-value approval, and ownership guardrails

## Execution Flow
1. Browser sends authenticated `POST /api/agent/chat/stream` with Bearer JWT (`fetch` + `ReadableStream`).
2. Endpoint validates JWT (`get_current_auth`) and conversation ownership (`404` on mismatch) **before** opening the stream.
3. FastAPI returns `StreamingResponse(media_type="text/event-stream")` with `Cache-Control: no-cache, no-transform`, `Connection: keep-alive`, and `X-Accel-Buffering: no`.
4. `stream.started` is emitted immediately.
5. A worker thread opens its own SQLAlchemy session, acquires the per-conversation PostgreSQL advisory lock, persists the user message, and executes the **exact same** `run_genie_turn()` LangGraph graph and `GenieMcpAdapter`.
6. Real execution callbacks push strictly validated events into a bounded thread-safe `EventEmitter` queue (`max_buffer=256`):
   - `agent.status` on graph node entry/completion
   - `tool.started` / `tool.retry` / `tool.completed` / `tool.failed` from `GenieMcpAdapter.acall_tool()`
   - `cart.updated` after real successful `add_to_cart` / `view_cart` MCP calls
   - `approval.required` after real `preview_order` MCP calls
7. No ORM transaction is held open while waiting on client consumption.
8. Idle waits emit `: keepalive\n\n` every ~10s. Disconnects set `emitter.cancel()` cleanly.
9. Completed assistant reply is emitted in word-safe `response.delta` chunks (`delivery_mode="chunked_reply"` — honestly marked because replies are built deterministically from structured node outputs rather than private model token streams).
10. Stream terminates with either `stream.completed` or sanitized `stream.error`.

## Files Created / Modified
- New: `backend/app/agent/events.py`
- Modified: `backend/app/agent/mcp_adapter.py`
- Modified: `backend/app/agent/graph.py`
- Modified: `backend/app/api/agent.py`
- Modified: `frontend/lib/types.ts`, `frontend/lib/api.ts`, `frontend/app/globals.css`, `frontend/app/genie/page.tsx`
- New: `backend/tests/test_stage14_streaming.py`
