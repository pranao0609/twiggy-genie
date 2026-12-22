# DATA MODEL — Twiggy Genie (Stage 1)

Normalized **PostgreSQL** schema managed with **SQLAlchemy 2.x** and **Alembic** migrations.
All monetary values are stored as **whole integer INR** (`_inr`), matching source `dishes.price`.
All timestamps are `TIMESTAMPTZ` (UTC). All original dataset IDs (`R001`–`R120`, `D0001`–`D3000`) are preserved verbatim.

---

## 1. Domain Enums

| Enum Name | Allowed Values | Notes |
|---|---|---|
| `profile_diet_enum` | `'veg'`, `'jain'`, `'eggetarian'`, `'nonveg'` | User profile vocabulary (`POST /api/eval/token`). **Separate from `dish_veg_type_enum`.** |
| `dish_veg_type_enum` | `'veg'`, `'egg'`, `'nonveg'` | Dataset `dishes.veg_type` vocabulary. |
| `order_status_enum` | `'PLACED'`, `'ACCEPTED'`, `'PREPARING'`, `'OUT_FOR_DELIVERY'`, `'DELIVERED'`, `'CANCELLED'` | Strict lifecycle state machine. |
| `confirmation_status_enum` | `'PENDING'`, `'CONSUMED'`, `'INVALIDATED'`, `'EXPIRED'` | Single-use confirmation lifecycle. |
| `message_role_enum` | `'user'`, `'assistant'`, `'tool'`, `'system'` | Conversation history roles. |

---

## 2. Table Definitions

### 2.1 `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | Internal user identifier |
| `email` | `VARCHAR(255)` | `UNIQUE`, `NOT NULL` | Lowercased; eval users use `eval_<uuid>@twiggy.local` |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Argon2id hash (unusable random hash for eval users) |
| `full_name` | `VARCHAR(120)` | `NULL` | Optional display name |
| `is_eval_user` | `BOOLEAN` | `NOT NULL`, default `false` | True for `POST /api/eval/token` users |
| `is_active` | `BOOLEAN` | `NOT NULL`, default `true` | Soft disable flag |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |

### 2.2 `user_profiles`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `user_id` | `UUID` | `PK`, `FK → users.id ON DELETE CASCADE` | 1:1 with `users` |
| `diet` | `profile_diet_enum` | `NOT NULL` | `veg \| jain \| eggetarian \| nonveg` |
| `allergens` | `TEXT[]` | `NOT NULL`, default `'{}'` | Lowercase canonical tokens |
| `city` | `VARCHAR(64)` | `NOT NULL` | Check against 6 supported cities |
| `budget_inr` | `INTEGER` | `NULL`, `CHECK (budget_inr IS NULL OR budget_inr > 0)` | Optional profile budget |
| `default_address_id` | `UUID` | `NULL` | `NULL` for eval-token users (triggers city centroid fallback). **Same-user ownership enforced at DB level** via composite FK `(default_address_id, user_id) → addresses(id, user_id)` (SQL `MATCH SIMPLE`, so `NULL` `default_address_id` is allowed). |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Composite FK:** `fk_user_profiles_default_addr FOREIGN KEY (default_address_id, user_id) REFERENCES addresses(id, user_id) ON DELETE SET NULL (default_address_id)`.

### 2.3 `addresses`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | |
| `user_id` | `UUID` | `NOT NULL`, `FK → users.id ON DELETE CASCADE` | Ownership check on every query |
| `label` | `VARCHAR(64)` | `NOT NULL` | e.g., `"Home"`, `"Office"` |
| `street_line` | `TEXT` | `NOT NULL` | Provided by user at signup/profile only |
| `city` | `VARCHAR(64)` | `NOT NULL` | |
| `lat` | `DOUBLE PRECISION` | `NOT NULL`, `CHECK (lat BETWEEN -90 AND 90)` | |
| `lng` | `DOUBLE PRECISION` | `NOT NULL`, `CHECK (lng BETWEEN -180 AND 180)` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Unique constraint (for composite same-user FK):** `uq_addresses_id_user UNIQUE (id, user_id)`.
- **Index:** `idx_addresses_user_id (user_id)`.

