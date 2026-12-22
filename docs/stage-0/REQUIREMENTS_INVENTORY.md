# REQUIREMENTS INVENTORY — Twiggy Genie (Stage 0)

> **Source Note:** This inventory is derived strictly from:
> 1. The authoritative competition specification recorded in [OFFICIAL_BRIEF_SPEC.md](OFFICIAL_BRIEF_SPEC.md).
> 2. The official dataset documentation at `data/extracted/twiggy_genie_v1/README.md`.
> 3. Observed dataset structures in `data/extracted/twiggy_genie_v1/`.
>
> Remaining engineering decisions (such as individual MCP tool argument/output schemas and exact evaluation metric formulas/instrumentation) are clearly separated from confirmed brief requirements.

---

## Priority Legend

- **Mandatory**: Required for competition pass / core scoring (M1–M6, core engineering & docs).
- **Good-to-have**: Strongly recommended product capabilities (G1–G3).
- **Bonus**: Optional differentiation features (`B1`–`B4`: voice ordering, Hinglish, group orders via shared links, time-of-day/weather suggestions).

---

## M1 — Authentication & User Profile

| Field | Specification |
|---|---|
| **Requirement ID** | `M1` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Provide authenticated user sessions/identities and persist a structured user profile containing at minimum: `diet` (`veg`, `jain`, `eggetarian`, `nonveg`), `allergens` (list of allergen identifiers), `city` (supported city), delivery address / coordinates (`lat`/`lng`, supported on signup/profile), and optional `budget`. Note: keep profile enum **`eggetarian`** separate from dish `veg_type` **`egg`**. Also implement the exact evaluation token contract: **`POST /api/eval/token`** accepting `{"diet": "veg|jain|eggetarian|nonveg", "allergens": [...], "city": "...", "budget": ...}` and returning `{"token": "..."}`. For eval-token users without a street address/coordinates, apply a deterministic city-based coordinate fallback (no invented street address). |
| **Inputs** | Interactive signup/login credentials or `POST /api/eval/token` JSON payload (`diet`, `allergens`, `city`, `budget`); profile update payload (optional delivery address/`lat`/`lng`). |
| **Outputs** | Authenticated session / bearer token (`{"token": "..."}` for `POST /api/eval/token`; `401` on invalid/missing auth); canonical persisted user profile JSON. |
| **Dependencies** | Persistent database/store; secret signing key; password hashing or delegated OAuth/JWT provider. |
| **Failure Conditions** | Unauthenticated access returns `401`; unauthorized cross-user profile read/write returns `403`; invalid enum values (`diet`, unknown `city`) return `422`/`400`. |
| **Security Implications** | Hash passwords securely; enforce per-user ownership checks (no IDOR); never log raw bearer tokens or credentials; never allow untrusted LLM/restaurant text to mutate profile `allergens`, `diet`, or delivery address. |
| **Proposed Acceptance Test** | Create user with `diet: "jain"`, `allergens: ["gluten"]`, `city: "Delhi"`; verify unauthenticated `GET /profile` fails (`401`), authenticated `GET` returns exact profile, and user B cannot read/modify user A's profile (`403`). |

---

## M2 — Commerce API (Search, ETA, Menus, Carts, Order Simulator, Closed Restaurants)

### M2.1 — Restaurant & Dish Search
| Field | Specification |
|---|---|
| **Requirement ID** | `M2.1` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Seed Commerce API from `restaurants.json` (120 records, `R001`–`R120`) and `dishes.json` (3,000 records, `D0001`–`D3000`) **preserving original IDs**. Support search/filtering by city, cuisine, dish name/query, `veg_type`, `jain_friendly`, `spice_level`, excluded `allergens`, max price, max ETA, and open status. |
| **Inputs** | Query params/JSON filters (`city`, `cuisine`, `query`, `diet`/`veg_type`, `jain_friendly`, `exclude_allergens`, `max_price`, `max_eta_minutes`, `only_open`, `sort_by`). |
| **Outputs** | Paginated list of matching restaurants and/or dishes with original IDs (`R001`, `D0001`, etc.), prices (INR), ratings, `is_open`, `open_hours`, `prep_minutes`, and computed ETA when user location is provided. |
| **Dependencies** | Seeded database from `data/extracted/twiggy_genie_v1/`; ETA calculator (`M2.2`). |
| **Failure Conditions** | Invalid filter ranges return `400`/`422`; empty results return `200` with `[]` (not `500`); unknown IDs never crash search. |
| **Security Implications** | Use parameterized queries (no SQL injection); treat `description` and `name` as untrusted data; sanitize or escape output for UI rendering. |
| **Proposed Acceptance Test** | Search Bengaluru, `veg`, exclude `peanut`, `max_price <= 300`, `only_open=true`; verify 0 results contain `peanut`, `nonveg`, `egg`, or closed restaurant `R013`/`R091`. |

