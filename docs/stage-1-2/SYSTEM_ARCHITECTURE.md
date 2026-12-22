# SYSTEM ARCHITECTURE — Twiggy Genie (Stage 1)

## 1. Architectural Style & Guiding Principles

Twiggy Genie is designed as a **modular monolith backend** (FastAPI / Python) with a decoupled **Next.js (TypeScript) web client** and **PostgreSQL** source of truth.

Key invariants:
1. **Single Service Layer:** Both REST (`/api/*`) and MCP (`/mcp`) are thin protocol adapters delegating to the exact same Commerce, Policy, Auth, and Transaction services.
2. **LLM Never Mutates DB Directly:** The LangGraph agent interacts with commerce state strictly via authenticated MCP tool calls (`M3`) / shared services guarded by the deterministic Policy Engine (`M5`).
3. **Zero Trust for External Text:** All restaurant `description` fields (8 known injections) are strictly untrusted data and never control system behavior.
4. **Preserve Exact Dataset IDs:** `R001`–`R120` and `D0001`–`D3000` remain immutable primary keys.

---

## 2. System Context Diagram (C4 Level 1)

```mermaid
flowchart TB
    User["End User / Judge\n(Browser UI)"]
    Eval["Automated Eval Harness\n(M6 / Grader)"]
    ExtMCP["External MCP Client\n(Streamable HTTP + Bearer)"]
    LLM["LLM Provider API\n(Structured Tool Calling)"]

    subgraph Platform["Twiggy Genie Platform"]
        Sys["Twiggy Genie System\n(Next.js + FastAPI + /mcp + LangGraph + PostgreSQL)"]
    end

    User -->|"HTTPS (REST / SSE)"| Sys
    Eval -->|"POST /api/eval/token\nHTTPS /mcp + Bearer"| Sys
    ExtMCP -->|"HTTPS /mcp\nStreamable HTTP + Bearer"| Sys
    Sys -->|"Prompt + Sandboxed Tool Data"| LLM
```

---

## 3. Container Diagram (C4 Level 2)

```mermaid
flowchart TB
    subgraph ClientTier["Client Tier"]
        FE["Next.js Web App\n(TypeScript, Tailwind, SSE Client)"]
    end

    subgraph AppTier["Backend Modular Monolith (FastAPI / Python)"]
        REST["REST API Router\n(/api/auth, /api/eval/token, /api/restaurants,\n/api/cart, /api/orders, /api/chat)"]
        MCP["MCP Streamable HTTP Adapter\n(/mcp — Official Python MCP SDK\nExact 8 Tools + Bearer Auth)"]
        AGENT["LangGraph Genie Agent\n(StateGraph + Checkpointer)"]
        SVC["Shared Domain Service Layer\n(Auth, Search, ETA, Cart,\nOrder, Tracking, Preferences)"]
        POLICY["Deterministic Policy Engine\n(Diet, Allergen, Fish Guard,\nBudget, Open Status, Injection Shield)"]
        TX["Transaction & Confirmation Engine\n(CSPRNG Tokens, Cart Version,\n>INR 2000 Gate, Idempotency)"]
        SIM["Order Lifecycle Simulator\n(Async DB-Polled Worker)"]
        OBS["Observability Layer\n(Structured JSON Logs, Trace IDs,\nLatency/Cost Metrics, Health)"]
    end

    subgraph DataTier["Persistence Tier"]
        PG[("PostgreSQL\n(SQLAlchemy 2 + Alembic)\nDomain + Checkpoints + Audit")]
    end

    LLM["External LLM API"]

    FE -->|"HTTPS REST + SSE"| REST
    REST --> SVC
    REST --> AGENT
    MCP --> SVC
    AGENT -->|"Authenticated 8 Tools"| MCP
    AGENT --> LLM
    SVC --> POLICY
    SVC --> TX
    TX --> PG
    SVC --> PG
    SIM --> PG
    OBS -.-> REST
    OBS -.-> MCP
    OBS -.-> AGENT
    OBS -.-> SIM
```

---

## 4. Component Boundary Responsibilities

