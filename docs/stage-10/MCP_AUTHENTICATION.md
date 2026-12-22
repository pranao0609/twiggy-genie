# MCP Authentication Guide — Twiggy Genie (`/mcp`)

## 1. Obtaining a Bearer Token

For automated evaluation or testing, call:

```http
POST /api/eval/token
Content-Type: application/json

{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Hyderabad",
  "budget": 5000
}
```

Response:

```json
{
  "token": "<jwt-access-token>"
}
```

Interactive users obtain the same HS256 JWT via `POST /api/auth/signup` or `POST /api/auth/login`.

## 2. Authenticating to `/mcp`

Every HTTP request to `/mcp` (or `/mcp/`) must include:

```http
Authorization: Bearer <jwt-access-token>
```

`BearerAuthMcpMiddleware` validates the token using the exact same `app.auth.dependencies.authenticate_bearer_token(token, db)` function used by REST routes:

- Missing, non-Bearer, malformed, invalid-signature, expired, revoked (`revoked_tokens`), and inactive-user tokens are rejected with HTTP `401 Unauthorized`.
- No `user_id` parameter is accepted by any MCP tool.

## 3. Per-User Execution Context

- Each authenticated HTTP request sets a request-scoped `ContextVar` (`McpRequestContext`: `user_id`, `trace_id`, `session_factory`) and resets it unconditionally in `finally`.
- `stateless_http=True` ensures zero shared session state across users.
- Each tool call opens a fresh scoped DB session, loads the active `User`, delegates to the existing commerce service, and closes the session.

## 4. Connecting with the Official Python MCP SDK

```python
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def connect(base_url: str, token: str):
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=True,
    ) as http_client:
        async with streamable_http_client(
            url=f"{base_url}/mcp/",
            http_client=http_client,
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                return [t.name for t in tools.tools]
```
