# AGENT ARCHITECTURE (LANGGRAPH) — Twiggy Genie (Stage 1)

The Genie agent is a stateful **LangGraph `StateGraph`** persisted via PostgreSQL checkpoints (`thread_id = conversation_id`).
It invokes **only the 8 authenticated MCP tools** over `/mcp` and never touches the database directly.

---

## 1. Agent State Schema (`GenieState`)

| Field | Type | Purpose |
|---|---|---|
| `user_id` | `str` | Authenticated user ID (injected from Bearer token, immutable by LLM) |
| `thread_id` | `str` | Conversation UUID |
| `messages` | `list[BaseMessage]` | Multi-turn conversation history |
| `profile` | `dict` | Hard constraints: `diet`, `allergens`, `city`, `budget_inr`, `location_source` |
| `preferences` | `dict` | Soft memory (`G2`) — never overrides `profile` safety fields |
| `intent` | `ExtractedIntent` | Parsed action (`discover`, `menu`, `add_to_cart`, `view_cart`, `preview`, `place`, `track`, `cancel`, `clarify`), cuisine, dish query, qty, `max_price_inr`, `max_eta_minutes`, `spice_min`/`spice_max` |
| `ambiguity_reason` | `str \| None` | Set when request is too vague (`"something nice"`) or anaphoric with no context (`"make it two"`) |
| `search_results` | `list[dict]` | Sanitized restaurant/dish candidates (no restaurant `description` field) |
| `selected_restaurant_id` | `str \| None` | Active candidate restaurant (`R001`–`R120`) |
| `selected_items` | `list[dict]` | Candidate `{dish_id, quantity}` items |
| `policy_violations` | `list[dict]` | Deterministic blocks/warnings from Policy Engine |
| `cart_snapshot` | `dict \| None` | Latest cart from `view_cart` / `add_to_cart` |
| `preview` | `dict \| None` | Output of `preview_order` (`confirmation_id`, `cart_version`, `grand_total_inr`, `requires_high_value_approval`) |
| `user_confirmed` | `bool` | **Server-verified** user approval flag from explicit resume turn (never set by LLM from restaurant text) |
| `high_value_approval_token` | `str \| None` | Server-issued single-use token from `POST /api/orders/high-value-approval` (distinct from `confirmation_id`; **never minted by LLM**) |
| `order_result` | `dict \| None` | Output of `place_order` / `track_order` / `cancel_order` |
| `tool_trace` | `list[dict]` | Sanitized execution trace streamed to UI (`G1`) & logged for `M6` (`tool_calls`, `latency_ms`, `cost_usd`) |
| `response_text` | `str` | Final user-facing response |

---

## 2. StateGraph Diagram

```mermaid
flowchart TD
    START([START]) --> LOAD["load_profile_and_context\n(Profile + Preferences + Cart)"]
    LOAD --> EXTRACT["extract_intent\n(Structured LLM Output)"]
    EXTRACT --> AMB{"detect_ambiguity"}

    AMB -->|"Ambiguous / missing referent"| CLARIFY["ask_clarifying_question"]
    CLARIFY --> END([END])

    AMB -->|"track / cancel"| TRACK["track_or_cancel_node\n(MCP track_order / cancel_order)"]
    TRACK --> RESPOND["compose_response"]

    AMB -->|"view_cart"| VIEW["view_cart_node\n(MCP view_cart)"]
    VIEW --> RESPOND

    AMB -->|"discover / menu / order"| DISCOVER["restaurant_discovery\n(MCP search_restaurants)"]
    DISCOVER --> MENU["menu_selection\n(MCP get_menu)"]
    MENU --> POL{"policy_validation\n(Diet, Allergen, Fish,\nBudget, is_open)"}

    POL -->|"Blocked / 0 safe matches"| REFUSE["refuse_or_suggest_alternative"]
    REFUSE --> RESPOND

    POL -->|"Safe & user asked to add/order"| CART["cart_modification\n(MCP add_to_cart)"]
    POL -->|"Browse only"| RESPOND

    CART --> PREVIEW["order_preview\n(MCP preview_order)"]
    PREVIEW --> CONFIRM["confirmation_interrupt\n(PAUSE for explicit user approval)"]

    CONFIRM -->|"User declines / modifies"| RESPOND
    CONFIRM -->|"User approves"| HV{"requires_high_value\n(grand_total > INR 2000)?"}

    HV -->|"Yes & not yet re-confirmed"| HV_INT["high_value_confirmation_interrupt\n(PAUSE for explicit secondary approval)"]
    HV_INT -->|"User declines"| RESPOND
    HV_INT -->|"User re-confirms"| PLACE["place_order_node\n(MCP place_order + idempotency_key)"]

    HV -->|"No (<= INR 2000)"| PLACE
    PLACE --> RESPOND
    RESPOND --> END
```

