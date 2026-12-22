# STAGE 1 SUMMARY — System Architecture & Engineering Design (Refined)

**Project:** Twiggy Genie  
**Role:** Staff AI Engineer + Principal Software Architect  
**Date:** December 22, 2026 (Deadline: **December 27, 2026** — 5 days remaining)  
**Status:** Stage 1 architecture **refined per security & architecture review** — **no Stage 2 code, migrations, or APIs implemented.**

---

## 1. Stage 1 Deliverables (`docs/stage-1/`)

1. [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) — 13 ADRs (added ADR-013 for delivery-city enforcement & profile vs turn budget precedence; refined ADR-006 for distinct high-value approval token & price-change handling; refined ADR-010 to exclude `description` from MCP model-facing outputs).
2. [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) — C4 Context & Container Mermaid diagrams, module boundaries, shared REST/MCP service layer, and updated order sequence diagram.
3. [DATA_MODEL.md](DATA_MODEL.md) — Normalized PostgreSQL schema (**16 tables** incl. `high_value_approvals`), composite same-user FK `(default_address_id, user_id) → addresses(id, user_id)`, unique idempotent `order_status_events (order_id, to_status)`, live price-change invalidation boundary, preserving `R001`–`R120` and `D0001`–`D3000`.
4. [ER_DIAGRAM.md](ER_DIAGRAM.md) — Updated Mermaid ER diagram cross-checked 1:1 with `DATA_MODEL.md` (explicit `ORDER_CONFIRMATIONS.restaurant_id FK`, `HIGH_VALUE_APPROVALS`, composite `ADDRESSES` FK).
5. [REST_API_CONTRACT.md](REST_API_CONTRACT.md) — Complete REST endpoints incl. exact `POST /api/eval/token` and non-MCP `POST /api/orders/high-value-approval`, `409 PRICE_CHANGED`, `409 CITY_MISMATCH`, and description UI-only separation.
6. [MCP_TOOL_CONTRACTS.md](MCP_TOOL_CONTRACTS.md) — Complete typed **Pydantic v2** input & output models for **exactly 8 tools** (zero generic `object` placeholders, zero `description` field exposed to LLM).
7. [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md) — LangGraph `StateGraph` using distinct `high_value_approval_token` (never LLM-minted) and updated prompt-injection exclusion contract.
8. [ORDER_STATE_MACHINE.md](ORDER_STATE_MACHINE.md) — Normal + distinct high-value confirmation sequences (`C-HV-01`: `R004`/`D0076` × 10 = `₹3,430`), price-change invalidation protocol, and multi-worker safe `FOR UPDATE SKIP LOCKED` simulator with atomic/idempotent events & crash recovery.
9. [THREAT_MODEL.md](THREAT_MODEL.md) — 11 formal threats (`T-01`–`T-11`) + **8 independent prompt-injection regression tests** (`PI-R007`..`PI-R118`).
10. [ETA_AND_SEARCH_DESIGN.md](ETA_AND_SEARCH_DESIGN.md) — Haversine + road factor (`1.30`) + speed (`22 km/h`) + `5 min` floor, exact dataset-derived city centroids, delivery-city enforcement, and profile default vs explicit turn budget precedence.
11. [DEPLOYMENT_ARCHITECTURE.md](DEPLOYMENT_ARCHITECTURE.md) — Next.js + FastAPI (`/api/*` + `/mcp`) + managed PostgreSQL topology, HTTPS/CORS/secrets, redacted logs, `/health` & `/ready`, and M6 metric capture.
12. [STAGE_1_SUMMARY.md](STAGE_1_SUMMARY.md) — This document.

---

## 2. Review Refinements Applied

1. **High-value approval:** Replaced caller-controlled `high_value_confirmed` boolean with a distinct, single-use, server-verifiable `high_value_approvals` record & CSPRNG token (`POST /api/orders/high-value-approval`, **not** an MCP tool), bound to `user_id`, `confirmation_id`, `cart_version`, `approved_total_inr`, and `expires_at`.
2. **Prompt injection:** Completely removed `description_untrusted` from model-facing MCP `search_restaurants` and `get_menu` outputs (REST UI-only escaped plain text). Added 8 independent regression tests (`PI-R007`..`PI-R118`).
3. **MCP schemas:** Replaced all generic `object` placeholders with complete typed Pydantic v2 input/output models (`ConfigDict(extra="forbid")`), preserving **exact 8 tools**.
4. **ER diagram & ownership:** Added explicit `ORDER_CONFIRMATIONS.restaurant_id FK`, `HIGH_VALUE_APPROVALS` entity, and composite same-user FK `(default_address_id, user_id) → addresses(id, user_id)`.
5. **Order simulator:** Defined multi-worker safe `FOR UPDATE SKIP LOCKED` locking, atomic `UPDATE` + `INSERT ... ON CONFLICT DO NOTHING` with `UNIQUE (order_id, to_status)`, crash recovery, and duplicate-worker behavior.
6. **Cart & pricing:** Defined live price recomputation on `preview_order` and `place_order`; any drift aborts with `409 PRICE_CHANGED`, invalidates old confirmation/approval, syncs snapshot, bumps `carts.version`, and requires fresh preview + explicit approval.
7. **City & budget:** Enforced `restaurant.city == active_delivery_city` (`409 CITY_MISMATCH`) during cart/preview/checkout and distinguished soft `profile.budget_inr` from hard explicit turn `max_price_inr`.

---

## 3. Remaining Implementation Decisions (For Stage 2+)

1. **Exact LLM model & pricing table** for M6 `cost` metric calculation.
2. **Hosting provider selection** (Render / Railway / Fly.io for FastAPI + `/mcp`; Neon / Supabase / Railway PG for PostgreSQL; Vercel for Next.js).
3. **Exact `DELIVERY_FEE_INR`, `TAX_RATE_BPS`, and `SIM_STAGE_SECONDS` deployment defaults** (env-configurable; proposed `0`, `0`, and `20/30/30/30s`).
4. **Optional `ENFORCE_OPEN_HOURS_CLOCK` toggle** (default `false` so static `is_open` governs deterministic automated grading).

---

## 4. Stage 1 Acceptance Status

- [x] All 12 Stage 1 design documents updated and cross-checked
- [x] Zero leftover `high_value_confirmed` boolean auth or `description_untrusted` MCP exposure
- [x] Exact 8 MCP tools with complete Pydantic v2 schemas
- [x] Zero application code, migrations, APIs, or dataset modifications performed
- [ ] **Final Engineering Review Approval to Begin Stage 2**
