# Stage 15 Memory Policy — Precedence, Thresholds & Safety

## Memory Precedence (Highest to Lowest)
1. **Backend-enforced safety policies** (`dietary_policy`, `allergen_policy`, restaurant availability)
2. **Current explicit `UserProfile` settings** (`diet`, `allergens`, `city`, `budget_inr`)
3. **Explicit user preference corrections** (`user_preferences.source = 'explicit'`)
4. **Inferred historical preferences** (`user_preferences.source = 'inferred'`)
5. **Generic recommendation defaults**

Historical purchases **never** override current dietary or allergen restrictions.

## Deterministic Aggregation Thresholds
Only orders with `status == DELIVERED` contribute (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, and `CANCELLED` are strictly excluded):
- **Frequently ordered dish:** appears in `>= 2` distinct completed orders.
- **Favourite restaurant:** `>= 2` completed orders at that restaurant (score = completed order count).
- **Preferred cuisine:** `>= 2` completed orders with that cuisine.
- **Spice preference:** inferred from `>= 2` completed orders with dish spice metadata (`median`, confidence = `min(1.0, count / 5.0)`).
- **Typical budget:** `mean`, `median`, `latest`, and `completed_order_count` across completed orders; never silently overwrites `profile.budget_inr`.

## Update & Safety Rules
- **Idempotency:** `refresh_inferred_preferences()` recomputes aggregates directly from `DELIVERED` orders, making double-counting impossible.
- **Explicit preservation:** Inferred refreshes never overwrite any `pref_key` with `source == 'explicit'`.
- **Reset preservation:** `DELETE /api/preferences` deletes only `user_preferences` rows; `orders` and `order_items` are preserved.
- **Prompt-injection defence:** Restaurant descriptions are never read or stored into preference memory.
- **No silent cart mutation:** `"Order my usual."` displays revalidated items and waits for explicit user selection before calling `add_to_cart`.