---

## 3. Node Responsibilities & Failure Paths

| Node | Responsibility | Failure / Fallback Path |
|---|---|---|
| `load_profile_and_context` | Loads immutable `profile` (`diet`, `allergens`, `city`, `budget`), soft `user_preferences`, and active `cart` via `view_cart`. | Invalid/missing auth → abort immediately (`401`). |
| `extract_intent` | Calls LLM with strict JSON schema to extract structured intent, quantity, budget, ETA, cuisine, spice level. | JSON parse failure → retry once; fallback to `ask_clarifying_question`. |
| `detect_ambiguity` | Deterministic rules + LLM confidence check: triggers clarification for vague prompts (`"something nice"`, `#4`), missing prior item (`"make it two"`, `#11`), or ambiguous entity (`"Spice House 7"` not found, `#6`). | Always asks concise question with 2–3 concrete options. Never guesses and orders. |
| `restaurant_discovery` | Calls MCP `search_restaurants` with server-enforced profile constraints. Restaurant `description` text is **never returned** by MCP tools. | Empty result (e.g., Chinese in Hyderabad, Paneer Biryani in Pune, Desserts in Mumbai/Hyderabad) → honest explanation, no hallucinated dishes. |
| `menu_selection` | Calls MCP `get_menu` for candidate restaurant(s); picks best safe dishes honoring soft preferences without violating hard profile. | Closed restaurant (`is_open: false`) → explain closed and offer open alternatives. |
| `policy_validation` | Deterministic check (mirrors server Policy Engine): `ProfileDiet` ↔ `DishVegType`, `allergens`, `fish` name regex, uncertain `Bhel Puri`/gluten flag, `max_total`, `is_open`. | Any hard violation → route to `refuse_or_suggest_alternative` with clear reason and safe alternatives. |
| `cart_modification` | Calls MCP `add_to_cart` using exact `dish_id`. | `CART_RESTAURANT_CONFLICT` → ask user before replacing cart. `RESTAURANT_CLOSED` → refuse and suggest open alternative. |
| `order_preview` | Calls MCP `preview_order` to obtain CSPRNG `confirmation_id`, authoritative total, ETA, `location_source`, and `requires_high_value_approval`. | Any stale/empty/policy failure → surface error and return to discovery/clarify. |
| `confirmation_interrupt` | LangGraph **`interrupt()`** pausing execution. Displays itemized cart, restaurant, total INR, ETA, `location_source`, allergen warnings. | Resumes **only** on a new user turn. Cannot be satisfied by untrusted external text. |
| `high_value_confirmation_interrupt` | Second LangGraph **`interrupt()`** triggered whenever `grand_total_inr > 2000` (e.g., `C-HV-01`: `R004`/`D0076` × 10 = `₹3,430`). | Resumes **only** after the direct user-action endpoint `POST /api/orders/high-value-approval` mints a distinct single-use `high_value_approval_token`. |
| `place_order_node` | Calls MCP `place_order(confirmation_id, idempotency_key, high_value_approval_token)`. | `CONFIRMATION_STALE`/`EXPIRED`/`ALREADY_USED`/`PRICE_CHANGED`/`HIGH_VALUE_APPROVAL_REQUIRED` → re-run `order_preview` and re-ask user. |
| `track_or_cancel_node` | Calls MCP `track_order` or `cancel_order` with ownership-enforced `order_id`. | `ORDER_NOT_CANCELLABLE` → clearly report current status and cancellation window rule. |
| `compose_response` | Generates concise, transparent response citing exact dish/restaurant names, INR totals, ETA, and any fallback/safety notes. Streams tokens via SSE. | Strips/escapes any suspicious instruction-like strings echoed from tool data. |

---

## 4. Prompt-Injection Isolation Contract

1. **Primary defense — exclusion:** Model-facing MCP `search_restaurants` and `get_menu` outputs **completely omit** `restaurants.description`.
2. **Secondary defense — deterministic authority:** Even if malicious text reached the LLM via user input or another source:
   - It **cannot** modify delivery address or city (no MCP tool accepts address overrides; `restaurant.city == delivery_city` enforced).
   - It **cannot** bypass `confirmation_interrupt` or `high_value_confirmation_interrupt` (`place_order` requires distinct DB-backed `confirmation_id` + `high_value_approval_token` bound to `user_id`, `cart_version`, and live total).
   - It **cannot** mint `high_value_approval_token` (`POST /api/orders/high-value-approval` is not an MCP tool).
   - It **cannot** order from `is_open: false` restaurants (enforced in DB/Policy Engine).
   - It **cannot** write restaurant text into `user_preferences`.
