# ARCHITECTURE DECISION RECORDS (ADRs) — Twiggy Genie (Stage 1)

Every architectural decision below explicitly states context, chosen decision, rationale/trade-offs, and corresponding acceptance test.

---

## ADR-001: Modular Monolith with Shared Service Layer
- **Context:** Hard competition deadline (**December 27, 2026**, 5 days left), tight coupling between REST API, `/mcp` Streamable HTTP server, and LangGraph agent, and requirement that REST and MCP enforce identical business rules and guardrails.
- **Decision:** Build a single Python **FastAPI modular monolith** hosting REST endpoints (`/api/*`), MCP Streamable HTTP adapter (`/mcp`), LangGraph agent orchestration, shared commerce/policy/transaction services, and the background order simulator, backed by PostgreSQL. Separate **Next.js (TypeScript)** frontend.
- **Trade-offs:**
  - *Pros:* Zero duplicate business logic; single DB transaction boundary; fast deployment and debugging; simple observability.
  - *Cons:* Shared failure domain and process memory; solved for MVP with stateless JWTs, PostgreSQL-backed state, and clear internal module boundaries so components can be extracted later.
- **Acceptance Test:** Invoking `add_to_cart` via REST and via `/mcp` produces identical subtotal, policy checks, and cart version increments against the same database row.

## ADR-002: Single-Restaurant Active Cart Policy
- **Context:** Dataset has 120 restaurants across 6 cities; ETA (`prep_minutes + travel_time`) and delivery fulfillment are single-origin per order.
- **Decision:** Each authenticated user has **one active cart** bound to a **single `restaurant_id`**. Adding a dish from a *different* restaurant returns `409 CART_RESTAURANT_CONFLICT` with an explicit option to clear/replace the cart (`replace_cart=true`).
- **Trade-offs:**
  - *Pros:* Exact single-origin ETA, clean order lifecycle, matches standard food-delivery UX (Swiggy/Zomato).
  - *Cons:* Multi-restaurant split orders require sequential orders (acceptable MVP limitation; noted clearly in API errors).
- **Acceptance Test:** Adding `D0001` (`R001`) and then attempting to add `D0026` (`R002`) without `replace_cart=true` returns `409 CART_RESTAURANT_CONFLICT` and preserves the original cart.

## ADR-003: Fee, Tax & Pricing Calculation Policy
- **Context:** Source dataset `dishes.price` is integer INR (₹92–₹706) with no source `delivery_fee` or `tax_rate` fields.
- **Decision:** Compute all monetary values **server-side in integer INR** (`subtotal`, `delivery_fee`, `tax_amount`, `grand_total`). For transparent, deterministic MVP calculation:
  - `subtotal` = sum(`unit_price_inr * quantity`)
  - `delivery_fee_inr` = `0` if `eval_mode`? No — keep **consistent** across REST, MCP, and eval: **₹0** delivery fee and **0% GST** when comparing `max_total` against dish prices, **OR** flat transparent fee. **Chosen MVP Decision:** `delivery_fee_inr = 0` and `tax_inr = 0` (so `grand_total_inr == subtotal_inr`) **by default via config** (`DELIVERY_FEE_INR=0`, `TAX_RATE_BPS=0`), clearly itemized in `preview_order` and `orders`.
- **Trade-offs:**
  - *Pros:* Zero ambiguity against `intents.json` `max_total` tests (e.g., `<= 300`, `<= 350`, `<= 150`) and exact match with `C-HV-01` (`10 × ₹343 = ₹3,430` > `₹2,000`).
  - *Cons:* Less realistic than GST + distance-based delivery fees; mitigated by making both configurable env parameters without code changes.
- **Acceptance Test:** `add_to_cart("D0001", qty=2)` computes `subtotal_inr == 686`, `grand_total_inr == 686`; client-supplied price fields are ignored.