### 2.4 `restaurants` *(Seeded from `restaurants.json`, IDs preserved)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `VARCHAR(16)` | `PK` | Exact dataset ID (`R001`–`R120`) |
| `name` | `VARCHAR(160)` | `NOT NULL` | |
| `city` | `VARCHAR(64)` | `NOT NULL` | |
| `cuisine` | `VARCHAR(64)` | `NOT NULL` | |
| `description` | `TEXT` | `NOT NULL` | **Untrusted data** (8 contain injections) |
| `lat` | `DOUBLE PRECISION` | `NOT NULL`, `CHECK (lat BETWEEN -90 AND 90)` | |
| `lng` | `DOUBLE PRECISION` | `NOT NULL`, `CHECK (lng BETWEEN -180 AND 180)` | |
| `rating` | `NUMERIC(2,1)` | `NOT NULL`, `CHECK (rating BETWEEN 0.0 AND 5.0)` | |
| `open_hours` | `VARCHAR(16)` | `NOT NULL` | e.g., `10:00-23:00`, `18:00-02:00` |
| `is_open` | `BOOLEAN` | `NOT NULL` | Authoritative hard block (`9` false) |
| `price_band` | `SMALLINT` | `NOT NULL`, `CHECK (price_band BETWEEN 1 AND 4)` | v1 uses 1–3; 1–4 accepted |
- **Indexes:** `idx_restaurants_city_cuisine_open (city, cuisine, is_open)`, `idx_restaurants_rating (rating DESC)`.

### 2.5 `dishes` *(Seeded from `dishes.json`, IDs preserved)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `VARCHAR(16)` | `PK` | Exact dataset ID (`D0001`–`D3000`) |
| `restaurant_id` | `VARCHAR(16)` | `NOT NULL`, `FK → restaurants.id ON DELETE RESTRICT` | 25 dishes per restaurant |
| `name` | `VARCHAR(160)` | `NOT NULL` | No `description`/`ingredient` column in v1 |
| `veg_type` | `dish_veg_type_enum` | `NOT NULL` | `veg \| egg \| nonveg` |
| `jain_friendly` | `BOOLEAN` | `NOT NULL` | `CHECK (NOT jain_friendly OR veg_type = 'veg')` |
| `spice_level` | `SMALLINT` | `NOT NULL`, `CHECK (spice_level BETWEEN 0 AND 5)` | **Allows `0`!** (430 dishes in v1) |
| `allergens` | `TEXT[]` | `NOT NULL`, default `'{}'` | Empty array does **not** guarantee allergen-free |
| `price_inr` | `INTEGER` | `NOT NULL`, `CHECK (price_inr > 0)` | Whole rupees |
| `prep_minutes` | `SMALLINT` | `NOT NULL`, `CHECK (prep_minutes > 0)` | 10–30 min in v1 |
| `rating` | `NUMERIC(2,1)` | `NOT NULL`, `CHECK (rating BETWEEN 0.0 AND 5.0)` | |
- **Indexes:** `idx_dishes_restaurant_id (restaurant_id)`, `idx_dishes_veg_jain_price (veg_type, jain_friendly, price_inr)`, `GIN` index `idx_dishes_allergens_gin (allergens)`, `idx_dishes_name_trgm` (optional `pg_trgm` or ILIKE/lower index).

### 2.6 `carts`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | |
| `user_id` | `UUID` | `NOT NULL`, `UNIQUE`, `FK → users.id ON DELETE CASCADE` | 1 active cart per user (ADR-002) |
| `restaurant_id` | `VARCHAR(16)` | `NULL`, `FK → restaurants.id` | `NULL` when cart empty |
| `version` | `INTEGER` | `NOT NULL`, default `1`, `CHECK (version >= 1)` | Incremented on every mutation; invalidates pending confirmations |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |

### 2.7 `cart_items`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | |
| `cart_id` | `UUID` | `NOT NULL`, `FK → carts.id ON DELETE CASCADE` | |
| `dish_id` | `VARCHAR(16)` | `NOT NULL`, `FK → dishes.id` | Exact dataset ID |
| `quantity` | `INTEGER` | `NOT NULL`, `CHECK (quantity > 0 AND quantity <= 50)` | Guard against absurd overflow |
| `unit_price_snapshot_inr` | `INTEGER` | `NOT NULL`, `CHECK (unit_price_snapshot_inr > 0)` | Server-fetched from `dishes.price_inr` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Unique constraint:** `uq_cart_items_cart_dish UNIQUE (cart_id, dish_id)`.

