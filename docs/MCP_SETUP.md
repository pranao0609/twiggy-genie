# Twiggy Genie — Remote MCP Server Setup Guide

## 1. Endpoint & Transport
- **Local URL:** `http://127.0.0.1:8000/mcp/`
- **Production URL (LIVE & VERIFIED):** `https://twiggy-genie-a9sq.onrender.com/mcp/`
- **Trailing Slash Note:** Always include the trailing slash (`/mcp/`). `POST /mcp` without a trailing slash returns `307 Temporary Redirect` to `/mcp/`.
- **Transport:** Streamable HTTP (`stateless_http=True`, `json_response=True`)
- **SDK:** Official Python MCP SDK (`mcp`)
- **Authentication:** `Authorization: Bearer <JWT>` (no client-supplied `user_id` accepted; `additionalProperties: false` advertised and enforced at runtime)

## 2. Generate a Test Evaluation Token
```powershell
$body = '{"diet":"veg","allergens":[],"city":"Pune","budget":5000}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body $body
```
Store the returned token in an environment variable (never commit real tokens):
```powershell
$env:TWIGGY_MCP_TOKEN = "<PASTE_TOKEN_HERE>"
```

## 3. Exact Eight Registered MCP Tools
1. `search_restaurants` — Search available restaurants (untrusted `description` omitted from model-facing output).
2. `get_menu` — Retrieve menu for `R001`–`R120` with dietary/allergen safety status.
3. `add_to_cart` — Add dish `D0001`–`D3000` (quantity `1..50`).
4. `view_cart` — View active user-scoped cart, version, live pricing, and warnings.
5. `preview_order` — Compute authoritative total and generate single-use CSPRNG `confirmation_id`.
6. `place_order` — Place order with `confirmation_id`, `idempotency_key`, and REST-issued `high_value_approval_token` when total `> ₹2,000`.
7. `track_order` — Retrieve owned order snapshot and timeline (UUID).
8. `cancel_order` — Cancel owned order in `PLACED` or `ACCEPTED` status (UUID).

## 4. MCP Inspector Setup
```powershell
npx @modelcontextprotocol/inspector
```
- **Transport:** `Streamable HTTP`
- **URL:** `http://127.0.0.1:8000/mcp/` (or `https://<BACKEND_DOMAIN>/mcp/` once deployed)
- **Header:** `Authorization: Bearer <EVAL_TOKEN>`
- Click **Connect** → **Tools** → **List Tools** to verify exact 8 tools.

## 5. Cursor Configuration (`~/.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://<BACKEND_DOMAIN>/mcp/",
      "headers": {
        "Authorization": "Bearer ${env:TWIGGY_MCP_TOKEN}"
      }
    }
  }
}
```

## 6. Claude Desktop Remote Connector
Per official Claude documentation, **Custom Remote Connectors** support Streamable HTTP URLs with static Bearer tokens:
1. Open **Customize → Connectors → Add Custom Connector → Web/Custom**.
2. URL: `https://<BACKEND_DOMAIN>/mcp/`
3. Sign-in method: **API key** → paste token → send as **`Authorization: Bearer`**.

## 7. Security & Confirmation Rules
- Every order requires an unexpired single-use `confirmation_id` from `preview_order`.
- Orders strictly `> ₹2,000` require a separate human REST call to `POST /api/orders/high-value-approval` with `{ "confirmation_id": "...", "expected_total_inr": <TOTAL> }`.
- Reused, expired, or cross-user confirmations are rejected (`CONFIRMATION_ALREADY_USED` / `CONFIRMATION_INVALID`).
- No tokens, SQL, tracebacks, or untrusted restaurant prompt injections appear in MCP tool responses.
