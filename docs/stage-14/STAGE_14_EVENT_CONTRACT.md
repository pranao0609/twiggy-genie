# Stage 14 Event Contract (`schema_version = "1.0"`)

## Wire Format
Standard SSE framing:
```text
id: <stream_id>:<sequence>
event: <type>
data: <json>

```
Keepalive comments:
```text
: keepalive

```

## Common Envelope (`StreamEvent`, `extra="forbid"`)
| Field | Type | Description |
|---|---|---|
| `event_id` | `string` | Stable `<stream_id>:<sequence>` identifier |
| `stream_id` | `string` | Unique stream ID (`str_<hex12>`) |
| `conversation_id` | `string \| null` | Conversation UUID when available |
| `sequence` | `integer >= 1` | Strictly increasing per-stream sequence number |
| `timestamp` | `ISO-8601 UTC datetime` | Event creation time |
| `schema_version` | `"1.0"` | Event contract version |
| `type` | `StreamEventType` | One of the 11 stable event types below |
| `data` | `object` | Strictly validated event payload |

## Event Types & Safe Payloads
| Event | Payload Fields |
|---|---|
| `stream.started` | `status`, `message` |
| `agent.status` | `stage`, `label`, `status` (`running` \| `completed`) |
| `tool.started` | `tool`, `status`, `attempt`, `input_summary` (redacted) |
| `tool.completed` | `tool`, `status`, `latency_ms`, `summary` |
| `tool.failed` | `tool`, `status`, `latency_ms`, `error_code`, `summary`, `retryable` |
| `tool.retry` | `tool`, `status`, `attempt`, `max_attempts`, `reason` |
| `response.delta` | `delta`, `delivery_mode` (`chunked_reply` \| `live_token`) |
| `cart.updated` | `item_count`, `grand_total_inr`, `version`, `summary` |
| `approval.required` | `kind` (`order_confirmation` \| `high_value_approval`), `requires_high_value_approval`, `grand_total_inr`, `cart_version`, `summary` |
| `stream.completed` | `thread_id`, `assistant_reply`, `workflow_status`, `interrupted`, `pending_preview`, `requires_high_value_approval`, `current_order`, `error` |
| `stream.error` | `error_code`, `message`, `retryable` |

## Security Redaction Rules
Never emitted in any SSE event:
- Bearer JWTs, API keys, passwords
- `confirmation_id`, `idempotency_key`, `high_value_approval_token`
- Internal `cart_id`, raw personal addresses, full user profiles, raw DB rows
- Private prompts, chain-of-thought, or unfiltered exception messages/tracebacks

## Reconnect & Duplicate Safety
- Re-sending a stream is never automatic for non-idempotent mutations (`add_to_cart`, `preview_order`, `cancel_order`).
- Browser **Stop** aborts reading via `AbortController`; the backend checks `request.is_disconnected()` and cancels further streaming while letting any already-started atomic DB commit finish safely.
- `place_order` retries remain gated strictly on `idempotency_key`.