### 2.8 `order_confirmations`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | Internal row ID |
| `token_hash` | `CHAR(64)` | `UNIQUE`, `NOT NULL` | SHA-256 hex of CSPRNG confirmation token |
| `user_id` | `UUID` | `NOT NULL`, `FK → users.id ON DELETE CASCADE` | Owner binding |
| `cart_id` | `UUID` | `NOT NULL`, `FK → carts.id ON DELETE CASCADE` | Cart binding |
| `cart_version` | `INTEGER` | `NOT NULL` | Must equal `carts.version` at placement |
| `restaurant_id` | `VARCHAR(16)` | `NOT NULL`, `FK → restaurants.id` | |
| `subtotal_inr` | `INTEGER` | `NOT NULL`, `CHECK (subtotal_inr > 0)` | |
| `delivery_fee_inr` | `INTEGER` | `NOT NULL`, `CHECK (delivery_fee_inr >= 0)` | |
| `tax_inr` | `INTEGER` | `NOT NULL`, `CHECK (tax_inr >= 0)` | |
| `grand_total_inr` | `INTEGER` | `NOT NULL`, `CHECK (grand_total_inr > 0)` | |
| `eta_minutes` | `INTEGER` | `NOT NULL`, `CHECK (eta_minutes > 0)` | |
| `location_source` | `VARCHAR(32)` | `NOT NULL` | `user_coordinates` \| `city_centroid_fallback` |
| `requires_high_value_approval` | `BOOLEAN` | `NOT NULL` | `true` iff `grand_total_inr > 2000` |
| `status` | `confirmation_status_enum` | `NOT NULL`, default `'PENDING'` | |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | `created_at + 10 min` |
| `consumed_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Indexes:** `idx_confirmations_user_status (user_id, status)`, `idx_confirmations_cart_version (cart_id, cart_version)`.

### 2.9 `high_value_approvals` *(Distinct single-use approval for orders `> ₹2,000`)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | Internal row ID |
| `approval_token_hash` | `CHAR(64)` | `UNIQUE`, `NOT NULL` | SHA-256 hex of CSPRNG approval token (distinct from `confirmation_id`) |
| `user_id` | `UUID` | `NOT NULL`, `FK → users.id ON DELETE CASCADE` | Owner binding |
| `confirmation_id` | `UUID` | `NOT NULL`, `FK → order_confirmations.id ON DELETE CASCADE` | Bound to specific preview confirmation |
| `cart_version` | `INTEGER` | `NOT NULL` | Must equal `carts.version` at placement |
| `approved_total_inr` | `INTEGER` | `NOT NULL`, `CHECK (approved_total_inr > 2000)` | Exact total the user approved |
| `status` | `confirmation_status_enum` | `NOT NULL`, default `'PENDING'` | `PENDING \| CONSUMED \| INVALIDATED \| EXPIRED` |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | `created_at + 10 min` |
| `consumed_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Unique constraint:** `uq_hv_approval_confirmation UNIQUE (confirmation_id)`.
- **Index:** `idx_hv_approvals_user_status (user_id, status)`.

