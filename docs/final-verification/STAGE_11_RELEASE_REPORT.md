# Stage 11 Release Report — MCP Verification, Deployment & External Clients

**Date:** 2026-12-24
**Repository:** `D:\twiggy-genie`
**Branch:** `main` (uncommitted working tree on top of `002775f`)
**MCP Endpoint (Local):** `http://127.0.0.1:8000/mcp` (Streamable HTTP + Bearer JWT)
**Public HTTPS MCP Endpoint:** **Not yet deployed (`BLOCKED`)**

---

## 1. Executive Status Summary

| Release Area | Status | Notes |
| --- | --- | --- |
| **MCP Server & Exact 8 Tools** | **PASS** | Exact 8 tools registered, `additionalProperties: false` advertised & enforced at runtime. |
| **External Auth, Isolation & Safety (Local MCP SDK Client)** | **PASS** | `253/253` backend tests passing including full Stage 10/11 auth, isolation, confirmation, high-value approval, and prompt-injection tests. |
| **MCP Inspector GUI (screenshots)** | **BLOCKED** | Official MCP Inspector Web (`npx -y @modelcontextprotocol/inspector`) launched cleanly on `http://127.0.0.1:6274`, but Chrome remote debugging (`DevToolsActivePort`) was unavailable when attaching the browser subagent. Zero GUI screenshots fabricated. |
| **Live Local `/mcp/` Streamable HTTP (Python MCP SDK)** | **PASS** | Verified directly against running `http://127.0.0.1:8000/mcp/`: `POST /mcp` → `307` redirect to `/mcp/`, missing/invalid Bearer → `401`, exact 8 tools, full User A workflow (`R017`/`D0401`, ₹343), invalid confirmation rejected, reused confirmation rejected (`CONFIRMATION_ALREADY_USED`), User B isolation (`0` cart items, `ORDER_NOT_FOUND`, `CONFIRMATION_INVALID`). |
| **Public HTTPS `/mcp` Deployment** | **BLOCKED** | No hosting provider, deployment config, cloud CLI (only `docker.exe`), or production PostgreSQL/credentials configured. |
| **Cursor Live Integration** | **BLOCKED** | Cursor desktop app is not installed on this machine; public HTTPS `/mcp` endpoint not deployed. |
| **Claude Desktop Live Integration** | **BLOCKED** | Claude Desktop is not installed on this machine; remote connector requires public HTTPS `/mcp`. |

---

## 2. Phase A — Environment & Release State Audit

- **Git:** `main`, HEAD `002775f` (`feat: implement stage 15 preference memory`), with uncommitted Stage 16/17/18 and final frontend verification changes preserved intact.
- **Deployment files present:** None (`Dockerfile`, `render.yaml`, `railway.toml`, `fly.toml`, `Procfile`, and deploy GitHub workflows are absent).
- **CLIs installed:** `docker.exe` only. Absent: `railway`, `fly`, `flyctl`, `render`, `vercel`, `gcloud`, `az`, `aws`, `heroku`, `cloudflared`, `ngrok`.
- **Desktop clients installed:**
  - Cursor (`%LOCALAPPDATA%\Programs\cursor\Cursor.exe`): **Not installed**
  - Claude Desktop (`%LOCALAPPDATA%\AnthropicClaude`): **Not installed**
