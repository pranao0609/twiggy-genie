# Stage 10 Implementation Report — Remote MCP Server (M3)

**Date:** 2026-12-22
**Branch:** `main` (base commit `5887f2b feat: complete stage 9 order lifecycle and simulator`)
**SDK:** Official Python MCP SDK (`mcp==1.30.0`, pinned `mcp>=1.9.0,<2.0.0` in `backend/pyproject.toml`)
**Endpoint:** `/mcp` (Streamable HTTP, `stateless_http=True`, `json_response=True`, `streamable_http_path="/"`)

---

## 1. Files Created & Modified

| Status | File | Description |
| :--- | :--- | :--- |
| Modified | `backend/pyproject.toml` | Added `mcp>=1.9.0,<2.0.0`. |
| Modified | `backend/app/core/config.py` | Added `mcp_allowed_hosts` configuration with DNS-rebinding host allowlist. |
| Modified | `backend/app/main.py` | Added FastAPI `lifespan` entering `mcp.session_manager.run()` and mounted auth-wrapped MCP app at `/mcp`. |
| Created | `backend/app/mcp/__init__.py` | Package marker. |
| Created | `backend/app/mcp/context.py` | Request-scoped `ContextVar` holding `user_id`, `trace_id`, and `session_factory`. |
| Created | `backend/app/mcp/logging.py` | Structured tool execution logger (never logs JWTs or tokens). |
| Created | `backend/app/mcp/errors.py` | Safe `McpErrorPayload` mapper from `AppError` and unexpected errors. |
| Created | `backend/app/mcp/schemas.py` | Strict Pydantic v2 output/input models (`extra="forbid"`, no `user_id`, no `acknowledge_uncertain_allergen`, no restaurant `description`). |
| Created | `backend/app/mcp/auth.py` | `BearerAuthMcpMiddleware` reusing `app.auth.dependencies.authenticate_bearer_token`. |
| Created | `backend/app/mcp/server.py` | `FastMCP` server registering **exactly 8 tools** delegating strictly to existing services. |
| Created | `backend/tests/test_stage10_mcp.py` | Real official MCP SDK client tests over Streamable HTTP. |
| Created | `docs/stage-10/STAGE_10_IMPLEMENTATION_REPORT.md` | This report. |
| Created | `docs/stage-10/MCP_AUTHENTICATION.md` | Authentication and client connection guide. |
| Created | `docs/stage-10/MCP_TOOL_REFERENCE.md` | Complete 8-tool reference. |

---

## 2. Exact Eight Registered Tools

1. `search_restaurants` → `catalogue_service.list_restaurants`
2. `get_menu` → `catalogue_service.get_restaurant_menu`
3. `add_to_cart` → `cart_service.add_item_to_cart(..., allow_uncertain_ack=False)`
4. `view_cart` → `cart_service.get_cart`
5. `preview_order` → `order_service.preview_order`
6. `place_order` → `order_service.place_order`
7. `track_order` → `order_service.get_order_detail`
8. `cancel_order` → `order_service.cancel_order`

No 9th tool is registered (`high_value_approval` remains strictly REST-only at `POST /api/orders/high-value-approval`).

---

## 3. Verification Summary (isolated `twiggy_genie_test`, PostgreSQL 17.7, port `5433`)

- `python -m compileall -q app alembic scripts tests` — exit `0`
- `python -m ruff check app scripts tests` — `All checks passed!`
- `python scripts/audit_dataset.py` — exit `0` (unchanged counts: 120 restaurants, 3,000 dishes, 40 intents, 9 closed, 875 empty `allergens`, 93 fish-named missing `fish` tag, 64 `Bhel Puri` missing `gluten` tag, 8 injected restaurant IDs)
- `python -m alembic heads` — `0004_revoked_tokens (head)`
- `python -m pytest -q` — **`172 passed, 1 warning in 40.00s`** (exit `0`; only pre-existing `StarletteDeprecationWarning` for `httpx`)
- `git diff --check` — exit `0`
- Verified via real official Python MCP SDK client (`ClientSession` + `streamable_http_client`) against mounted `/mcp`.