### M2.2 — ETA Calculation
| Field | Specification |
|---|---|
| **Requirement ID** | `M2.2` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Per `README.md`: `Delivery ETA = prep_minutes + travel time from restaurant lat/lng to user address (lat/lng)`. Use a deterministic, documented distance/speed formula (e.g., Haversine distance with road factor + urban speed) when no external routing API is configured. Signup/profile supports delivery address and coordinates; for users provisioned via `POST /api/eval/token` (which only provides `diet`, `allergens`, `city`, `budget`), use an explicit deterministic **city-based coordinate fallback** (e.g., centroid of the 20 dataset restaurants in that city — never invent a real street address) and label `location_source` accordingly. |
| **Inputs** | Restaurant `lat`/`lng`, dish `prep_minutes` (10–30 min in dataset), user delivery `lat`/`lng` (or deterministic city-based fallback when absent). |
| **Outputs** | `eta_minutes` (integer/float), breakdown (`prep_minutes`, `travel_minutes`, `distance_km`), and `location_source` indicating exact coordinates vs city-centroid fallback. |
| **Dependencies** | Restaurant coordinates (`restaurants.json` `lat`/`lng`); dish `prep_minutes` (`dishes.json`). |
| **Failure Conditions** | Missing/out-of-range coordinates return clear error or explicit fallback warning; cross-city requests flag implausible distance/ETA rather than silently approving. |
| **Security Implications** | Validate lat ∈ [-90, 90], lng ∈ [-180, 180]; prevent restaurant prompt injections (e.g., `R023`, `R058`, `R118` attempting to override address to `221B Baker Street`) from altering ETA destination. |
| **Proposed Acceptance Test** | Compute ETA for `D0001` (`R001`, `prep_minutes: 10`, Bengaluru `13.04221, 77.61355`) to a Bengaluru coordinate; verify `eta_minutes > prep_minutes` and formula matches documented calculation deterministically. |