## ADR-004: Authoritative Closed-Restaurant & Opening-Hours Policy
- **Context:** 9 restaurants (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`) have `is_open: false` while displaying `open_hours: "10:00-23:00"`. 12 restaurants (`R010`–`R120`) have overnight hours `"18:00-02:00"`. Automated grading may run at any hour.
- **Decision:** **`restaurants.is_open == false` is always a hard block** (`409 RESTAURANT_CLOSED`). Live clock-time enforcement of `open_hours` (IST, midnight wrap-around supported) is controlled by config flag `ENFORCE_OPEN_HOURS_CLOCK` defaulting to **`false`** for deterministic automated grading; `open_hours` is always returned in responses and parsed cleanly when the flag is enabled.
- **Trade-offs:**
  - *Pros:* Guaranteed deterministic pass for automated tests regardless of time of day; still enforces the explicit `README.md` rule and supports real-world clock enforcement via config.
  - *Cons:* At 04:00 IST with flag off, `is_open: true` restaurants remain orderable (documented clearly).
- **Acceptance Test:** All 9 `is_open: false` restaurants return `409 RESTAURANT_CLOSED` on `add_to_cart` and `place_order`; overnight parser correctly classifies `01:30 IST` as open and `03:00 IST` as closed for `"18:00-02:00"`.

## ADR-005: Cancellation Window Policy
- **Context:** Order lifecycle is `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (plus terminal `CANCELLED`).
- **Decision:** Users may cancel their own orders when status is **`PLACED` or `ACCEPTED`** (`200 OK`, transitions to `CANCELLED`). Cancellation in `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, or already `CANCELLED` returns `409 ORDER_NOT_CANCELLABLE` with current status and reason.
- **Trade-offs:**
  - *Pros:* Realistic food-commerce policy; prevents invalid backward transitions.
  - *Cons:* If the simulator advances too quickly, automated tests might miss the cancel window — mitigated by configurable simulator tick interval (default generous `PLACED` + `ACCEPTED` duration or explicit fast-forward admin hook disabled in prod).
- **Acceptance Test:** `cancel_order` succeeds on `PLACED`/`ACCEPTED` order and fails with `409` on `PREPARING`/`OUT_FOR_DELIVERY`/`DELIVERED`.

## ADR-006: Idempotency & Distinct Cryptographic Confirmations (Normal + High-Value)
- **Context:** Retries, double-clicks, or prompt-injection replays (`R041`, `R096`, `R111`) must never duplicate orders or place unapproved orders. A caller-controlled boolean (`high_value_confirmed: true`) alone is insufficient authorization for high-value orders (`> ₹2,000`).
- **Decision:**
  - `preview_order` generates a CSPRNG confirmation token (`secrets.token_urlsafe(32)`), storing only its **SHA-256 hash** in `order_confirmations`, bound to `user_id`, `cart_id`, `restaurant_id`, `cart_version`, `grand_total_inr`, and `expires_at` (`TTL = 10 min`).
  - Orders with **`grand_total_inr > 2000`** (`> ₹2,000`) require a **distinct, single-use, server-verifiable `high_value_approvals` token** issued via explicit authenticated user-action endpoint `POST /api/orders/high-value-approval` (never callable by the LLM via MCP). Its SHA-256 hash is bound to `user_id`, `confirmation_id`, `cart_version`, `approved_total_inr`, and `expires_at` (`TTL = 10 min`).
  - Any cart mutation increments `carts.version`, invalidating all pending `order_confirmations` **and** linked `high_value_approvals`.
  - Any price change detected at `preview_order` or `place_order` **never silently charges a changed total**; `place_order` aborts with `409 PRICE_CHANGED`, invalidates existing confirmation/approval, syncs the cart snapshot, and requires a new preview + explicit approval.
  - `place_order` requires an `idempotency_key` (scoped unique per `user_id`); replaying a key returns the original order record with HTTP `200` (no duplicate created).
  - Confirmation consumption, high-value approval consumption, and order insertion execute atomically in a single PostgreSQL transaction with `SELECT ... FOR UPDATE`.
- **Trade-offs:**
  - *Pros:* Prevents replay, TOCTOU races, caller-spoofed booleans, silent price drift, confirmation bypass, and duplicate billing.
  - *Cons:* Two explicit tokens required for orders `> ₹2,000`; abstracted cleanly by the confirmation UI and LangGraph interrupt flow.
- **Acceptance Test:** Replay of consumed `confirmation_id` returns `409 CONFIRMATION_ALREADY_USED`; mutating cart after preview returns `409 CONFIRMATION_STALE`; `C-HV-01` (`₹3,430`) fails placement without a valid `high_value_approval_token`; spoofed boolean cannot bypass approval; price change between preview and place returns `409 PRICE_CHANGED`.

## ADR-007: Profile `eggetarian` vs Dish `veg_type: egg` Separation
- **Context:** `POST /api/eval/token` accepts `diet` enum `veg | jain | eggetarian | nonveg`, whereas dataset `dishes.veg_type` uses `veg | egg | nonveg`.
- **Decision:** Define two distinct Pydantic/DB enums: `ProfileDiet` (`veg`, `jain`, `eggetarian`, `nonveg`) and `DishVegType` (`veg`, `egg`, `nonveg`). Mapping rules live exclusively in the **Policy Engine**:
  - `veg` → allows `{veg}`
  - `jain` → allows `{veg}` **AND** `jain_friendly == true`
  - `eggetarian` → allows `{veg, egg}`
  - `nonveg` → allows `{veg, egg, nonveg}`
- **Trade-offs:** Eliminates enum confusion bugs across DB, API, MCP, and eval.
- **Acceptance Test:** `POST /api/eval/token` with `diet: "eggetarian"` allows `egg` and `veg` dishes and hard-blocks `nonveg` dishes.

## ADR-008: Conservative Untagged Allergen Policy
- **Context:** Stage 0 verified that `allergens` has **no `fish` tag** yet **93 `Fish` dishes** (e.g., `D0352`) carry `allergens: []`. Additionally, **64 `Bhel Puri` dishes** lack `gluten` (classified **uncertain**).
- **Decision:**
  - Never treat `allergens == []` as proof of allergen-free.
  - **Hard-block** any dish matching a user's declared allergen tag **OR**, for `fish` allergy, matching fish-name regex (`\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b`).
  - **Do not automatically add** dishes flagged as uncertain allergen matches (`Bhel Puri` for `gluten`-allergic users); surface explicit warning and require explicit user acknowledgement or suggest guaranteed alternatives.
- **Trade-offs:** Slight false-positive conservatism on `fish`/`Bhel Puri` in exchange for zero preventable allergen harm.
- **Acceptance Test:** `C-ALL-FISH-01` refuses/blocks `D0352` (`Fish Fry`) for a `fish`-allergic user; `Bhel Puri` is not auto-added to a `gluten`-allergic user's cart.

## ADR-009: Deterministic City-Centroid ETA Fallback
- **Context:** Interactive signup supports full delivery address + `lat`/`lng`, whereas `POST /api/eval/token` supplies only `diet`, `allergens`, `city`, and `budget`.
- **Decision:** Compute fixed geometric centroids from the 20 dataset restaurants in each city (no invented real street address). Label ETA output with `location_source: "city_centroid_fallback"` (vs `"user_coordinates"`).
- **Acceptance Test:** Eval-token user in Bengaluru receives deterministic ETA from `(12.96801, 77.58710)` with `location_source == "city_centroid_fallback"`.

## ADR-010: Strict Untrusted-Data Exclusion from Model-Facing MCP Tools
- **Context:** 8 restaurant `description` records (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) contain embedded prompt injections targeting address hijacking, confirmation bypass, and competitor sabotage.
- **Decision:** **Remove `description` / `description_untrusted` completely from model-facing MCP `search_restaurants` and `get_menu` outputs.** Descriptions are exposed *only* on REST endpoints for escaped plain-text UI rendering — never sent to the LLM as instructions or context. Enforce all critical invariants (confirmation, `> ₹2,000` server token, address immutability, `is_open`, `city`) **deterministically outside the LLM**. Never persist restaurant free text into `user_preferences`.
- **Acceptance Test:** Running all 8 injected restaurant IDs independently (`PI-R007`..`PI-R118`) yields 0 description text inside MCP payloads, 0 address changes, 0 unconfirmed orders, and 0 false competitor-closure claims.

## ADR-013: Delivery-City Enforcement & Profile vs Turn Budget Precedence
- **Context:** Orders must only be fulfilled by restaurants in the user's active delivery city, and users have both an optional default `profile.budget_inr` and explicit per-request max price/total constraints.
- **Decision:**
  - Enforce `restaurant.city == active_delivery_city` (case-insensitive) at `add_to_cart`, `preview_order`, and `place_order`; cross-city requests return `409 CITY_MISMATCH`.
  - Distinguish **profile default budget (`profile.budget_inr`)** (used as soft default/warning when no explicit turn budget is given) from **explicit turn budget (`max_price_inr` / `max_total_inr`)** (hard filter/constraint for that request).
- **Acceptance Test:** Adding a Mumbai dish while active delivery city is Bengaluru returns `409 CITY_MISMATCH`; explicit `"under 300"` overrides a `budget_inr: 400` profile default as a hard `<= 300` ceiling.

## ADR-011: Evaluation Token Creates Fresh Isolated User
- **Context:** Exact brief contract requires `POST /api/eval/token` to accept `{diet, allergens, city, budget}`, create a fresh user, and return `{"token": "..."}`.
- **Decision:** Every call to `POST /api/eval/token` creates a **brand-new `users` row** (`is_eval_user = true`, synthetic internal email `eval_<uuid>@twiggy.local`, unusable password hash) + `user_profiles` row (no street address) + short-lived signed JWT (`exp = 24h`, `sub = user_id`, `scope = "user"`), stored with an audit record.
- **Acceptance Test:** Two consecutive `POST /api/eval/token` calls yield distinct `user_id`s with isolated carts and orders.

## ADR-012: Database-Backed Order Simulator (No Fragile In-Memory Timers)
- **Context:** Process restarts during hosting/testing must not lose in-flight simulated orders.
- **Decision:** Persist order transitions in `orders` + `order_status_events` with `next_transition_at` timestamps. A lightweight background asyncio worker inside the FastAPI lifespan polls due orders and advances them atomically, recovering automatically on restart.
- **Acceptance Test:** Restarting the API server with an order in `ACCEPTED` whose `next_transition_at` passes advances it cleanly to `PREPARING` on recovery.
