# Twiggy Genie — Architecture Overview

This root document is the concise entry point to the approved Stage 1 architecture. Detailed specifications, Mermaid diagrams, schemas, and ADRs live in [`docs/stage-1/`](docs/stage-1/).

## System Design Summary

- **Style:** Modular monolith backend (**FastAPI / Python**) + decoupled **Next.js (TypeScript)** frontend + **PostgreSQL 17** persistence.
- **Shared Service Layer:** REST (`/api/*`) and MCP (`/mcp`) share the exact same domain, policy, and transaction services.
- **MCP Endpoint:** `/mcp` using **Streamable HTTP** and per-user **Bearer token** authentication, exposing **exactly 8 tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Agent Orchestration:** **LangGraph** `StateGraph` (planned in later stage) invoking only authenticated MCP tools — the LLM **never** mutates PostgreSQL directly.
- **Transactional Safety:** Server-side CSPRNG `confirmation_id` bound to user, cart version, live total, and expiry; distinct single-use `high_value_approvals` token for orders `> ₹2,000`; `FOR UPDATE SKIP LOCKED` DB-backed order simulator.
- **Prompt-Injection Defense:** Restaurant `description` text (8 injected records) is completely excluded from model-facing MCP outputs and rendered strictly as escaped plain text on UI-only REST endpoints.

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