- **Backend startup command:** `uvicorn app.main:app --host 0.0.0.0 --port <PORT>`
- **Health endpoint:** `GET /health` → `200 {"status": "ok"}`
- **Database migrations:** Alembic head is **`0005_extend_user_preferences (head)`**
- **MCP contract:** Exactly 8 tools:
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`

---

## 3. Verification Results (Isolated `twiggy_genie_test`, PG17 port `5433`)

| Check | Exact Command | Result |
| --- | --- | --- |
| Exact 8 MCP tools | `python -c "from app.mcp.server import EXACT_MCP_TOOL_NAMES, create_mcp_server; ..."` | **PASS** — `COUNT: 8` |
| Full backend suite | `pytest -q` | **PASS** — **`253 passed, 1 warning in 71.13s`** |
| Ruff lint | `ruff check app tests` | **PASS** — `All checks passed!` (exit 0) |
| Bytecode compile | `python -m compileall -q app tests` | **PASS** (exit 0) |
| Dataset audit | `python scripts/audit_dataset.py` | **PASS** — `120` restaurants, `3,000` dishes, `40` intents, `0` orphans |
| Alembic heads | `alembic heads` | **PASS** — `0005_extend_user_preferences (head)` |
| Whitespace/diff check | `git diff --check` | **PASS** (exit 0) |

The single warning is the pre-existing `LangChainPendingDeprecationWarning` from `langgraph.checkpoint.base` (`allowed_objects`).

---

## 3b. Live Local `/mcp/` Streamable HTTP Results (Running Uvicorn + `twiggy_genie_test`)

| Probe / Tool Call | Expected | Actual | Status |
| --- | --- | --- | --- |
| `POST /mcp` (no trailing slash) | Redirect to `/mcp/` | `307 Temporary Redirect` → `http://127.0.0.1:8000/mcp/` | **PASS** |
| `POST /mcp/` (missing Bearer) | `401` | `401` | **PASS** |
| `POST /mcp/` (invalid Bearer) | `401` | `401` | **PASS** |
| `tools/list` | Exact 8 tools | `COUNT: 8` — `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` | **PASS** |
| `search_restaurants` (`Pune`, `only_open: true`) | Open Pune restaurants | Returned `R017` | **PASS** |
| `get_menu` (`R017`) | Safe dish list | Returned safe dish `D0401` | **PASS** |
| `add_to_cart` (`D0401`, qty 1) + `view_cart` | 1 item, ₹343 | `isError=False`, 1 item, ₹343 | **PASS** |
| `preview_order` | CSPRNG `confirmation_id` | 43-char `confirmation_id`, ₹343 | **PASS** |
| `place_order` (invalid confirmation) | Rejected | `isError=True` (validation error) | **PASS** |
| `place_order` (valid confirmation) | `PLACED` | `status: PLACED` | **PASS** |
| `place_order` (reused confirmation) | Rejected | `isError=True` (`CONFIRMATION_ALREADY_USED`) | **PASS** |
| `track_order` (User A) | `PLACED` | `status: PLACED` | **PASS** |
| `cancel_order` (User A) | `CANCELLED` | `status: CANCELLED` | **PASS** |
| User B `view_cart` | Empty | `0` items | **PASS** |
| User B `track_order` (User A's order) | Rejected | `isError=True` (`ORDER_NOT_FOUND`) | **PASS** |
| User B `place_order` (User A's confirmation) | Rejected | `isError=True` (`CONFIRMATION_INVALID`) | **PASS** |

---

## 4. Evidence Folders

- `docs/final-verification/mcp-inspector/` — Created; awaiting interactive GUI screenshots.
- `docs/final-verification/cursor/` — Created; awaiting Cursor installation & live screenshots.
- `docs/final-verification/claude-desktop/` — Created; awaiting Claude Desktop installation, HTTPS URL & live screenshots.
- `docs/final-verification/frontend/` — Contains 6 live browser QA screenshots from the frontend verification pass.

Existing setup guide with exact redacted configurations for MCP Inspector, Cursor (`~/.cursor/mcp.json`), and Claude Desktop (Custom Remote Connector): [`docs/stage-11/MCP_SETUP.md`](file:///d:/twiggy-genie/docs/stage-11/MCP_SETUP.md).

---

## 5. Minimum Next Actions Required From You

1. **Choose a hosting provider for Public HTTPS `/mcp`:** e.g., **Render**, **Railway**, or **Fly.io** (with managed PostgreSQL 17 and HTTPS TLS). Configure secrets (`DATABASE_URL`, `JWT_SECRET_KEY`, `GROQ_API_KEY`, `MCP_ALLOWED_HOSTS`, `ALLOWED_ORIGINS`) in the provider's secret manager (never paste secrets in chat).
2. **MCP Inspector GUI (ready to run locally right now):**
   - Start backend locally + PostgreSQL, run:
     ```powershell
     $env:PATH = "C:\Users\prana\AppData\Local\nvm\v22.22.2;" + $env:PATH
     npx @modelcontextprotocol/inspector
     ```
   - Connect via **Streamable HTTP** to `http://127.0.0.1:8000/mcp/` with header `Authorization: Bearer <EVAL_TOKEN>`, verify 8 tools, auth failures, confirmation security, and save screenshots to `docs/final-verification/mcp-inspector/`.
3. **Install Cursor** and configure `~/.cursor/mcp.json` using the redacted template in [`MCP_SETUP.md`](file:///d:/twiggy-genie/docs/stage-11/MCP_SETUP.md), pointing to your deployed `https://<DOMAIN>/mcp/` endpoint.
4. **Install Claude Desktop** and add a **Custom Remote Connector** (Streamable HTTP, `Authorization: Bearer`) pointing to `https://<DOMAIN>/mcp/`.

---

## 6. Integrity & Safety Confirmation

- **No backend code, MCP contracts, `.env` files, or secrets** were modified or exposed.
- **No fabricated screenshots or PASS statuses** were recorded for unexecuted GUI/cloud/client steps.
- **No commits or pushes** were made.
