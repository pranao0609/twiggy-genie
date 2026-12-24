# Stage 16 Event Contract — `order.status_changed`

## Endpoint
`GET /api/orders/{order_id}/stream`

### Request Headers
- `Authorization: Bearer <jwt>` (required — never passed in URL query string)
- `Accept: text/event-stream`
- `Last-Event-ID: <non-negative integer>` (optional reconnect cursor; malformed values return HTTP `400 INVALID_LAST_EVENT_ID`)

### Response Headers
- `Content-Type: text/event-stream`
- `Cache-Control: no-cache, no-transform`
- `Connection: keep-alive`
- `X-Accel-Buffering: no`

## Example SSE Stream
```text
id: 101
event: order.status_changed
data: {"event_id":"101","order_id":"8b42a54d-...","safe_order_reference":"TG-8B42A54D","status":"PLACED","previous_status":null,"event_timestamp":"2026-12-23T08:00:00+00:00","actor":"user","note":"Order placed","message":"Your order has been placed.","is_terminal":false}

: keepalive

id: 102
event: order.status_changed
data: {"event_id":"102","order_id":"8b42a54d-...","safe_order_reference":"TG-8B42A54D","status":"ACCEPTED","previous_status":"PLACED","event_timestamp":"2026-12-23T08:01:00+00:00","actor":"simulator","note":"Simulated transition PLACED -> ACCEPTED","message":"The restaurant has accepted your order.","is_terminal":false}
```

## Payload Fields (`OrderLifecycleEventPayload`, `extra="forbid"`)
| Field | Type | Description |
|---|---|---|
| `event_id` | `string` | Monotonic `order_status_events.id` cursor |
| `order_id` | `string` | Order UUID |
| `safe_order_reference` | `string` | Display reference (`TG-<8 hex>`) |
| `status` | `string` | New lifecycle status |
| `previous_status` | `string \| null` | Prior lifecycle status |
| `event_timestamp` | `ISO-8601 UTC datetime` | Persisted event timestamp |
| `actor` | `string` | `user` or `simulator` |
| `note` | `string \| null` | Safe transition note |
| `message` | `string` | User-friendly status update message |
| `is_terminal` | `boolean` | `true` for `DELIVERED` or `CANCELLED` |

Never emitted: Bearer JWTs, `confirmation_id`, `idempotency_key`, `high_value_approval_token`, raw addresses, private profile data, or stack traces.
