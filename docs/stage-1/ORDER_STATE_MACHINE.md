# ORDER STATE MACHINE & CONFIRMATION PROTOCOL — Twiggy Genie (Stage 1)

## 1. Order Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> PLACED : place_order (atomic TX)
    PLACED --> ACCEPTED : Simulator (+t1)
    ACCEPTED --> PREPARING : Simulator (+t2)
    PREPARING --> OUT_FOR_DELIVERY : Simulator (+t3)
    OUT_FOR_DELIVERY --> DELIVERED : Simulator (+t4)

    PLACED --> CANCELLED : cancel_order (owner)
    ACCEPTED --> CANCELLED : cancel_order (owner)

    DELIVERED --> [*]
    CANCELLED --> [*]
```

### Allowed Transitions

| From | To | Actor | Guard / Condition |
|---|---|---|---|
| `(none)` | `PLACED` | User (via `place_order`) | Valid `confirmation_id`, matching `cart_version`, live prices unchanged, unexpired, unused, `is_open: true`, `restaurant.city == delivery_city`, diet/allergen valid, **distinct valid `high_value_approval_token` if `> ₹2,000`**, unique `idempotency_key` |
| `PLACED` | `ACCEPTED` | Simulator | `now() >= next_transition_at` |
| `ACCEPTED` | `PREPARING` | Simulator | `now() >= next_transition_at` |
| `PREPARING` | `OUT_FOR_DELIVERY` | Simulator | `now() >= next_transition_at` |
| `OUT_FOR_DELIVERY` | `DELIVERED` | Simulator | `now() >= next_transition_at` (`next_transition_at` cleared) |
| `PLACED` / `ACCEPTED` | `CANCELLED` | User (via `cancel_order`) | Authenticated owner; terminal (`next_transition_at` cleared) |

Any other transition is rejected with `409 ORDER_NOT_CANCELLABLE`.

---

## 2. Distinct Cryptographic Confirmation Protocols

### 2.1 Normal Order Sequence (`grand_total_inr <= ₹2,000`)

```mermaid
sequenceDiagram
    participant U as User / Client
    participant S as Transaction Engine
    participant DB as PostgreSQL

    U->>S: preview_order()
    S->>DB: Load cart (v), recompute live dish prices, revalidate policies & city
    S->>S: token = secrets.token_urlsafe(32); token_hash = SHA256(token)
    S->>DB: INSERT order_confirmations (PENDING, cart_version=v, total, expires=+10m, requires_hv=false)
    S-->>U: { confirmation_id: token, grand_total_inr, price_changed, requires_high_value_approval: false }

    U->>S: place_order(confirmation_id=token, idempotency_key=K)
    S->>DB: BEGIN
    S->>DB: Check (user_id, K) uniqueness (return existing order on replay)
    S->>DB: SELECT order_confirmations WHERE token_hash=? FOR UPDATE
    S->>S: Verify owner, PENDING, unexpired
    S->>DB: SELECT carts WHERE id=? FOR UPDATE
    S->>S: Verify carts.version == confirmation.cart_version
    S->>S: Recompute live prices from dishes.price_inr (if changed -> invalidate, bump version, 409 PRICE_CHANGED)
    S->>S: Revalidate is_open, delivery_city, diet, allergens, fish block
    S->>DB: INSERT orders (PLACED), order_items, order_status_events(PLACED)
    S->>DB: UPDATE order_confirmations SET status='CONSUMED', consumed_at=now()
    S->>DB: DELETE cart_items; UPDATE carts SET restaurant_id=NULL, version=version+1
    S->>DB: INSERT audit_logs
    S->>DB: COMMIT
    S-->>U: { order_id, status: "PLACED", grand_total_inr, eta_minutes }