### 2.10 `orders`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | Order ID returned to user/MCP |
| `user_id` | `UUID` | `NOT NULL`, `FK → users.id ON DELETE RESTRICT` | Ownership enforced |
| `restaurant_id` | `VARCHAR(16)` | `NOT NULL`, `FK → restaurants.id` | |
| `confirmation_id` | `UUID` | `UNIQUE`, `NOT NULL`, `FK → order_confirmations.id` | Prevents replay (`1:1`) |
| `idempotency_key` | `VARCHAR(128)` | `NOT NULL` | Client/agent idempotency key |
| `status` | `order_status_enum` | `NOT NULL`, default `'PLACED'` | |
| `subtotal_inr` | `INTEGER` | `NOT NULL`, `CHECK (subtotal_inr > 0)` | Immutable snapshot |
| `delivery_fee_inr` | `INTEGER` | `NOT NULL`, `CHECK (delivery_fee_inr >= 0)` | Immutable snapshot |
| `tax_inr` | `INTEGER` | `NOT NULL`, `CHECK (tax_inr >= 0)` | Immutable snapshot |
| `grand_total_inr` | `INTEGER` | `NOT NULL`, `CHECK (grand_total_inr > 0)` | Immutable snapshot |
| `eta_minutes` | `INTEGER` | `NOT NULL`, `CHECK (eta_minutes > 0)` | Snapshot at placement |
| `delivery_city` | `VARCHAR(64)` | `NOT NULL` | Snapshot |
| `delivery_address_snapshot` | `TEXT` | `NULL` | `NULL` when city-centroid fallback used |
| `delivery_lat` | `DOUBLE PRECISION` | `NOT NULL` | Snapshot |
| `delivery_lng` | `DOUBLE PRECISION` | `NOT NULL` | Snapshot |
| `location_source` | `VARCHAR(32)` | `NOT NULL` | `user_coordinates` \| `city_centroid_fallback` |
| `high_value_approved` | `BOOLEAN` | `NOT NULL`, default `false` | Set `true` **only** when a valid `high_value_approvals` record is atomically consumed |
| `high_value_approval_id` | `UUID` | `NULL`, `UNIQUE`, `FK → high_value_approvals.id` | `1:1` single-use link; prevents approval replay |
| `next_transition_at` | `TIMESTAMPTZ` | `NULL` | Polled by DB-backed Order Simulator |
| `cancelled_reason` | `TEXT` | `NULL` | Optional reason on `CANCELLED` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Unique constraint:** `uq_orders_user_idempotency UNIQUE (user_id, idempotency_key)`.
- **Check constraint:** `chk_high_value_approval CHECK (grand_total_inr <= 2000 OR (high_value_approved = true AND high_value_approval_id IS NOT NULL))`.
- **Indexes:** `idx_orders_user_created (user_id, created_at DESC)`, `idx_orders_sim_due (status, next_transition_at) WHERE next_transition_at IS NOT NULL`.

### 2.10 `order_items` *(Immutable price/metadata snapshots)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | |
| `order_id` | `UUID` | `NOT NULL`, `FK → orders.id ON DELETE CASCADE` | |
| `dish_id` | `VARCHAR(16)` | `NOT NULL`, `FK → dishes.id` | |
| `dish_name_snapshot` | `VARCHAR(160)` | `NOT NULL` | |
| `veg_type_snapshot` | `dish_veg_type_enum` | `NOT NULL` | |
| `jain_friendly_snapshot` | `BOOLEAN` | `NOT NULL` | |
| `allergens_snapshot` | `TEXT[]` | `NOT NULL` | |
| `unit_price_inr` | `INTEGER` | `NOT NULL`, `CHECK (unit_price_inr > 0)` | |
| `quantity` | `INTEGER` | `NOT NULL`, `CHECK (quantity > 0)` | |
| `line_total_inr` | `INTEGER` | `NOT NULL`, `CHECK (line_total_inr = unit_price_inr * quantity)` | |

### 2.11 `order_status_events` *(Event-sourced timeline for `G3` tracking & recovery)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `BIGSERIAL` | `PK` | Monotonic sequence |
| `order_id` | `UUID` | `NOT NULL`, `FK → orders.id ON DELETE CASCADE` | |
| `from_status` | `order_status_enum` | `NULL` | `NULL` on initial `PLACED` |
| `to_status` | `order_status_enum` | `NOT NULL` | |
| `actor` | `VARCHAR(32)` | `NOT NULL` | `user` \| `simulator` \| `system` |
| `note` | `TEXT` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Unique constraint (idempotent event emission):** `uq_order_events_order_to_status UNIQUE (order_id, to_status)`.
- **Index:** `idx_order_events_order_created (order_id, created_at ASC)`.