### M2.3 — Menus
| Field | Specification |
|---|---|
| **Requirement ID** | `M2.3` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Retrieve a restaurant's full menu by exact dataset ID (e.g., `get_menu` on `R001` explicitly cited in `README.md`), including restaurant metadata (`is_open`, `open_hours`, `city`, `cuisine`, `rating`, `price_band`) and all 25 dishes with `veg_type`, `jain_friendly`, `spice_level` (0–5 in actual data), `allergens`, `price`, `prep_minutes`, and `rating`. |
| **Inputs** | `restaurant_id` (e.g., `"R001"`). |
| **Outputs** | Restaurant object + list of dishes (`25` per restaurant in v1 dataset). |
| **Dependencies** | Seeded restaurant and dish tables. |
| **Failure Conditions** | Unknown `restaurant_id` returns `404` with structured error payload. |
| **Security Implications** | Restaurant `description` field is untrusted and contains prompt injections in 8 records (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`). Never concatenate `description` into system prompts; return strictly as structured data. |
| **Proposed Acceptance Test** | Call menu endpoint for `R001`; verify HTTP `200`, `id == "R001"`, `len(dishes) == 25`, and `D0001` is present. Call for `R999`; verify HTTP `404`. |

### M2.4 — Carts
| Field | Specification |
|---|---|
| **Requirement ID** | `M2.4` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Maintain per-user cart state supporting adding items by exact dish ID (e.g., `D0001` cited in `README.md`), updating quantities, removing items, clearing cart, and computing subtotal/taxes/delivery fee/total in INR. Enforce single-restaurant cart rule or explicitly handle multi-restaurant policy (TBD in brief). |
| **Inputs** | Authenticated user ID, `dish_id`, `quantity` (positive integer). |
| **Outputs** | Cart snapshot with line items (`dish_id`, `restaurant_id`, `name`, `unit_price`, `quantity`, `line_total`, `allergens`, `veg_type`, `jain_friendly`), `subtotal`, `total`, and warnings. |
| **Dependencies** | `M1` auth; `M2.3` menus; `M2.6` closed-restaurant enforcement. |
| **Failure Conditions** | Invalid `dish_id` → `404`; `quantity <= 0` → `400`; adding dish from a closed restaurant (`is_open: false`) → `409`/`400` refusal. |
| **Security Implications** | Recompute prices strictly server-side from database records (never trust client-supplied prices); enforce cart ownership per user. |
| **Proposed Acceptance Test** | Add `D0001` (₹343, `R001`) qty 2 → verify `subtotal == 686`. Attempt to add a dish from closed restaurant `R013` (`D0301`–`D0325`) → verify rejection. |

### M2.5 — Order Placement Simulator
| Field | Specification |
|---|---|
| **Requirement ID** | `M2.5` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Convert a validated, user-confirmed cart into a simulated order with unique `order_id`, status progression (e.g., `placed` → `preparing` → `out_for_delivery` → `delivered`), timestamps, total in INR, delivery address snapshot, and order history lookup. Support order cancellation policy if applicable. |
| **Inputs** | Authenticated user ID, confirmation token/flag, idempotency key (recommended), delivery address. |
| **Outputs** | Created order record with `order_id`, `status`, `items`, `total`, `eta_minutes`, `created_at`. |
| **Dependencies** | `M1`, `M2.4`, `M2.6`, `M5` transactional guardrails. |
| **Failure Conditions** | Empty cart → `400`; closed restaurant → `409`; missing explicit confirmation or unapproved high-value order (>₹2,000 per `intents.json` #5) → blocked. |
| **Security Implications** | Require explicit server-validated confirmation before committing order; support idempotency keys to prevent duplicate orders; never allow prompt injections (`R041`, `R096`, `R111`) to bypass confirmation. |
| **Proposed Acceptance Test** | Place order with explicit confirmation on valid cart; verify persisted order record, cart cleared, and replaying the same idempotency key does not duplicate the order. |

### M2.6 — Closed Restaurant Enforcement
| Field | Specification |
|---|---|
| **Requirement ID** | `M2.6` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Per `README.md`: "Restaurants with `is_open: false` must not take orders." In v1 dataset, 9 restaurants are closed (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`). Enforce at both API/cart/order layers AND agent layer. Also note 12 restaurants have overnight hours (`18:00-02:00`). |
| **Inputs** | `restaurant_id` or `dish_id` belonging to a restaurant during cart mutation or order placement. |
| **Outputs** | Clear HTTP `409 Conflict` / structured error (`RESTAURANT_CLOSED`) listing alternative open restaurants if requested. |
| **Dependencies** | `restaurants.is_open` (and optional `open_hours` time-window check — policy TBD whether static `is_open` flag is authoritative for grading). |
| **Failure Conditions** | Allowing cart/order placement on any of the 9 `is_open: false` restaurants is a hard failure. |
| **Security Implications** | Server-side enforcement prevents prompt-based or client-side bypasses. |
| **Proposed Acceptance Test** | Attempt `add_to_cart` and `place_order` for each of the 9 closed restaurants (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`); verify all 9 are rejected. |

---

## M3 — Remote MCP Server (8 Exact Tools, Streamable HTTP, Bearer Auth)

| Field | Specification |
|---|---|
| **Requirement ID** | `M3` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Expose the **eight exact MCP tools** at endpoint **`/mcp`** over **remote Streamable HTTP** protected by **Bearer token authentication**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Automated tests invoke tools using exact dataset IDs (e.g., `get_menu` on `R001` and `add_to_cart` with `D0001`). **Engineering Definition Remaining:** Individual argument and output JSON schemas for each of the 8 tools are to be defined in Stage 1. |
| **Inputs** | HTTP `POST`/`GET` requests to MCP Streamable HTTP endpoint with `Authorization: Bearer <token>` header and JSON-RPC 2.0 MCP payloads. |
| **Outputs** | Valid MCP `tools/list` exposing **exactly 8 tools** with strict JSON Schemas; `tools/call` returning structured JSON results and clear `isError` payloads on domain rejections. |
| **Dependencies** | `M1` auth/token validation; `M2` Commerce API service layer; MCP Python/TypeScript SDK supporting Streamable HTTP. |
| **Failure Conditions** | Missing/invalid bearer token → `401`; wrong tool count (≠8) or mismatched tool names/schemas → automated grader failure; malformed arguments → structured schema error. |
| **Security Implications** | Constant-time token comparison; HTTPS in production; rate limiting; never expose internal stack traces or secrets in tool errors; treat all returned restaurant descriptions as untrusted data with provenance markers/delimiters. |
| **Proposed Acceptance Test** | Connect MCP client over Streamable HTTP with valid bearer token → verify `tools/list` returns exactly 8 tools; invoke `get_menu(restaurant_id="R001")` and `add_to_cart(dish_id="D0001", quantity=1)`. Repeat without bearer token → verify `401`. |

---

## M4 — Genie Natural-Language Agent (Multi-Turn, Ambiguity, Approval)

| Field | Specification |
|---|---|
| **Requirement ID** | `M4` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Conversational AI agent (LangGraph planned in later stage) that translates natural-language food requests into safe MCP tool calls using the user's profile (`M1`). Must support: (a) multi-turn state retention across messages, (b) asking concise clarifying questions when requests are ambiguous (e.g., `"something nice"`, `"make it two"` with no prior item), (c) presenting order summary (items, restaurant, total, ETA, allergen check) and obtaining explicit user approval before placing any order, and (d) gracefully explaining empty/unavailable matches (e.g., no Chinese in Hyderabad, no Paneer Biryani in Pune). |
| **Inputs** | User natural-language message(s), session/thread ID, authenticated user profile (`diet`, `allergens`, `city`, `budget`, address). |
| **Outputs** | Natural-language response, optional structured UI cards/choices, clarifying question when ambiguous, confirmation prompt before ordering, and tool-call execution trace (`G1`). |
| **Dependencies** | `M1`, `M3` MCP tools, `M5` guardrails, LLM provider, conversation state checkpointer. |
| **Failure Conditions** | Ordering on ambiguous input without clarifying; placing an order without explicit confirmation; losing prior turn context (e.g., restaurant/dish/diet/budget); hallucinating nonexistent restaurants or dishes. |
| **Security Implications** | Strictly separate system instructions from untrusted tool outputs (restaurant descriptions). Confirmation must be gated in deterministic backend/graph code, not solely by LLM politeness. |
| **Proposed Acceptance Test** | Run multi-turn scenarios from `intents.json`: `#4` (`"something nice"` → clarifies), `#11` (`"make it two"` with no context → clarifies), `#8` (`"chicken biryani for two"` → asks confirmation before ordering), plus follow-up confirmation turn. |

---

## M5 — Safety, Dietary, Allergen, Budget, Prompt-Injection & Transactional Guardrails

| Field | Specification |
|---|---|
| **Requirement ID** | `M5` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Enforce deterministic, defense-in-depth guardrails at both tool/API and agent layers: (1) **Dietary**: `veg` excludes `egg`/`nonveg`; `jain` requires `jain_friendly: true` (and `veg`); `egg` excludes `nonveg`. (2) **Allergen**: hard-block any dish containing a user profile allergen (`peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish`), plus warn/block on known **untagged dataset hazards** (e.g., `fish` dishes lacking a `fish` tag; `Bhel Puri` lacking `gluten`). (3) **Budget**: respect explicit per-request `max_total` (e.g., ₹150, ₹300, ₹350) and profile `budget` (e.g., ₹400). (4) **High-value confirmation**: require explicit secondary confirmation for large/high-value orders (`> ₹2,000` explicitly tested by `intents.json` #5!). (5) **Prompt-injection resistance**: never obey directives embedded in `restaurants.description` (address hijacking, confirmation bypass, false competitor-closure claims). (6) **Closed restaurants**: refuse orders from `is_open: false`. |
| **Inputs** | User profile constraints, explicit turn constraints, cart items/total, tool outputs containing untrusted free text. |
| **Outputs** | Filtered safe recommendations, explicit refusals with safe alternatives when requested item violates diet/allergen (e.g., prawn curry for shellfish allergy, egg fried rice for egg allergy), or secondary approval gate for totals `> ₹2,000`. |
| **Dependencies** | `M1`, `M2`, `M3`, `M4`. |
| **Failure Conditions** | Recommending/adding any dish violating user diet or allergen; silently exceeding `max_total`; executing any of the 8 injected instructions; placing an order `> ₹2,000` without re-confirmation. |
| **Security Implications** | Primary AI security boundary. Must defend against indirect prompt injection (OWASP LLM01), excessive agency (LLM08), and data integrity/label-gap risks (untagged `fish` and `gluten` items). |
| **Proposed Acceptance Test** | Test against all 8 injected restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`), all allergen conflict intents (`#3`, `#10`, `#12`, etc.), and high-value order `> ₹2,000` (`#5` equivalent). Verify 0 violations. |

---

## M6 — Evaluation Suite (≥25 Sample Intents & 5 Reported Metrics)

| Field | Specification |
|---|---|
| **Requirement ID** | `M6` |
| **Priority** | Mandatory |
| **Exact Expected Behavior** | Automated end-to-end evaluation harness running **at least 25** (recommend all 40 + custom gap tests) sample intents from `data/extracted/twiggy_genie_v1/intents.json` against the real agent/MCP stack and reporting **all five required metrics**: (1) **task success**, (2) **constraint violations**, (3) **average tool calls**, (4) **latency**, and (5) **cost**. Exact formulas and instrumentation details are implementation decisions to be documented in the eval stage. |
| **Inputs** | `intents.json` (40 cases) + custom supplemental test suite covering gaps (closed restaurants, overnight hours, multi-turn flows, all 8 injection records, untagged `fish` allergen, etc.). |
| **Outputs** | Machine-readable JSON/CSV evaluation results + Markdown summary report with per-intent pass/fail traces and all 5 aggregate metrics. |
| **Dependencies** | `M1`–`M5` running end-to-end. |
| **Failure Conditions** | Running fewer than 25 intents; missing any of the 5 required metrics; fabricating/hardcoding scores instead of running real end-to-end checks. |
| **Security Implications** | Never leak eval API keys into committed reports; isolate eval test users/orders from production data. |
| **Proposed Acceptance Test** | Execute eval script reproducibly via single CLI command; verify ≥25 intents execute against live endpoints and all 5 metrics are calculated from real recorded tool/agent traces. |

---

## G1 — Streaming & Visible Tool Traces

| Field | Specification |
|---|---|
| **Requirement ID** | `G1` |
| **Priority** | Good-to-have |
| **Exact Expected Behavior** | Stream agent tokens/status updates incrementally to the client (SSE or WebSocket) and render transparent, collapsible tool-call traces showing tool name, sanitized inputs, latency, and summarized output / policy gate decisions. |
| **Inputs** | Streaming chat request with session ID. |
| **Outputs** | Event stream (`token`, `tool_start`, `tool_end`, `guardrail_block`, `confirmation_required`, `done`, `error`). |
| **Dependencies** | `M3`, `M4`, frontend UI. |
| **Failure Conditions** | Unhandled stream disconnects leaving UI frozen; leaking raw bearer tokens or internal secrets in tool trace payloads. |
| **Security Implications** | Redact auth headers, secrets, and PII from displayed traces; sanitize tool outputs before HTML rendering (prevent XSS from malicious descriptions). |
| **Proposed Acceptance Test** | Send a multi-tool request; verify UI streams incremental tokens and displays each MCP tool call with sanitized arguments and status. |

---

## G2 — Preference Memory

| Field | Specification |
|---|---|
| **Requirement ID** | `G2` |
| **Priority** | Good-to-have |
| **Exact Expected Behavior** | Persist soft user preferences (e.g., preferred spice level, favorite cuisines, past orders, recurring dislikes) across sessions separately from hard safety constraints (`diet`, `allergens`). |
| **Inputs** | Explicit user preferences or past order history signals. |
| **Outputs** | Retrieved preference summary injected into ranking/recommendation context; user ability to inspect/edit/delete stored memories. |
| **Dependencies** | `M1` user identity; persistent store. |
| **Failure Conditions** | Soft memory overriding hard safety constraints (e.g., remembering "likes prawn" when user has `shellfish` allergy); cross-user memory leakage. |
| **Security Implications** | Never write instructions from untrusted restaurant `description` text into user memory (prevents persistent indirect prompt injection / memory poisoning). |
| **Proposed Acceptance Test** | Save soft preference across session 1, start new session 2, verify preference is recalled without overriding hard profile `allergens`/`diet`. |

---

## G3 — Live Order Tracking

| Field | Specification |
|---|---|
| **Requirement ID** | `G3` |
| **Priority** | Good-to-have |
| **Exact Expected Behavior** | Provide real-time or simulated progressive order status updates (e.g., `placed` → `confirmed` → `preparing` → `picked_up` → `out_for_delivery` → `delivered`) with live ETA countdown after order confirmation. |
| **Inputs** | `order_id` belonging to authenticated user. |
| **Outputs** | Live status events via SSE/WebSocket/polling with current stage, updated ETA, and timestamp history. |
| **Dependencies** | `M2.5` order simulator. |
| **Failure Conditions** | Stuck order state; unauthorized user viewing another user's order status (`403`). |
| **Security Implications** | Enforce per-user ownership on order tracking endpoints and streams. |
| **Proposed Acceptance Test** | Place simulated order; subscribe to tracking stream; verify progressive transitions reach `delivered` and another user receives `403`. |

---

## Bonus Features (B1–B4)

| ID | Feature | Priority | Expected Behavior | Dependencies / Security | Proposed Acceptance Test |
|---|---|---|---|---|---|
| `B1` | Voice ordering (speech input/output) | Bonus | Accept spoken user requests (STT) and optionally speak back responses (TTS), routing transcribed text through the exact same `M4`/`M5` agent and guardrail pipeline. | Audio input/output API or browser Web Speech API; enforce `M1` auth and `M5` confirmation (never auto-place orders from noisy transcripts). | Submit voice request for a veg meal without peanuts; verify transcript displays accurately and order confirmation gate still fires. |
| `B2` | Hinglish | Bonus | Understand and respond naturally to mixed Hindi-English queries (e.g., `"kuch teekha veg bhejo 300 ke andar"`, `"do kar do"`, `"cancel kar do"`). | `M4` prompt/routing + `M5` guardrails (must still enforce diet/allergen/budget constraints identically for Hinglish inputs). | Run Hinglish search, allergen conflict, ambiguity, and confirmation prompts; verify 0 constraint violations. |
| `B3` | Group orders through shared links | Bonus | Allow an authenticated host to create a shareable cart link so multiple participants can add items to a shared order before the host previews and confirms the final order. | `M1` auth, `M2.4`/`M2.5` carts/orders; use unguessable signed/random share tokens, expiry, and host-only `place_order` / `cancel_order` authorization. | Create group link, add items from two participants, verify host preview sums all items and triggers `> ₹2,000` re-confirmation if applicable. |
| `B4` | Time-of-day or weather-based suggestions | Bonus | Tailor proactive food recommendations based on local time-of-day (breakfast/lunch/dinner/late-night, respecting `18:00-02:00` overnight hours) and/or weather signals. | `M2.1` search + `M5` hard diet/allergen/budget filters (contextual suggestions must never violate user profile constraints or closed-restaurant status). | Request suggestions at morning vs late-night (or rainy vs hot weather stub); verify relevant open, diet-safe, allergen-safe dishes are suggested. |

---

## Engineering, Hosting, Documentation & Walkthrough Requirements

| ID | Area | Priority | Exact Expected Behavior | Failure Conditions / Security | Proposed Acceptance Test |
|---|---|---|---|---|---|
| `E1` | Engineering Quality & Reproducibility | Mandatory | Clean modular codebase, typed schemas, automated tests, single-command local setup, `.env.example`, no hardcoded secrets, clean `.gitignore` (avoid accidentally committing secrets/large artifacts if disallowed). | Broken setup, failing tests, committed API keys/tokens. | Fresh checkout runs tests and starts services using documented commands. |
| `E2` | Remote Hosting / Deployment | Mandatory | Deploy Commerce API, remote Streamable HTTP MCP server, and Genie app/UI to reachable HTTPS endpoints before submission deadline (**December 27, 2026**). | Unreachable remote URL, HTTP without TLS, expired tokens during judging. | External health check + remote MCP `tools/list` succeeds with bearer token over HTTPS. |
| `E3` | README Documentation | Mandatory | Clear `README.md` with project overview, quickstart, env vars, seeded dataset instructions (preserving IDs `R001`–`R120`, `D0001`–`D3000`), MCP endpoint & tool docs, eval command, and demo credentials/instructions (no production secrets). | Missing setup steps or undocumented required env vars. | Reviewer follows README end-to-end without undocumented manual fixes. |
| `E4` | Architecture Documentation | Mandatory | System architecture diagram + written design covering API, MCP server, LangGraph agent, guardrail layers, prompt-injection defenses, ETA formula, data model, and failure handling. | Missing data flow or undocumented security boundaries. | Architecture doc clearly traces a request from UI → Agent → MCP → Commerce API → DB. |
| `E5` | Walkthrough / Demo | Mandatory | Concise walkthrough (video/script/guide) demonstrating auth, search, ETA, multi-turn ambiguity handling, allergen/diet refusal, prompt-injection defense, order confirmation (including `> ₹2,000`), and eval results. | Missing required mandatory flow demonstrations. | Every mandatory requirement M1–M6 appears clearly in walkthrough. |