```

### 2.2 High-Value Order Sequence (`grand_total_inr > ₹2,000`, e.g., `C-HV-01`: `R004`/`D0076` × 10 = `₹3,430`)

Normal confirmation (`confirmation_id`) and additional high-value approval (`high_value_approval_token`) are **two distinct, single-use, server-verifiable tokens**:

```mermaid
sequenceDiagram
    participant U as User (Direct UI / Auth Turn)
    participant API as REST API (Non-MCP)
    participant TX as Transaction Engine
    participant DB as PostgreSQL

    U->>TX: preview_order()
    TX->>DB: INSERT order_confirmations (requires_hv=true, grand_total=3430, v=3)
    TX-->>U: { confirmation_id: C1, requires_high_value_approval: true, grand_total_inr: 3430 }

    Note over U,API: Step 1 — Normal order approval presented to user
    Note over U,API: Step 2 — Additional explicit high-value approval (> INR 2,000)

    U->>API: POST /api/orders/high-value-approval { confirmation_id: C1 }
    API->>DB: Verify C1 owned by user, PENDING, unexpired, cart_version == v, grand_total > 2000
    API->>API: hv_token = secrets.token_urlsafe(32); hash = SHA256(hv_token)
    API->>DB: INSERT high_value_approvals (PENDING, confirmation_id=C1.id, cart_version=v, approved_total_inr=3430, expires=+10m)
    API-->>U: { high_value_approval_token: hv_token, approved_total_inr: 3430 }

    U->>TX: place_order(confirmation_id=C1, idempotency_key=K, high_value_approval_token=hv_token)
    TX->>DB: BEGIN -> lock C1, cart, hv_token -> verify all match (user, cart_version, total=3430, live prices)
    TX->>DB: Consume C1 AND consume hv_token -> INSERT orders (high_value_approved=true, high_value_approval_id=hv.id)
    TX->>DB: COMMIT
```

- Calling `place_order` with a spoofed boolean or missing/invalid/expired/replayed `high_value_approval_token` fails with **`409 HIGH_VALUE_APPROVAL_REQUIRED`** or **`409 HIGH_VALUE_APPROVAL_INVALID`** without consuming `C1`.
- `POST /api/orders/high-value-approval` is **not** exposed as an MCP tool — the LLM can never self-issue high-value approval.

---

## 3. Price-Change Handling Between Cart, Preview & Placement

- **`add_to_cart`:** Snapshots live `dishes.price_inr` into `cart_items.unit_price_snapshot_inr`.
- **`preview_order`:** Recomputes live `dishes.price_inr` for every item. If any price changed since `add_to_cart`:
  1. Updates `cart_items.unit_price_snapshot_inr` to the live price.
  2. Increments `carts.version`.
  3. Invalidates any older `PENDING` confirmations/approvals.
  4. Returns `price_changed: true` and `price_deltas[]` so the user sees the exact updated total before approving.
- **`place_order`:** Recomputes live `dishes.price_inr` inside the `FOR UPDATE` transaction. If **any** line price or `grand_total_inr` differs from `order_confirmations`:
  1. Updates `cart_items` snapshots and increments `carts.version`.
  2. Marks the confirmation and any linked `high_value_approvals` row as `INVALIDATED`.
  3. **Commits the invalidation** and returns **`409 PRICE_CHANGED`** with `price_deltas[]`.
  4. **Never silently charges a changed total.** A new `preview_order` + explicit re-approval (and new `high_value_approval_token` if `> ₹2,000`) is mandatory.

---

## 4. Multi-Worker Safe DB-Backed Order Simulator & Recovery

- **Default Configurable Stage Durations:** `PLACED → ACCEPTED` (`20s`), `ACCEPTED → PREPARING` (`30s`), `PREPARING → OUT_FOR_DELIVERY` (`30s`), `OUT_FOR_DELIVERY → DELIVERED` (`30s`).
- **Multi-Worker Safe Locking:** Each simulator worker executes inside a transaction every `5s`:
  ```sql
  SELECT id, status FROM orders
  WHERE next_transition_at IS NOT NULL
    AND next_transition_at <= now()
    AND status NOT IN ('DELIVERED', 'CANCELLED')
  FOR UPDATE SKIP LOCKED
  LIMIT 50;
  ```
- **Atomic & Idempotent Transition:**
  1. `UPDATE orders SET status = :to_status, next_transition_at = :next_ts, updated_at = now() WHERE id = :id AND status = :from_status`.
  2. `INSERT INTO order_status_events (order_id, from_status, to_status, actor) VALUES (:id, :from_status, :to_status, 'simulator') ON CONFLICT (order_id, to_status) DO NOTHING`.
  3. Both commit atomically in the same transaction.
- **Duplicate-Worker Behavior:** `FOR UPDATE SKIP LOCKED` ensures two concurrent workers never process the same order simultaneously; even under race or manual replay, `WHERE status = :from_status` + `UNIQUE (order_id, to_status)` prevent duplicate transitions or duplicate timeline events.
- **Crash / Restart Recovery:** Because schedule state lives strictly in PostgreSQL (`orders.next_transition_at`), any crashed worker's locks roll back automatically and surviving/restarted workers pick up overdue orders on the next tick.