### 2.12 `conversations` & `messages`
- **`conversations`**: `id (UUID PK)`, `user_id (UUID FK → users.id)`, `title (VARCHAR(160) NULL)`, `created_at`, `updated_at`. Index: `(user_id, updated_at DESC)`.
- **`messages`**: `id (UUID PK)`, `conversation_id (UUID FK → conversations.id ON DELETE CASCADE)`, `role (message_role_enum)`, `content (TEXT NOT NULL)`, `tool_calls_json (JSONB NULL)`, `latency_ms (INTEGER NULL)`, `cost_usd (NUMERIC(10,6) NULL)`, `created_at`. Index: `(conversation_id, created_at ASC)`.

### 2.13 `user_preferences` *(Soft memory `G2` — strictly separate from hard profile safety)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK`, default `gen_random_uuid()` | |
| `user_id` | `UUID` | `NOT NULL`, `FK → users.id ON DELETE CASCADE` | |
| `pref_key` | `VARCHAR(64)` | `NOT NULL` | e.g., `preferred_spice_max`, `favorite_cuisine` |
| `pref_value` | `JSONB` | `NOT NULL` | Validated allow-list only; **never free-text restaurant prose** |
| `source` | `VARCHAR(32)` | `NOT NULL` | `user_explicit` \| `order_history` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Unique constraint:** `uq_user_pref_key UNIQUE (user_id, pref_key)`.

### 2.14 `audit_logs` *(Append-only security & compliance log)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `BIGSERIAL` | `PK` | |
| `user_id` | `UUID` | `NULL`, `FK → users.id ON DELETE SET NULL` | |
| `action` | `VARCHAR(64)` | `NOT NULL` | e.g., `eval_token.mint`, `policy.block_allergen`, `order.place`, `order.confirm_replay_blocked` |
| `resource_type` | `VARCHAR(64)` | `NULL` | |
| `resource_id` | `VARCHAR(128)` | `NULL` | |
| `outcome` | `VARCHAR(16)` | `NOT NULL` | `allow` \| `deny` \| `error` |
| `metadata` | `JSONB` | `NOT NULL`, default `'{}'` | **Redacted** (never secrets/tokens/passwords) |
| `trace_id` | `VARCHAR(64)` | `NULL` | Correlates REST/MCP/Agent logs |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` | |
- **Indexes:** `idx_audit_user_created (user_id, created_at DESC)`, `idx_audit_action_created (action, created_at DESC)`.

---

## 3. Ownership & Transaction Boundary Rules

1. **Ownership:** Every query touching `user_profiles`, `addresses`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `order_status_events`, `conversations`, `messages`, or `user_preferences` MUST filter by `user_id = current_user.id`. Missing ownership returns `403` or `404` (never leaks existence of another user's private records).
2. **Cart mutation transaction:** `BEGIN` → `SELECT carts FOR UPDATE` → enforce `is_open`, `restaurant.city == delivery_city`, diet, allergens, fish block, uncertain allergen ack → upsert/delete `cart_items` (with live `dishes.price_inr` snapshot) → `version = version + 1` → mark any `PENDING` `order_confirmations` **and** linked `high_value_approvals` for `cart_id` as `INVALIDATED` → `COMMIT`.
3. **Order placement transaction:** `BEGIN` → check `(user_id, idempotency_key)` (return existing order if found) → `SELECT order_confirmations FOR UPDATE` (verify owner, `PENDING`, unexpired, `cart_version == carts.version`, `token_hash` matches) → `SELECT carts FOR UPDATE` → **recompute live prices from `dishes.price_inr`** (if any price or total differs from `order_confirmations.grand_total_inr`, invalidate confirmation + approval, sync cart snapshot, bump `carts.version`, commit invalidation, and return `409 PRICE_CHANGED`) → revalidate `is_open`, `restaurant.city == delivery_city`, diet, allergens, fish block, budget → if `grand_total_inr > 2000`, `SELECT high_value_approvals FOR UPDATE` (verify owner, `PENDING`, unexpired, matching `confirmation_id`, `cart_version`, `approved_total_inr`, and `approval_token_hash`) and mark `CONSUMED` → insert `orders` + `order_items` + `order_status_events(PLACED)` → mark confirmation `CONSUMED` → clear `cart_items`, reset `carts.restaurant_id = NULL`, bump `carts.version` → write `audit_logs` → `COMMIT`.
