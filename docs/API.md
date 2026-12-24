# Twiggy Genie — REST API Reference

Base URL (local): `http://127.0.0.1:8000`
Authentication: `Authorization: Bearer <JWT>` (Argon2id password hashing, HS256 JWT with server-side revocation via `revoked_tokens`).

All error responses follow:
```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable safe description."
  }
}
```

## Health & Diagnostics
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | None | Liveness probe → `200 {"status": "ok"}` |
| `GET` | `/ready` | None | Readiness probe (verifies database connectivity) |

## Authentication & Evaluation Tokens
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/auth/signup` | None | Create user (`email`, `password`, `full_name`, `city`, `diet`, `allergens`, `budget_inr`) → `201` with `token` |
| `POST` | `/api/auth/login` | None | Authenticate user → `200` with `token` |
| `POST` | `/api/auth/logout` | Bearer | Revoke current JWT `jti` server-side → `200 {"status":"logged_out"}` |
| `POST` | `/api/eval/token` | None | Issue isolated evaluation user JWT (`diet`, `allergens`, `city`, `budget`) → `200 {"token":"..."}` |

## Profile, Addresses & Preferences
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/profile` | Bearer | Retrieve current user profile |
| `PATCH` | `/api/profile` | Bearer | Update `city`, `diet`, `allergens`, `budget_inr`, `default_address_id` |
| `GET` | `/api/profile/addresses` | Bearer | List saved addresses |
| `POST` | `/api/profile/addresses` | Bearer | Create address (`label`, `street_line`, `city`, `lat`, `lng`) |
| `DELETE` | `/api/profile/addresses/{address_id}` | Bearer | Delete owned address |
| `GET` | `/api/preferences` | Bearer | Retrieve preference memory summary & explicit preferences |
| `PATCH` | `/api/preferences` | Bearer | Update explicit spice/cuisine preferences |

## Restaurants & Menus
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/restaurants` | Optional Bearer | Filter by `query`, `city`, `cuisine`, `max_price_inr`, `min_rating`, `max_eta_minutes`, `only_open`, `sort_by`, `page`, `page_size` |
| `GET` | `/api/restaurants/{restaurant_id}` | Optional Bearer | Restaurant details |
| `GET` | `/api/restaurants/{restaurant_id}/availability` | Optional Bearer | Evaluate opening hours (`Asia/Kolkata`) |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Optional Bearer | Menu dishes with dietary/allergen safety status |
| `GET` | `/api/restaurants/{restaurant_id}/dishes/{dish_id}` | Optional Bearer | Single dish details |

## Cart, Preview, High-Value Approval & Orders
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/cart` | Bearer | Retrieve active server-priced cart |
| `POST` | `/api/cart/items` | Bearer | Add item (`dish_id`, `quantity`, optional `expected_version`) |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer | Update quantity (`0` removes item) |
| `DELETE` | `/api/cart/items/{dish_id}` | Bearer | Remove dish from cart |
| `DELETE` | `/api/cart` | Bearer | Clear cart |
| `POST` | `/api/orders/preview` | Bearer | Compute authoritative total and issue single-use `confirmation_id` |
| `POST` | `/api/orders/high-value-approval` | Bearer | Approve order `> ₹2,000` (`confirmation_id`, `expected_total_inr`) → single-use `high_value_approval_token` |
| `POST` | `/api/orders` | Bearer + `Idempotency-Key` header | Place order (`confirmation_id`, optional `high_value_approval_token`) → `201` |
| `GET` | `/api/orders` | Bearer | List authenticated user's orders |
| `GET` | `/api/orders/{order_id}` | Bearer | Retrieve owned order detail and timeline |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Cancel owned order in `PLACED` or `ACCEPTED` status |
| `GET` | `/api/orders/{order_id}/stream` | Bearer | Authenticated SSE stream of order status updates (`Last-Event-ID` replay supported) |

## Genie Agent
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/agent/chat` | Bearer | Execute one turn of the LangGraph Genie agent |
| `POST` | `/api/agent/chat/stream` | Bearer | Authenticated SSE stream of agent status, MCP tool calls, deltas, and completion |
| `GET` | `/api/agent/conversations` | Bearer | List user's conversations |
| `GET` | `/api/agent/conversations/{thread_id}` | Bearer | Retrieve conversation messages |

## Remote MCP Endpoint
- **URL:** `/mcp/` (note: `POST /mcp` without trailing slash returns `307 Temporary Redirect` to `/mcp/`)
- **Transport:** Streamable HTTP (`stateless_http=True`, `json_response=True`)
- **Auth:** `Authorization: Bearer <JWT>`
- See [`docs/MCP_SETUP.md`](MCP_SETUP.md) for all 8 tool definitions and client setup.
