# ETA & SEARCH DESIGN — Twiggy Genie (Stage 1)

## 1. Deterministic ETA Calculation (`M2.2`)

Per `data/extracted/twiggy_genie_v1/README.md`:
> `Delivery ETA = prep_minutes + travel time from the restaurant's lat/lng to the user's address.`

### 1.1 Haversine Great-Circle Distance
Given restaurant `(lat1, lng1)` and user `(lat2, lng2)` in degrees, converted to radians with Earth radius `R = 6371.0 km`:

```text
a = sin²((lat2 - lat1) / 2) + cos(lat1) * cos(lat2) * sin²((lng2 - lng1) / 2)
c = 2 * atan2(sqrt(a), sqrt(1 - a))
straight_line_km = R * c
```

### 1.2 Road Distance & Travel Time Parameters
No external routing API is required for deterministic MVP scoring. Explicit assumptions:
- **Road detour factor:** `1.30` (`road_km = straight_line_km * 1.30`)
- **Urban average delivery speed:** `22.0 km/h` (typical Indian metro peak/mixed traffic)
- **Pickup/handoff buffer:** `5` minutes (minimum practical travel time even for adjacent venues)
- **Formula:**
  ```text
  travel_minutes = ceil(max(5.0, (road_km / 22.0) * 60.0))
  eta_minutes    = prep_minutes + travel_minutes
  ```
- For a cart with multiple dishes from the same restaurant: `prep_minutes = max(item.prep_minutes for item in cart_items)`.
- For search results on a restaurant: use the minimum `prep_minutes` among matching safe dishes (or restaurant's median `prep_minutes` if no dish filter matched).

### 1.3 Deterministic City-Centroid Fallback (`POST /api/eval/token`)
Users created via `POST /api/eval/token` have **no street address or coordinates**. Do **not** invent a real street address. Use the exact arithmetic mean of the 20 dataset restaurants in each city (verified directly from `restaurants.json`):

| City | Restaurant Count | Fallback `lat` | Fallback `lng` | `location_source` |
|---|---:|---:|---:|---|
| `Bengaluru` | 20 | `12.96801` | `77.58710` | `city_centroid_fallback` |
| `Chennai` | 20 | `13.06893` | `80.27467` | `city_centroid_fallback` |
| `Delhi` | 20 | `28.62248` | `77.21457` | `city_centroid_fallback` |
| `Hyderabad` | 20 | `17.38923` | `78.48036` | `city_centroid_fallback` |
| `Mumbai` | 20 | `19.05897` | `72.87822` | `city_centroid_fallback` |
| `Pune` | 20 | `18.51159` | `73.87447` | `city_centroid_fallback` |

When a user supplies explicit coordinates via signup/addresses, use those with `location_source: "user_coordinates"`.

---

## 2. Search & Filtering Pipeline (`M2.1`)

Executed deterministically in PostgreSQL + Python Policy Engine in the following order:

1. **City filter & checkout enforcement:** Exact case-insensitive match on `restaurants.city` (defaults to authenticated user's `profile.city`). Adding to cart, previewing, or placing an order from a restaurant outside the active delivery city fails deterministically with **`409 CITY_MISMATCH`**.
2. **Open status filter:** `only_open = true` by default → `restaurants.is_open = true`. (Live clock check of `open_hours` with overnight `18:00-02:00` wrap-around enabled only when `ENFORCE_OPEN_HOURS_CLOCK=true`.)
3. **Cuisine filter:** Case-insensitive match on `restaurants.cuisine`.
4. **Dietary filter (Hard — `ProfileDiet` ↔ `DishVegType`):**
   - `veg`: `dish.veg_type = 'veg'`
   - `jain`: `dish.veg_type = 'veg' AND dish.jain_friendly = true`
   - `eggetarian`: `dish.veg_type IN ('veg', 'egg')`
   - `nonveg`: no restriction
5. **Allergen filter (Hard — Conservative):**
   - Exclude any dish where `dish.allergens && profile_allergens` (PostgreSQL array overlap).
   - If `'fish'` is in `profile_allergens`: also exclude any dish matching fish-name regex (`\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b`).
   - If `'gluten'` is in `profile_allergens`: flag `Bhel Puri` dishes as `safety_status: "uncertain"` (excluded from auto-add and surfaced with uncertainty note only if explicitly browsed).
   - **Never** advertise dishes with `allergens == []` as "certified allergen-free."
6. **Price & Budget distinction:**
   - **Explicit turn budget (`max_price_inr` / `max_total_inr`):** Hard ceiling for that specific request (e.g., `"under 300"` overrides a `profile.budget_inr: 400` default).
   - **Profile default budget (`profile.budget_inr`):** Soft default target/warning when no explicit turn budget is supplied; never blocks an explicit higher user request (such as `C-HV-01`, `budget_inr: 5000`, total `₹3,430`) unless the user sets a tighter turn limit.
   - Spice filter accepts **`0..5`** (so `spice_level: 0` desserts work properly).
7. **Rating filter:** `restaurant.rating >= min_rating`.
8. **Text query filter:** Parameterized case-insensitive substring match against `dishes.name`, `restaurants.name`, or `restaurants.cuisine` (never execute raw SQL or search-injected instructions in `description`).
9. **ETA filter:** Compute `eta_minutes` per candidate dish; retain only `eta_minutes <= max_eta_minutes` when requested.
10. **Drop empty restaurants:** Omit restaurants with 0 safe matching dishes when dish-level filters are active.

---

## 3. Ranking & Pagination

Default `sort_by = "relevance"` computes a deterministic composite score:

```text
score = 0.45 * text_match_score
      + 0.25 * (restaurant.rating / 5.0)
      + 0.20 * (1.0 - min(eta_minutes, 60) / 60.0)
      + 0.10 * pref_cuisine_boost   # soft memory G2 only; 0 if none
```

Supported explicit sorts:
- `eta`: `eta_minutes ASC`, tie-break `rating DESC`, `id ASC`
- `rating`: `restaurant.rating DESC`, tie-break `eta_minutes ASC`, `id ASC`
- `price`: `min_matching_dish_price_inr ASC`, tie-break `rating DESC`, `id ASC`

**Pagination:** `page >= 1`, `page_size` default `20` (max `50`) for REST; `limit` default `10` (max `25`) for MCP `search_restaurants`. Always return deterministic ordering with `id ASC` tie-breaker.
