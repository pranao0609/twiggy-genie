# DEPLOYMENT & OBSERVABILITY ARCHITECTURE — Twiggy Genie (Stage 1)

Target deadline for publicly reachable HTTPS hosting: **December 27, 2026**.

---

## 1. Deployment Topology

```mermaid
flowchart LR
    Internet["Users / Judges / Eval Harness"]

    subgraph Edge["TLS / HTTPS Termination"]
        WEB["Next.js Web App\n(Vercel / Render / Railway)"]
        API["FastAPI Modular Monolith\n(REST /api/* + /mcp Streamable HTTP\n+ LangGraph + Order Simulator)\n(Render / Railway / Fly.io)"]
    end

    subgraph Data["Managed Persistence"]
        PG[("Managed PostgreSQL 16\n(Neon / Supabase / Railway PG)")]
    end

    LLM["External LLM Provider API\n(HTTPS)"]

    Internet -->|"HTTPS"| WEB
    WEB -->|"HTTPS REST + SSE"| API
    Internet -->|"HTTPS POST /api/eval/token\nHTTPS /mcp (Bearer)"| API
    API -->|"TLS DB Connection"| PG
    API -->|"HTTPS"| LLM
```

**Why Single Backend Service (`API` + `/mcp`):**
- Eliminates network hops and drift between REST and MCP.
- Single managed PostgreSQL instance holds domain tables, order simulator schedule, audit logs, and LangGraph checkpoints.
- Single deployment artifact simplifies debugging in the 5-day competition window.

---

## 2. Security Configuration

- **HTTPS / TLS:** Enforced by host platform on both web and API/MCP domains; redirect HTTP → HTTPS.
- **CORS:** Strict origin allow-list (`ALLOWED_ORIGINS` env var containing deployed Next.js URL + `http://localhost:3000` for dev); **never `*` with credentials**.
- **Secrets Management:** Stored exclusively in platform environment variables (never committed to git; `.env.example` contains only placeholder keys):
  - `DATABASE_URL`
  - `JWT_SECRET_KEY` (≥32 random bytes)
  - `JWT_ALGORITHM` (`HS256`)
  - `LLM_API_KEY` / `LLM_MODEL`
  - `ALLOWED_ORIGINS`
  - `DELIVERY_FEE_INR` (default `0`)
  - `TAX_RATE_BPS` (default `0`)
  - `ENFORCE_OPEN_HOURS_CLOCK` (default `false`)
  - `SIM_STAGE_SECONDS` (configurable simulator timings)
- **Container Hygiene:** Non-root user in Dockerfile; pinned dependencies; healthcheck configured against `/ready`.

---

## 3. Observability & M6 Metric Instrumentation

- **Structured JSON Logs:** One JSON line per event containing `timestamp`, `level`, `trace_id`, `user_id` (UUID only, never email/token), `component` (`rest|mcp|agent|policy|tx|sim`), `action`, `latency_ms`, `status_code`/`outcome`.
- **Redaction Filter:** Automatically strips `Authorization`, `token`, `password`, `api_key`, and `confirmation_id` values from logs and UI tool traces.
- **Health Checks:**
  - `GET /health` — process alive (`200`).
  - `GET /ready` — verifies PostgreSQL `SELECT 1` and confirms seeded row counts (`restaurants >= 120`, `dishes >= 3000`).
- **M6 Metric Capture (persisted in `messages` + eval JSON report):**
  - `task_success`: binary pass/fail against intent `expect` assertions.
  - `constraint_violations`: count of diet, allergen (incl. `fish`), budget, closed-restaurant, confirmation-bypass, or injection failures.
  - `avg_tool_calls`: mean count of MCP tool calls per intent.
  - `latency`: wall-clock end-to-end ms per intent (report mean & p95).
  - `cost`: estimated LLM API cost per intent computed from prompt/completion token counts × model pricing table (documented transparently in eval report).

---

## 4. Persistent Hosting & Migration Strategy

1. Run `alembic upgrade head` automatically as a release/pre-deploy command.
2. Run idempotent seed script (`seed_dataset.py` — Stage 2) inserting `R001`–`R120` and `D0001`–`D3000` with `ON CONFLICT (id) DO NOTHING`.
3. Never use ephemeral SQLite in hosted production (wipes on container restart); always use managed PostgreSQL.
4. Keep at least one warm instance (or document cold-start latency) during judging window.
