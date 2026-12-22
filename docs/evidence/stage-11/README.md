# Stage 11 Evidence Directory — Manual MCP Inspector Screenshots

No automated GUI screenshots were fabricated because `npx` / MCP Inspector GUI, Cursor, and Claude Desktop are not installed in this execution environment.

When running manually on a machine with Node.js, capture and save these redacted screenshots here (never show full Bearer JWTs or confirmation tokens):

1. `01_inspector_connected.png` — Successful Streamable HTTP connection to `/mcp`
2. `02_tools_list_eight.png` — All eight tools discovered (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`)
3. `03_search_restaurants.png` — Successful `search_restaurants` call
4. `04_get_menu.png` — Successful `get_menu` call (no restaurant `description` field)
5. `05_cart_operations.png` — Successful `add_to_cart` + `view_cart`
6. `06_preview_order.png` — Successful `preview_order` (redact `confirmation_id`)
7. `07_place_order.png` — Successful `place_order`
8. `08_track_order.png` — Successful `track_order` timeline
9. `09_auth_rejection.png` — HTTP `401` when `Authorization` header is missing/invalid
