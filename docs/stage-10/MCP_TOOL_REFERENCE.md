# MCP Tool Reference — Twiggy Genie (`/mcp`)

Transport: **Streamable HTTP** (`stateless_http=True`, `json_response=True`).
Authentication: **Bearer JWT** on every request.
Total tools exposed: **8 (exact)**.

| # | Tool Name | Purpose | Service Function |
| :- | :--- | :--- | :--- |
| 1 | `search_restaurants` | Search available restaurants using profile constraints & filters (no `description`). | `catalogue_service.list_restaurants` |
| 2 | `get_menu` | Retrieve restaurant menu (`R001`–`R120`, no `description`). | `catalogue_service.get_restaurant_menu` |
| 3 | `add_to_cart` | Add dish (`D0001`–`D3000`, qty `1..50`) with `allow_uncertain_ack=False`. | `cart_service.add_item_to_cart` |
| 4 | `view_cart` | Retrieve active cart, live pricing, version, and warnings. | `cart_service.get_cart` |
| 5 | `preview_order` | Generate order preview and single-use `confirmation_id`. | `order_service.preview_order` |
| 6 | `place_order` | Place order with `confirmation_id`, `idempotency_key`, and optional REST-issued `high_value_approval_token` (`> ₹2,000`). | `order_service.place_order` |
| 7 | `track_order` | Retrieve owned order snapshot and status timeline by UUID. | `order_service.get_order_detail` |
| 8 | `cancel_order` | Cancel owned order in `PLACED` or `ACCEPTED` status. | `order_service.cancel_order` |

## Error Format

Business and validation failures return `isError: true` with a JSON `McpErrorPayload`:

```json
{
  "error_code": "HIGH_VALUE_APPROVAL_REQUIRED",
  "message": "Orders strictly greater than Rs. 2,000 require explicit high-value approval.",
  "retryable": false,
  "field_errors": []
}
```

## Security Exclusions

- No `user_id` argument on any tool.
- No `acknowledge_uncertain_allergen` argument on `add_to_cart`.
- No `description` or `description_untrusted` fields in `search_restaurants` or `get_menu`.
- No high-value approval issuance tool (`POST /api/orders/high-value-approval` is REST-only).
