# Stage 11 Release Checklist — Twiggy Genie MCP

**Date:** 2026-12-24
**Branch:** `main` (uncommitted working tree on top of `002775f`)
**Status Legend:** `PASS` (verified with real evidence) | `FAIL` | `BLOCKED` (external account/app/host missing) | `NOT TESTED`

---

## 1. Core MCP Server & Local Independent Verification

| # | Check | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Exact 8 MCP tools exposed (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) | **PASS** | Python runtime check `COUNT: 8` + `test_stage10_mcp.py` + `test_stage11_external_mcp.py` |
| 2 | Streamable HTTP transport at `/mcp` | **PASS** | Verified in `app/main.py` & Stage 10/11 official MCP SDK client tests |
| 3 | Per-user Bearer JWT authentication (`missing` / `malformed` / `invalid` / `expired` / `revoked` → `401`) | **PASS** | `BearerAuthMcpMiddleware` + Stage 11 auth matrix tests (`253 passed`) |
| 4 | No client-supplied `user_id` accepted; `additionalProperties: false` enforced at runtime | **PASS** | `app/mcp/schemas.py` + `test_stage10_mcp.py` |
| 5 | All 8 tools executed end-to-end via independent official Python MCP SDK client | **PASS** | `backend/tests/test_stage11_external_mcp.py` |
| 6 | Cross-user isolation (cart, orders, confirmations) | **PASS** | `backend/tests/test_stage11_external_mcp.py` |
| 7 | Confirmation security (missing, invalid, expired, cross-user, reused, price drift) | **PASS** | `backend/tests/test_stage11_external_mcp.py` + `test_stage9_orders.py` |
| 8 | High-value approval (`> ₹2,000` requires separate REST-issued token) | **PASS** | `backend/tests/test_stage11_external_mcp.py` |
| 9 | Closed restaurants, diet/allergen/budget guardrails, prompt-injection stripping | **PASS** | `253/253` backend suite + dataset audit (`9` closed, `8` injected restaurants) |
| 10 | Zero token leakage in logs or tool outputs | **PASS** | `app/mcp/logging.py` + Stage 11 tests |

---

## 2. Backend Quality & Regression Checks

| # | Check | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Complete backend pytest suite | **PASS** | **`253 passed, 1 warning in 71.13s`** (`twiggy_genie_test`, PG17 port `5433`) |
| 2 | Ruff lint (`ruff check app tests`) | **PASS** | `All checks passed!` (exit 0) |
| 3 | Bytecode compile (`python -m compileall -q app tests`) | **PASS** | exit 0 |
| 4 | Dataset audit (`python scripts/audit_dataset.py`) | **PASS** | `120` restaurants, `3,000` dishes, `40` intents, `0` orphans |
| 5 | Alembic head (`alembic heads`) | **PASS** | `0005_extend_user_preferences (head)` |
| 6 | Diff whitespace check (`git diff --check`) | **PASS** | exit 0 |
| 7 | No secrets or `.env` added/modified | **PASS** | Verified in `git status --short` |

---

## 3. External Release Tasks

| # | Task | Status | Blocker / Missing Dependency |
| --- | --- | --- | --- |
| 1 | **MCP Inspector GUI verification** (`docs/final-verification/mcp-inspector/`) | **BLOCKED** | Official MCP Inspector Web booted cleanly on `http://127.0.0.1:6274`, and live local `/mcp/` Streamable HTTP + Bearer auth + all 8 tools + confirmation/reuse/cross-user isolation **PASSED** via official Python MCP SDK against the running server. Interactive GUI screenshots are **BLOCKED** because Chrome remote debugging (`DevToolsActivePort`) was unavailable when the browser subagent attempted to attach. |
| 2 | **Public HTTPS `/mcp` deployment** | **BLOCKED** | No hosting provider configured in repo (no `Dockerfile`, `render.yaml`, `railway.toml`, `fly.toml`, or CI deploy workflow), no cloud CLI installed (only `docker.exe`), and no production PostgreSQL/domain/credentials exist. |
| 3 | **Live Cursor integration** (`docs/final-verification/cursor/`) | **BLOCKED** | Cursor desktop app is **not installed** on this machine (`%LOCALAPPDATA%\Programs\cursor\Cursor.exe`: absent; `%APPDATA%\Cursor\User`: absent), and public HTTPS `/mcp` endpoint is not yet deployed. |
| 4 | **Live Claude Desktop integration** (`docs/final-verification/claude-desktop/`) | **BLOCKED** | Claude Desktop is **not installed** on this machine (`%LOCALAPPDATA%\AnthropicClaude`: absent; `%APPDATA%\Claude`: absent), and Claude Custom Remote Connectors require a **public HTTPS** `/mcp` URL. |
| 5 | **Unified external verification against public HTTPS `/mcp`** | **BLOCKED** | Depends on public HTTPS deployment above. All equivalent checks already **PASS** locally via the official Python MCP SDK client against `twiggy_genie_test`. |
