# Stage 20.2 — Zero-Cost Deployment Plan & Feasibility Audit ($0 Budget)

**Date:** 2026-12-24
**Repository:** `D:\twiggy-genie` (branch `main`, uncommitted working tree)
**Budget:** Strict **$0 / month** (zero paid subscriptions, zero live services created yet)
**Paid Config Preserved:** [`render.yaml`](file:///d:/twiggy-genie/render.yaml) (untouched)
**Zero-Cost Configs Created:** [`render.free.yaml`](file:///d:/twiggy-genie/render.free.yaml), [`frontend/vercel.json`](file:///d:/twiggy-genie/frontend/vercel.json)

---

## 1. Zero-Cost Target Architecture

```text
User / Evaluator / Cursor / Claude Desktop / MCP Inspector
        │                                     │
        ▼ (HTTPS)                             ▼ (HTTPS Streamable HTTP + Bearer JWT)
Vercel Hobby (Next.js 15.5.31) ───────► Render Free (FastAPI Docker + /mcp/)
                                              │                  │
                                              ▼ (TLS/SSL)        ▼ (HTTPS, backend-only)
                                      Neon Free (PG 17)      Groq API (free tier)
```

- **Zero secrets in frontend:** `GROQ_API_KEY`, `DATABASE_URL`, and `JWT_SECRET_KEY` exist exclusively on Render Free.
- **Exact 8 MCP tools preserved** at `https://<RENDER_HOST>/mcp/`.

---

## 2. Phase 20.2 — Free-Tier Feasibility & Limits Audit

| Platform | Service | Key Free-Tier Limits (Disclosed Honestly) | Compatibility with Twiggy Genie |
| --- | --- | --- | --- |
| **Vercel Hobby** | Next.js `15.5.31` frontend | Personal/non-commercial use; generous static/edge CDN; serverless function timeouts; no paid teams. | **COMPATIBLE** — All 14 routes build cleanly via `npm run build`. |
| **Render Free** | FastAPI Docker backend + `/mcp/` | `512 MB` RAM, shared `0.1` CPU; **spins down after ~15 min idle** (**30–60s cold start**); `750` free instance-hours/month; no `preDeployCommand` or persistent local disk. | **COMPATIBLE** — Stateless FastAPI + `/mcp/` (`stateless_http=True`, `json_response=True`) fits easily in `512 MB`; run migrations/seed manually via one-off command or local connection to Neon. **Not 24/7 no-sleep uptime.** |
| **Neon Free** | PostgreSQL 17 serverless | `0.5 GB` storage per project; scales compute to zero when idle (~1–3s wake latency); limited compute hours/month; pooled + direct endpoints; limited point-in-time history. | **COMPATIBLE** — Our full dataset (`120` restaurants, `3,000` dishes) + tables is well under `50 MB`. Requires **`sslmode=require`** in `DATABASE_URL` and **direct (non-pooled) connection string** for Alembic migrations. |
| **Groq API (free tier)** | `openai/gpt-oss-120b` | Per-minute / daily request & token rate limits; subject to HTTP `429` throttling. | **COMPATIBLE** — Bounded retries + safe deterministic fallback already implemented and verified. |

> **Important Honesty Note:** Free-tier deployments experience cold starts (Render Free ~30–60s after idle; Neon Free ~1–3s). Evaluators hitting `/mcp/` or `/health` after idle periods should expect the first request to wake the backend. **Do not claim 24/7 zero-latency uptime.**

---

## 3. Phase 20.3 — Environment Variable Configuration (Placeholders Only)

### A. Vercel Hobby (`frontend`, Root Directory: `frontend`)
| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | `https://<RENDER_BACKEND_HOSTNAME>` (no trailing slash) |

*(Never add `GROQ_API_KEY`, `DATABASE_URL`, or `JWT_SECRET_KEY` to Vercel.)*

### B. Render Free (`backend`, Blueprint: [`render.free.yaml`](file:///d:/twiggy-genie/render.free.yaml))
| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `LOG_LEVEL` | `INFO` |
| `DATABASE_URL` | `postgresql+psycopg://<USER>:<PASS>@<NEON_HOST>/twiggy_genie?sslmode=require` |
| `JWT_SECRET_KEY` | Auto-generated (`generateValue: true`, ≥ 32 chars) |
| `GROQ_API_KEY` | Set in Render secret manager (never commit or paste in chat) |
| `LLM_PROVIDER` | `groq` |
| `LLM_MODEL` | `openai/gpt-oss-120b` |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
| `ALLOWED_ORIGINS` | `https://<VERCEL_DOMAIN>` (exact origin, no wildcard `*`) |
| `MCP_ALLOWED_HOSTS` | `<RENDER_BACKEND_HOSTNAME>` |

---

## 4. Phase 20.4 — Safe Neon Migration & Idempotent Dataset Seeding

Because Render Free does not support paid `preDeployCommand`, run migrations & seeding **once from your local machine** pointing strictly at the **new Neon direct (non-pooled) URL** — **never** overwrite your local database:

```powershell
cd D:\twiggy-genie\backend
$env:DATABASE_URL = "postgresql+psycopg://<USER>:<PASS>@<NEON_DIRECT_HOST>/twiggy_genie?sslmode=require"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe scripts\seed_dataset.py
.\.venv\Scripts\python.exe scripts\audit_dataset.py
Remove-Item Env:DATABASE_URL
```

Verify exact counts:
- **Alembic head:** `0005_extend_user_preferences (head)`
- **Dataset:** `120` restaurants, `3,000` dishes, `40` intents, `0` orphans, idempotent on re-run.

---

## 5. Phase 20.5 — Production Compatibility Checklist

| Check | Local Verified Status | Public Live Status |
| --- | --- | --- |
| `backend/Dockerfile` non-root + `uvicorn --proxy-headers` | **READY** | Pending deploy |
| `CORS` (`ALLOWED_ORIGINS`) & `MCP_ALLOWED_HOSTS` | **READY** (configurable via env) | Pending deploy |
| HTTPS & `/mcp/` trailing-slash (`POST /mcp` → `307` → `/mcp/`) | **PASS** locally | Pending deploy |
| Exact 8 MCP tools + Bearer auth + isolation + confirmation + HV `> ₹2,000` | **PASS** locally (`256/256` pytest, `40/40` eval, `15/15` adversarial) | Pending deploy |
| Frontend `next@15.5.31` build & live browser-to-Groq (`7/7` correlated) | **PASS** locally (`38/38` screenshots) | Pending deploy |

---

## 6. Exact Manual Provisioning Steps (After Your Approval)

1. **Authorize Git push** of the verified Stages 16–20.2 changes to your public GitHub repo (`https://github.com/pranao0609/twiggy-genie.git`).
2. **Neon Free:** Create a free PostgreSQL 17 project (`twiggy-genie`), copy the direct connection URL (with `sslmode=require`), run §4 migration & seed commands above.
3. **Render Free:** Create a new **Web Service** (Free plan, Docker runtime, root directory `backend`, Dockerfile `./Dockerfile`), set the env vars from §3B, and deploy. Wait for `GET https://<RENDER_HOST>/health` → `200 {"status":"ok"}`.
4. **Vercel Hobby:** Import the same GitHub repo with Root Directory `frontend` (uses [`frontend/vercel.json`](file:///d:/twiggy-genie/frontend/vercel.json)), set `NEXT_PUBLIC_API_URL=https://<RENDER_HOST>`, and deploy.
5. **Update Render CORS & MCP Host:** Set `ALLOWED_ORIGINS=https://<VERCEL_DOMAIN>` and `MCP_ALLOWED_HOSTS=<RENDER_HOST>` on Render Free and redeploy once.
6. **Live Verification:** Test HTTPS `/health`, incognito frontend, `/api/eval/token`, and `https://<RENDER_HOST>/mcp/` with MCP Inspector / Cursor / Claude Desktop.

## 7. Integrity & Restrictions Confirmed
- **Budget:** `$0` — zero paid resources created.
- **No commits, pushes, live deployments, or form submissions performed.**
- **Existing paid [`render.yaml`](file:///d:/twiggy-genie/render.yaml) preserved intact.**
- **Zero credentials exposed or invented URLs claimed.**