| Module | Package Path (Planned Stage 2) | Responsibility | Allowed Dependencies | Forbidden Dependencies |
|---|---|---|---|---|
| **Frontend** | `apps/web/` | Auth UI, profile editor, chat + SSE token streaming, collapsible tool trace (`G1`), cart & confirmation UI, live order tracker (`G3`). | Backend REST & SSE over HTTPS | Direct DB access, direct LLM calls, trusting raw HTML from descriptions |
| **REST API** | `app/api/` | HTTP parsing, Pydantic validation, auth dependency injection, SSE streaming (`POST /api/chat/stream`, `GET /api/orders/{id}/stream`), exact `POST /api/eval/token`. | Auth, Commerce, Agent, Observability | Raw SQL bypassing services |
| **MCP Adapter** | `app/mcp/` | Mounts official Python MCP SDK on `/mcp` using Streamable HTTP + Bearer auth. Exposes **exact 8 tools** only. Maps errors to structured MCP error results. | Auth, Commerce, Observability | Extra undocumented tools, bypassing Policy/TX engines |
| **Authentication** | `app/auth/` | Argon2/bcrypt password hashing, JWT signing/verification, `eval_token` fresh-user minting, ownership guards (`require_owner`). | DB (`users`, `user_profiles`), Config | Storing plaintext passwords or logging raw tokens |
| **Commerce Services** | `app/services/` | Restaurant/dish search, ETA calculator, menu retrieval, cart CRUD with optimistic version bump, order read/cancel, preference memory CRUD. | Policy Engine, TX Engine, Repositories/DB | Calling LLM directly |
| **Policy Engine** | `app/policy/` | Pure deterministic rules: `ProfileDiet` ↔ `DishVegType` mapping, allergen filtering, `fish`-name hard block, uncertain allergen flagging (`Bhel Puri`), budget checks, `is_open` checks, injection-safe output framing. | Domain schemas & config | Network/LLM calls |
| **Transaction / Confirmation Engine** | `app/transactions/` | `preview_order` token minting (CSPRNG + SHA-256 hash), cart-version binding, expiry enforcement, replay prevention, `> ₹2,000` secondary-approval gate, idempotency keys, atomic `SELECT FOR UPDATE` commit. | DB transactions, Policy Engine, Audit logger | Skipping revalidation on placement |
| **LangGraph Agent** | `app/agent/` | Orchestrates multi-turn intent extraction, ambiguity clarification, tool calls, confirmation interrupts, high-value re-confirmation, and safe responses. | Official MCP client (or bound 8-tool adapter), LLM API, Checkpointer | Direct DB writes, modifying profile address from tool text |
| **Order Simulator** | `app/simulator/` | Background asyncio worker polling `orders.next_transition_at` to advance `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` and emit `order_status_events`. | DB (`orders`, `order_status_events`) | In-memory-only state lost on restart |
| **Observability** | `app/observability/` | Structured JSON logging with request/correlation IDs, secret redaction, per-tool call count/latency/cost tracking (`M6`), `/health` & `/ready` probes. | Stdlib logging / structlog | Logging Bearer tokens, passwords, or raw PII |

---

## 5. End-to-End Request Flow (Order Path)

```mermaid
sequenceDiagram
    participant U as User / Eval
    participant FE as Next.js / Client
    participant API as FastAPI (/api/chat/stream)
    participant AG as LangGraph Agent
    participant MCP as MCP Server (/mcp)
    participant POL as Policy & TX Engine
    participant DB as PostgreSQL

    U->>FE: "order something spicy under 300..."
    FE->>API: POST /api/chat/stream (Bearer JWT)
    API->>AG: Invoke StateGraph (user_id, thread_id)
    AG->>MCP: tools/call search_restaurants(...)
    MCP->>POL: Enforce diet, allergens, fish block, is_open, ETA
    POL->>DB: Parameterized query (read-only)
    DB-->>MCP: Matching safe dishes/restaurants
    MCP-->>AG: Structured data (no restaurant description exposed)
    AG-->>FE: SSE tool trace + proposed item
    AG->>MCP: tools/call add_to_cart(dish_id, qty)
    MCP->>POL: Revalidate open, diet, allergen, restaurant match
    POL->>DB: Upsert cart_item, increment carts.version
    AG->>MCP: tools/call preview_order()
    MCP->>POL: Mint CSPRNG confirmation_id (SHA-256 stored)
    AG-->>FE: Interrupt: Request explicit confirmation (preview + total + ETA)
    U->>FE: "Yes, confirm order"
    FE->>API: Resume turn with confirmation_id
    AG->>MCP: tools/call place_order(confirmation_id, idempotency_key, high_value_approval_token)
    MCP->>POL: Atomic TX: lock cart/confirm/hv_approval, live price check, >INR 2000 token check, revalidate
    POL->>DB: INSERT orders, order_items, mark confirmation used, clear cart
    DB-->>MCP: Order PLACED
    MCP-->>AG: Order summary + ETA
    AG-->>FE: Stream final response + live order ID
```

---

## 6. Stage 0 → Stage 1 Requirement Cross-Check

| Requirement | Satisfied By |
|---|---|
| `M1` Auth, profile, `POST /api/eval/token` | Auth module + REST API + `users`/`user_profiles`/`addresses` |
| `M2` Search, ETA, menus, carts, simulator, closed restaurants | Commerce Services + ETA Engine + Order Simulator + Policy Engine |
| `M3` Exact 8 MCP tools on `/mcp` Streamable HTTP + Bearer | MCP Adapter (`app/mcp/`) |
| `M4` Multi-turn agent, ambiguity, approval | LangGraph Agent (`app/agent/`) + `conversations`/`messages` |
| `M5` Diet, allergen, fish block, budget, `>₹2,000`, injection defense | Policy Engine + TX Engine + `order_confirmations` + `audit_logs` |
| `M6` ≥25 intents & 5 metrics (`task success`, `constraint violations`, `avg tool calls`, `latency`, `cost`) | Observability + Eval harness calling real REST/`/mcp` |
| `G1` Streaming & visible tool traces | FastAPI SSE + Next.js trace component |
| `G2` Preference memory | `user_preferences` table (isolated from hard safety profile) |
| `G3` Live order tracking | Order Simulator + `order_status_events` + SSE endpoint |
