# Twiggy Genie — Architecture Overview

This root document is the concise entry point to the approved Stage 1 architecture. Detailed specifications, Mermaid diagrams, schemas, and ADRs live in [`docs/stage-1/`](docs/stage-1/).

## System Design Summary

- **Style:** Modular monolith backend (**FastAPI / Python**) + decoupled **Next.js `15.5.31` (TypeScript)** frontend + **PostgreSQL 17/18** persistence (`Neon Free` for production; isolated `twiggy_genie_test` locally).
- **Shared Service Layer:** REST (`/api/*`) and MCP (`/mcp/`) share the exact same domain, policy, and transaction services.
- **MCP Endpoint:** `/mcp/` (`POST /mcp` redirects `307` → `/mcp/`) using **Streamable HTTP** and per-user **Bearer token** authentication, exposing **exactly 8 tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Agent Orchestration:** **LangGraph** `StateGraph` (implemented & verified) invoking only authenticated MCP tools — the LLM **never** mutates PostgreSQL directly. Uses **Groq (`openai/gpt-oss-120b`)** as the sole external provider with automatic deterministic fallback (OpenAI/Gemini intentionally excluded).
- **Multi-Turn Budget Enforcement:** Explicit total budgets (`pending_max_price_inr`) persist across discovery, disambiguation, selection, cart modification, and preview turns, enforcing `quantity × price` against the active budget before mutating the cart.
- **Transactional Safety:** Server-side CSPRNG `confirmation_id` bound to user, cart version, live total, and expiry; distinct single-use `high_value_approvals` token for orders `> ₹2,000`; `FOR UPDATE SKIP LOCKED` DB-backed order simulator with authenticated SSE live tracking (`Last-Event-ID` replay).
- **Prompt-Injection Defense:** Restaurant `description` text (8 injected records) is completely excluded from model-facing MCP outputs and rendered strictly as escaped plain text on UI-only REST endpoints.
- **Live Links & Deployment Architecture ($0 Budget):**
  - GitHub Repository: https://github.com/pranao0609/twiggy-genie
  - Database: Neon Free PostgreSQL (`neondb`, migrated to `0005_extend_user_preferences`, `120` restaurants, `3,000` dishes, `9.21 MB`)
  - Backend + MCP: Render Free Docker ([`render.free.yaml`](render.free.yaml), [`backend/Dockerfile`](backend/Dockerfile)) — **LIVE at `https://twiggy-genie-a9sq.onrender.com` (`/health` `200 OK`, `/mcp/` verified end-to-end)**
  - Frontend: Vercel Hobby Next.js ([`frontend/vercel.json`](frontend/vercel.json)) — **LIVE at `https://twiggy-genie-two-alpha.vercel.app/`**
  - Walkthrough Script: [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md)

## Detailed Architecture Documents

| Area | Document |
|---|---|
| C4 Context, Container & Sequence Diagrams | [docs/stage-1/SYSTEM_ARCHITECTURE.md](docs/stage-1/SYSTEM_ARCHITECTURE.md) |
| Architectural Decision Records (13 ADRs) | [docs/stage-1/ARCHITECTURE_DECISIONS.md](docs/stage-1/ARCHITECTURE_DECISIONS.md) |
| Normalized Database Schema & Constraints | [docs/stage-1/DATA_MODEL.md](docs/stage-1/DATA_MODEL.md) |
| Entity-Relationship Diagram | [docs/stage-1/ER_DIAGRAM.md](docs/stage-1/ER_DIAGRAM.md) |
| REST API Contract (incl. `POST /api/eval/token`) | [docs/stage-1/REST_API_CONTRACT.md](docs/stage-1/REST_API_CONTRACT.md) |
| Exact 8 MCP Tool Pydantic Schemas | [docs/stage-1/MCP_TOOL_CONTRACTS.md](docs/stage-1/MCP_TOOL_CONTRACTS.md) |
| LangGraph Agent StateGraph & Interrupts | [docs/stage-1/AGENT_ARCHITECTURE.md](docs/stage-1/AGENT_ARCHITECTURE.md) |
| Order Lifecycle, Confirmation & Simulator | [docs/stage-1/ORDER_STATE_MACHINE.md](docs/stage-1/ORDER_STATE_MACHINE.md) |
| Threat Model & 8 Injection Regression Tests | [docs/stage-1/THREAT_MODEL.md](docs/stage-1/THREAT_MODEL.md) |
| ETA Formula, City Centroids & Search Pipeline | [docs/stage-1/ETA_AND_SEARCH_DESIGN.md](docs/stage-1/ETA_AND_SEARCH_DESIGN.md) |
| Deployment, HTTPS, CORS & Observability | [docs/stage-1/DEPLOYMENT_ARCHITECTURE.md](docs/stage-1/DEPLOYMENT_ARCHITECTURE.md) |
| Quick References | [docs/DATA_FLOW.md](docs/DATA_FLOW.md) · [docs/SECURITY.md](docs/SECURITY.md) · [docs/TECH_STACK.md](docs/TECH_STACK.md) |
