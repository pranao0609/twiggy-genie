# Twiggy Genie — System Architecture

> **Production Stack ($0 Budget):** Next.js `15.5.31` (**Vercel Hobby**) · FastAPI + Streamable HTTP MCP (**Render Free**) · PostgreSQL `18.7` (**Neon Free**) · Groq `openai/gpt-oss-120b` + optional Gemini + deterministic fallback.
>
> **Live URLs:** [Frontend](https://twiggy-genie-two-alpha.vercel.app/) · [Backend Health](https://twiggy-genie-a9sq.onrender.com/health) · MCP: `https://twiggy-genie-a9sq.onrender.com/mcp/` · [GitHub](https://github.com/pranao0609/twiggy-genie) · Dockerfile: [`backend/Dockerfile`](backend/Dockerfile)

---

## 1. High-Level System Diagram

```mermaid
flowchart TB
    subgraph Clients["Clients & Evaluators"]
        WEB["Web App (Next.js 15.5.31)<br/>Vercel Hobby"]
        EXT["External MCP Clients<br/>(Inspector / Cursor / Claude / Eval)"]
    end

    subgraph Backend["FastAPI Modular Monolith (Render Free Docker)"]
        API["REST API (/api/*)<br/>Auth, Profile, Catalogue, Cart, Orders, Agent, SSE"]
        MCP["MCP Server (/mcp/)<br/>Streamable HTTP · Exact 8 Tools"]
        AGENT["LangGraph Genie Agent<br/>StateGraph + Persistent Memory"]
        POL["Deterministic Policy Engine<br/>Diet · Allergen · Budget · Trust · AuthZ"]
        TXN["Order & Confirmation Engine<br/>CSPRNG ID · HV Approval · Idempotency"]
        SIM["Order Lifecycle Simulator<br/>PLACED → ACCEPTED → PREPARING →<br/>OUT_FOR_DELIVERY → DELIVERED"]
    end

    subgraph External["Data & LLM"]
        DB[("Neon Free PostgreSQL<br/>neondb · 120 restaurants · 3,000 dishes")]
        LLM["Groq (openai/gpt-oss-120b)<br/>→ Secondary Groq → Gemini → Deterministic"]
    end

    WEB -->|"HTTPS + Bearer JWT / SSE"| API
    EXT -->|"HTTPS Streamable HTTP + Bearer JWT"| MCP
    API --> AGENT
    AGENT -->|"Authenticated MCP Calls"| MCP
    AGENT -->|"Intent Classification Only"| LLM
    API --> POL
    MCP --> POL
    POL --> TXN
    TXN --> DB
    SIM --> DB
```

**Core principle:** REST (`/api/*`) and MCP (`/mcp/`) share the exact same domain, policy, and transaction service layer. The LLM **never** writes to PostgreSQL and **never** authorizes orders.

---

## 2. Authentication & User Isolation Flow

- Passwords hashed with **Argon2id**; access tokens are **HS256 JWTs** requiring `sub`, `exp`, `iat`, and `jti`.
- Server-side logout (`POST /api/auth/logout`) records `jti` in PostgreSQL `revoked_tokens`.
- `POST /api/eval/token` creates an isolated evaluation user with the requested profile (`diet`, `allergens`, `city`, `budget`) and returns `{"token": "..."}`.
- Every `/mcp/` request runs through `BearerAuthMcpMiddleware`, which resolves the authenticated `user_id` into a request-scoped `ContextVar`. Client-supplied `user_id` fields are forbidden (`additionalProperties: false` advertised and enforced at runtime).
- Carts, orders, confirmations, high-value approvals, conversations, and preferences are strictly scoped to the authenticated user.

---

## 3. Exact 8 MCP Tools (`/mcp/`)

| Tool | Type | Purpose |
| --- | --- | --- |
| `search_restaurants` | Read | Search orderable restaurants with filters & ETA (strips untrusted `description`) |
| `get_menu` | Read | Retrieve dishes with dietary & allergen safety status (strips untrusted `description`) |
| `add_to_cart` | Mutate | Add `D0001`–`D3000` (qty `1–50`) with full-cart policy revalidation |
| `view_cart` | Read | Live server-priced cart snapshot, version, and price-drift warnings |
| `preview_order` | Mutate | Computes authoritative bill & issues single-use CSPRNG `confirmation_id` |
| `place_order` | Mutate | Atomic placement requiring valid `confirmation_id`, `idempotency_key`, and HV token if `> ₹2,000` |
| `track_order` | Read | Owned order snapshot and status timeline |
| `cancel_order` | Mutate | Cancel owned order in `PLACED` or `ACCEPTED` status |

> `POST /mcp` without a trailing slash returns `307 Temporary Redirect` to `/mcp/`. Always configure MCP clients directly with `https://twiggy-genie-a9sq.onrender.com/mcp/`.

---

## 4. Order Confirmation & High-Value Approval Lifecycle

```mermaid
sequenceDiagram
    actor User
    participant Client as Genie / MCP Client
    participant API as Backend + Policy Engine
    participant DB as PostgreSQL

    User->>Client: "Preview my order"
    Client->>API: preview_order (MCP)
    API->>DB: Lock cart, re-price live, revalidate diet/allergens/budget
    API->>DB: Store SHA-256(confirmation_id) bound to user, cart_version, total, expiry
    API-->>Client: Preview + single-use confirmation_id (requires_high_value_approval?)

    alt Grand total > ₹2,000
        User->>API: POST /api/orders/high-value-approval (REST only, expected_total_inr)
        API->>DB: Store SHA-256(high_value_approval_token)
        API-->>User: Single-use approval token
    end

    User->>Client: Explicit confirmation ("Yes, place it")
    Client->>API: place_order(confirmation_id, idempotency_key, hv_token?)
    API->>DB: Verify hash, ownership, expiry, version, total & consume atomically
    API-->>Client: 201 PLACED (replays return 409 CONFIRMATION_ALREADY_USED)
```

- **Why `confirmation_id` lives in code:** LLM reasoning and chat history can never serve as authorization proof; atomic SHA-256 single-use consumption prevents replay, stale-cart checkout, and concurrent duplicate-order races (`[201, 409]`).
- **Two-gate protection:** Normal orders require explicit confirmation; orders strictly `> ₹2,000` (e.g., `R004`/`D0076` × 10 = `₹3,430`) require a distinct human REST approval bound to the exact total.

---

## 5. Multi-Turn Agent & Budget Enforcement

- **Ask vs. Act:** Ambiguous requests, dish searches, restaurant disambiguations, and time-of-day suggestions **never auto-add** to the cart — Genie shows safe numbered candidates and waits for explicit selection (`select 1`, `select 2`).
- **Persistent total budgets:** Explicit budgets (`pending_max_price_inr`) persist across discovery, disambiguation, selection, cart modification, and preview turns, enforcing `quantity × price` against the total budget **before** calling MCP `add_to_cart`.
- **Confirmation gate:** `classify_confirmation_message()` validates the raw user message against strict exact-phrase allowlists — phrases like `"Maybe later"`, `"Haan, baad mein"`, `"Order mat karo"`, and `"ऑर्डर मत करो"` never place orders.
- **Provider resilience:** Classifies intent using Groq primary (`openai/gpt-oss-120b`) → Groq secondary → optional Gemini → deterministic parser. Devanagari dish entities returned by an LLM are normalized to DB-compatible English (`पनीर बिरयानी` → `paneer biryani`).

---

## 6. Trust Boundaries & Guardrails

| Threat | Defense in Code |
| --- | --- |
| Allergen & diet violations | Deterministic server-side policy (`veg`, `jain`, `eggetarian`, `nonveg`), fish-name heuristics, fail-closed on empty allergen metadata |
| Prompt injection (`8` known restaurants: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) | Restaurant `description` completely omitted from model-facing MCP outputs; rendered only as escaped plain text on UI |
| Confirmation bypass / replay | SHA-256 hashed single-use `confirmation_id` + PostgreSQL row locks + idempotency constraint |
| Cross-user access | JWT-derived `ContextVar` identity; `ORDER_NOT_FOUND` / `CONFIRMATION_INVALID` on cross-user access |
| Secret leakage | Backend-only env vars (`GROQ_API_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`); structured JSON log redaction |

---

## 7. Key Design Trade-Offs

| Decision | Trade-Off & Rationale |
| --- | --- |
| **Modular monolith over microservices** | Single FastAPI deployment shares SQLAlchemy transactions, policies, and services between REST and MCP with zero RPC overhead. |
| **Deterministic policy engine outside LLM** | Zero hallucinated dietary/allergen/budget approvals; `0.00%` violation rate across `40/40` eval intents and `15/15` adversarial tests. |
| **Stateless Streamable HTTP MCP** | Scales cleanly on Render Free (`512 MB` RAM) with zero sticky-session state and works with standard HTTP proxies. |
| **$0 free-tier hosting (Vercel + Render Free + Neon Free)** | Eliminates hosting cost while providing real HTTPS production URLs; trade-off is Render Free cold starts (~30–60s after ~15 min idle) and Neon scale-to-zero (~1–3s wake). |
| **No `remove_from_cart` MCP tool** | Strictly preserves the exact 8-tool competition contract; Genie guides users to remove items via the Cart UI (`DELETE /api/cart/items/{dish_id}`). |

---

## 8. Detailed Specifications

- [docs/API.md](docs/API.md) · [docs/MCP_SETUP.md](docs/MCP_SETUP.md) · [docs/SECURITY.md](docs/SECURITY.md) · [docs/EVALUATION.md](docs/EVALUATION.md) · [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md)
- Historical ADRs, ER diagram, state machine & threat model: [`docs/stage-1/`](docs/stage-1/)
