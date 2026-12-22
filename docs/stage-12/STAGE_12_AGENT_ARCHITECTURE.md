# Stage 12 — Genie LangGraph Agent Architecture (M4)

## Overview
- **Framework:** LangGraph `StateGraph(GenieState)` (`langgraph==0.6.11`) with native `interrupt()` / `Command(resume=...)` human-in-the-loop order confirmation.
- **Only External LLM Provider:** **Groq** (`openai/gpt-oss-120b` at `https://api.groq.com/openai/v1/chat/completions`) via existing `httpx`. No OpenAI or Gemini clients remain.
- **Commerce Interface:** Exclusively through `GenieMcpAdapter` → official Python MCP SDK (`ClientSession` + `streamable_http_client`) → mounted `/mcp/` endpoint (exact 8 tools).
- **Persistence:** Existing PostgreSQL `conversations` and `messages` tables (zero schema migrations required).

## Key Security & Hardening Guarantees
1. **Independent Deterministic Confirmation Gate (`backend/app/agent/graph.py`):**
   - `classify_confirmation_message()` validates the raw latest user message against strict exact-phrase allowlists (no substring matching).
   - Applied independently in `node_confirm_interrupt()`, `_route_after_interrupt()`, `node_handle_confirmation()`, and `node_place_order()`.
   - An LLM-generated `intent="confirm_order"` or prompt injection can **never** authorize order placement.
2. **Groq Structured JSON Schema Extraction (`backend/app/agent/intents.py`):**
   - Strict `response_format` (`type: "json_schema"`, `strict: true`, `additionalProperties: false`, all fields required) generated directly from `ExtractedIntent`.
   - `GROQ_API_KEY` sent strictly via `Authorization: Bearer` header (never query params, never logged, never in state/DB).
   - Bounded retries ONLY for transient failures (`429`, `5xx`, timeouts, transport errors). Permanent errors (`400`, `401`, `403`, `404`) do not retry.
   - Deterministic fallback on missing key, error, timeout, invalid JSON, or Pydantic validation error.
3. **MCP Retry Safety (`backend/app/agent/mcp_adapter.py`):**
   - Read-only tools retry boundedly; non-idempotent mutating tools (`add_to_cart`, `preview_order`, `cancel_order`) run strictly once; `place_order` retries only with `idempotency_key`.
4. **Explicit Dish Selection (`backend/app/agent/graph.py`):**
   - Natural-language dish search shows numbered eligible `menu_candidates` and leaves cart empty until user selects (`"select <n>"` or direct `"Add Dxxxx"`).
5. **Per-Conversation Advisory Lock (`backend/app/api/agent.py`):**
   - Session-level `pg_advisory_lock` / `pg_advisory_unlock` held on a dedicated `AUTOCOMMIT` connection across the full turn & persistence (no DB transaction held across MCP calls).
