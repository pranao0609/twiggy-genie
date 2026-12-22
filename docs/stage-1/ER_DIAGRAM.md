# ER DIAGRAM — Twiggy Genie (Stage 1)

Normalized PostgreSQL entity-relationship diagram cross-checked 1:1 against [DATA_MODEL.md](DATA_MODEL.md).

```mermaid
erDiagram
    USERS ||--|| USER_PROFILES : "has profile"
    USERS ||--o{ ADDRESSES : "owns"
    ADDRESSES ||--o| USER_PROFILES : "composite FK (id, user_id)"
    USERS ||--o| CARTS : "active cart"
    USERS ||--o{ ORDER_CONFIRMATIONS : "requests"
    USERS ||--o{ HIGH_VALUE_APPROVALS : "approves > INR 2000"
    USERS ||--o{ ORDERS : "places"
    USERS ||--o{ CONVERSATIONS : "starts"
    USERS ||--o{ USER_PREFERENCES : "soft memory"
    USERS ||--o{ AUDIT_LOGS : "generates"

    RESTAURANTS ||--|{ DISHES : "serves (25 each)"
    RESTAURANTS ||--o{ CARTS : "single origin"
    RESTAURANTS ||--o{ ORDER_CONFIRMATIONS : "restaurant_id FK"
    RESTAURANTS ||--o{ ORDERS : "fulfills"

    CARTS ||--o{ CART_ITEMS : "contains"
    DISHES ||--o{ CART_ITEMS : "referenced by"
    CARTS ||--o{ ORDER_CONFIRMATIONS : "bound by version"

    ORDER_CONFIRMATIONS ||--o| HIGH_VALUE_APPROVALS : "if grand_total > 2000"
    ORDER_CONFIRMATIONS ||--o| ORDERS : "consumed once by"
    HIGH_VALUE_APPROVALS ||--o| ORDERS : "consumed once by"
    ORDERS ||--|{ ORDER_ITEMS : "snapshots"
    DISHES ||--o{ ORDER_ITEMS : "originates"
    ORDERS ||--|{ ORDER_STATUS_EVENTS : "tracks lifecycle (UK order+to_status)"

    CONVERSATIONS ||--o{ MESSAGES : "contains"

    USERS {
        uuid id PK
        varchar email UK
        varchar password_hash
        boolean is_eval_user
        timestamptz created_at
    }
    USER_PROFILES {
        uuid user_id PK,FK
        profile_diet_enum diet
        text_array allergens
        varchar city
        int budget_inr
        uuid default_address_id FK "composite with user_id"
    }
    ADDRESSES {
        uuid id PK "UK with user_id"
        uuid user_id FK "UK with id"
        varchar label
        text street_line
        varchar city
        float lat
        float lng
    }
    RESTAURANTS {
        varchar id PK "R001-R120"
        varchar name
        varchar city
        varchar cuisine
        text description "UI-ONLY UNTRUSTED"
        float lat
        float lng
        numeric rating
        varchar open_hours
        boolean is_open
        smallint price_band "1-4"
    }
    DISHES {
        varchar id PK "D0001-D3000"
        varchar restaurant_id FK
        varchar name
        dish_veg_type_enum veg_type "veg/egg/nonveg"
        boolean jain_friendly
        smallint spice_level "0-5"
        text_array allergens
        int price_inr
        smallint prep_minutes
        numeric rating
    }
    CARTS {
        uuid id PK
        uuid user_id UK,FK
        varchar restaurant_id FK
        int version "optimistic lock"
        timestamptz updated_at
    }
    CART_ITEMS {
        uuid id PK
        uuid cart_id FK
        varchar dish_id FK
        int quantity
        int unit_price_snapshot_inr
    }
    ORDER_CONFIRMATIONS {
        uuid id PK
        char token_hash UK
        uuid user_id FK
        uuid cart_id FK
        varchar restaurant_id FK
        int cart_version
        int grand_total_inr
        boolean requires_high_value_approval
        confirmation_status_enum status
        timestamptz expires_at
    }
    HIGH_VALUE_APPROVALS {
        uuid id PK
        char approval_token_hash UK
        uuid user_id FK
        uuid confirmation_id UK,FK
        int cart_version
        int approved_total_inr "CHECK > 2000"
        confirmation_status_enum status
        timestamptz expires_at
    }
    ORDERS {
        uuid id PK
        uuid user_id FK
        varchar restaurant_id FK
        uuid confirmation_id UK,FK
        uuid high_value_approval_id UK,FK "nullable if <= 2000"
        varchar idempotency_key "UK with user_id"
        order_status_enum status
        int grand_total_inr
        boolean high_value_approved
        varchar location_source
        timestamptz next_transition_at
    }
    ORDER_ITEMS {
        uuid id PK
        uuid order_id FK
        varchar dish_id FK
        varchar dish_name_snapshot
        int unit_price_inr
        int quantity
        int line_total_inr
    }
    ORDER_STATUS_EVENTS {
        bigserial id PK
        uuid order_id FK "UK with to_status"
        order_status_enum from_status
        order_status_enum to_status "UK with order_id"
        varchar actor
        timestamptz created_at
    }
    CONVERSATIONS {
        uuid id PK
        uuid user_id FK
        varchar title
        timestamptz updated_at
    }
    MESSAGES {
        uuid id PK
        uuid conversation_id FK
        message_role_enum role
        text content
        jsonb tool_calls_json
        int latency_ms
        numeric cost_usd
    }
    USER_PREFERENCES {
        uuid id PK
        uuid user_id FK
        varchar pref_key "UK with user_id"
        jsonb pref_value
        varchar source
    }
    AUDIT_LOGS {
        bigserial id PK
        uuid user_id FK
        varchar action
        varchar outcome
        jsonb metadata
        varchar trace_id
    }
```

### Key Referential Integrity Notes
- **`RESTAURANTS` ↔ `ORDER_CONFIRMATIONS`:** Validated via explicit `ORDER_CONFIRMATIONS.restaurant_id FK → RESTAURANTS.id`.
- **Same-user address ownership:** `ADDRESSES` defines `UNIQUE (id, user_id)`, and `USER_PROFILES` defines `FOREIGN KEY (default_address_id, user_id) REFERENCES addresses(id, user_id) ON DELETE SET NULL (default_address_id)`. It is mathematically impossible at the database layer for a user profile to reference another user's address.
- **Distinct single-use tokens:** `ORDER_CONFIRMATIONS` and `HIGH_VALUE_APPROVALS` each link `1:1` (`UNIQUE FK`) to `ORDERS`, preventing replay of either token.
- **Idempotent order events:** `ORDER_STATUS_EVENTS` defines `UNIQUE (order_id, to_status)` to guarantee duplicate simulator workers can never emit duplicate transition rows.
