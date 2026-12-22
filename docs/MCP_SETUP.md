# Twiggy Genie — External MCP Client Setup Guide (`/mcp`)

## 1. Architecture Overview
- **Endpoint:** `/mcp` (or `/mcp/`), mounted inside FastAPI with `lifespan` managing `mcp.session_manager.run()`.
- **Transport:** Streamable HTTP (`stateless_http=True`, `json_response=True`).
- **SDK:** Official Python MCP SDK (`mcp==1.30.0`, `StrictFastMCP`).
- **Auth:** `Authorization: Bearer <JWT>` validated by `app.auth.dependencies.authenticate_bearer_token(token, db)`.
- **Contract:** Exact 8 tools, `additionalProperties: false` advertised **and** enforced at runtime.

## 2. Local Prerequisites
- Python 3.11+ with `backend/.venv` installed.
- PostgreSQL 17 running with seeded `twiggy_genie` database (and isolated `twiggy_genie_test` for pytest).
- Node.js / `npx` (for MCP Inspector).

## 3. Starting the Local Backend
```powershell
cd D:\twiggy-genie\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 4. Generating a Test Evaluation Token
```powershell
$body = '{"diet":"veg","allergens":[],"city":"Pune","budget":5000}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body $body
```
Store the returned token in an environment variable (never commit it):
```powershell
$env:TWIGGY_MCP_TOKEN = "<PASTE_TOKEN_HERE>"
```

## 5. MCP Inspector Setup & Authentication
```powershell
npx @modelcontextprotocol/inspector
```
- **Transport Type:** `Streamable HTTP`
- **URL:** `http://127.0.0.1:8000/mcp/`
- **Header:** `Authorization: Bearer <YOUR_EVALUATION_TOKEN>`
- Click **Connect**, then **List Tools** to verify all 8 tools appear.

## 6. Cursor Integration
Add to `~/.cursor/mcp.json` (never commit real tokens):
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": {
        "Authorization": "Bearer ${env:TWIGGY_MCP_TOKEN}"
      }
    }
  }
}
```
Windows persistent environment variable:
```powershell
setx TWIGGY_MCP_TOKEN "<PASTE_TOKEN_HERE>"
```
Reload Cursor, enable `twiggy-genie` in MCP Settings, and inspect the MCP output log for tool discovery.

## 7. Claude Desktop Compatibility
Per official Claude documentation, Claude **Custom Remote Connectors** support Streamable HTTP URLs with static Bearer tokens:
1. Open **Customize → Connectors → Add Custom Connector → Web/Custom**.
2. Enter your **HTTPS** remote URL (`https://YOUR_DEPLOYED_HOST/mcp/`).
3. Under **Sign-in method**, choose **API key**.
4. Paste your token and select **Send as: `Authorization: Bearer`**.

Note: `claude_desktop_config.json` is for local `stdio` servers, not remote Streamable HTTP connectors.

## 8. Remote Endpoint Setup Checklist
No public deployment URL is currently configured in this repository. Before testing remotely:
1. Deploy FastAPI over **HTTPS** with valid TLS certificate.
2. Set `MCP_ALLOWED_HOSTS=your-domain.example.com` and `ALLOWED_ORIGINS=https://your-frontend.example.com`.
3. Verify unauthenticated `POST https://your-domain.example.com/mcp/` returns `401`.
4. Generate a fresh evaluation token via `POST /api/eval/token` and connect via MCP Inspector or Cursor.

## 9. The Eight Registered Tools
1. `search_restaurants` — Search available restaurants (omits untrusted `description`).
2. `get_menu` — Retrieve menu for `R001`–`R120` (omits untrusted `description`).
3. `add_to_cart` — Add dish `D0001`–`D3000` (qty `1..50`, `allow_uncertain_ack=False`).
4. `view_cart` — View active cart, live pricing, version, and warnings.
5. `preview_order` — Generate single-use CSPRNG `confirmation_id`.
6. `place_order` — Place order with `confirmation_id`, `idempotency_key`, and REST-issued `high_value_approval_token` when total `> ₹2,000`.
7. `track_order` — Retrieve owned order snapshot and timeline (UUID).
8. `cancel_order` — Cancel owned order in `PLACED` or `ACCEPTED` status (UUID).

## 10. Order Preview, Confirmation & High-Value Workflow
- `place_order` always requires an unexpired single-use `confirmation_id` from `preview_order`.
- Orders strictly `> ₹2,000` (e.g., `R004`/`D0076` × 10 = ₹3,430) require a separate human REST call to `POST /api/orders/high-value-approval` with `{ "confirmation_id": "...", "expected_total_inr": 3430 }`.
- Pass the returned `high_value_approval_token` to MCP `place_order`.

## 11. Token Expiration, Rotation & Troubleshooting
- Access tokens expire per `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (default 24h) and can be revoked via `POST /api/auth/logout`.
- To rotate, generate a fresh token via `/api/eval/token` or `/api/auth/login`, update `TWIGGY_MCP_TOKEN`, and restart/reconnect your client.
- **401 Unauthorized:** Missing/expired/revoked Bearer token or inactive user.
- **403 / 421 Host rejected:** Ensure `MCP_ALLOWED_HOSTS` includes your host header.
- **INVALID_INPUT:** Check exact parameter names (`additionalProperties: false`), UUID format, and non-blank `idempotency_key`.

## 12. Security & Isolation Guarantees
- No `user_id` argument accepted on any tool.
- User identity derived strictly from validated Bearer JWT inside a request-scoped `ContextVar`.
- Zero cross-user access to carts, orders, or confirmations.
- Zero prompt-injection restaurant descriptions exposed via MCP.
- Zero secrets, tokens, SQL, or tracebacks emitted in tool errors or logs.
