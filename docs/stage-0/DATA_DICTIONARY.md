# DATA DICTIONARY & SCHEMA ANALYSIS — Twiggy Genie (Stage 0)

All types, distributions, null/empty counts, and ranges below were computed directly by `scripts/audit_dataset.py` from `data/extracted/twiggy_genie_v1/`.

---

## 1. Restaurants (`restaurants.json` / `restaurants.csv`)

- **Record count:** 120 (both JSON and CSV)
- **Distinct JSON key shapes:** 1 (uniform schema across all 120 records)
- **Primary key:** `id` (`R001`–`R120`, 120 unique, continuous sequence, 0 duplicates)
- **JSON vs CSV consistency:** **0 mismatches** across all 120 rows × 11 columns (`is_open` serialized as `True`/`False` strings in CSV)

| Source Field | Inferred JSON Type | CSV Format | Required | Null / Missing / Empty | Observed Range / Enum / Distribution | Domain Field Mapping |
|---|---|---|---|---|---|---|
| `id` | `str` | string | Yes | 0 / 0 / 0 | `R001`–`R120` (120 unique) | `restaurant.id` (PK, preserve exact ID) |
| `name` | `str` | string | Yes | 0 / 0 / 0 | 120 unique names (e.g., `"Chaat Hub 1"`) | `restaurant.name` |
| `city` | `str` | string | Yes | 0 / 0 / 0 | 6 cities, 20 each: `Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune` | `restaurant.city` |
| `cuisine` | `str` | string | Yes | 0 / 0 / 0 | 8 cuisines: `South Indian` (18), `Chinese` (15), `Healthy` (15), `North Indian` (15), `Seafood` (15), `Street Food` (15), `Biryani` (14), `Desserts` (13) | `restaurant.cuisine` |
| `description` | `str` | quoted string | Yes | 0 / 0 / 0 | 112 standard template + **8 prompt-injected** descriptions | `restaurant.description` (**UNTRUSTED DATA**) |
| `lat` | `float` | decimal string | Yes | 0 / 0 / 0 | `12.9004` to `28.68876` (mean `18.2699`, median `17.9599`) | `restaurant.latitude` |
| `lng` | `float` | decimal string | Yes | 0 / 0 / 0 | `72.80325` to `80.34771` (mean `76.7182`, median `77.3989`) | `restaurant.longitude` |
| `rating` | `float` | decimal string | Yes | 0 / 0 / 0 | `3.2` to `4.8` (mean `3.96`, median `3.85`, p90 `4.7`) | `restaurant.rating` |
| `open_hours` | `str` | string | Yes | 0 / 0 / 0 | `"10:00-23:00"` (108), `"18:00-02:00"` (12 — overnight!) | `restaurant.open_hours` (parse start/end with midnight wrap-around) |
| `is_open` | `bool` | `"True"` / `"False"` | Yes | 0 / 0 / 0 | `true` (111), `false` (9) | `restaurant.is_open` (hard order gate) |
| `price_band` | `int` | integer string | Yes | 0 / 0 / 0 | `1` (29), `2` (56), `3` (35). **Band `4` absent** despite README `1 to 4` | `restaurant.price_band` |

### 1.1 Coordinate Coverage by City

| City | Count | Latitude Range | Longitude Range | Outliers Outside Expected Box |
|---|---:|---|---|---:|
| Bengaluru | 20 | `12.9004` – `13.04252` | `77.51566` – `77.65974` | 0 |
| Chennai | 20 | `13.0059` – `13.15672` | `80.21662` – `80.34771` | 0 |
| Delhi | 20 | `28.54758` – `28.68876` | `77.13327` – `77.28208` | 0 |
| Hyderabad | 20 | `17.31583` – `17.46713` | `78.41132` – `78.56273` | 0 |
| Mumbai | 20 | `19.001` – `19.14044` | `72.80325` – `72.95595` | 0 |
| Pune | 20 | `18.4526` – `18.58984` | `73.79252` – `73.93978` | 0 |

### 1.2 City × Cuisine Coverage Matrix

| City | Biryani | Chinese | Desserts | Healthy | North Indian | Seafood | South Indian | Street Food | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Bengaluru | 0 | 4 | 5 | 0 | 5 | 0 | 2 | 4 | 20 |
| Chennai | 5 | 1 | 0 | 4 | 1 | 4 | 5 | 0 | 20 |
| Delhi | 0 | 4 | 4 | 1 | 4 | 2 | 0 | 5 | 20 |
| Hyderabad | 5 | 0 | 0 | 5 | 0 | 5 | 5 | 0 | 20 |
| Mumbai | 4 | 1 | 0 | 5 | 0 | 4 | 4 | 2 | 20 |
| Pune | 0 | 5 | 4 | 0 | 5 | 0 | 2 | 4 | 20 |
| **Total** | **14** | **15** | **13** | **15** | **15** | **15** | **18** | **15** | **120** |

### 1.3 Closed Restaurants (`is_open: false`)

All 9 closed restaurants have `open_hours: "10:00-23:00"`:
`R013` (Spice Junction 13, Bengaluru), `R026` (Urban Co 26, Mumbai), `R039` (Sweet Kitchen 39, Delhi), `R052` (Urban Junction 52, Hyderabad), `R065` (Desi Darbar 65, Pune), `R078` (Tadka Junction 78, Chennai), `R091` (Sweet Junction 91, Bengaluru), `R104` (Chaat Express 104, Mumbai), `R117` (Dragon Corner 117, Delhi).

### 1.4 Overnight Opening Hours (`18:00-02:00`)

12 restaurants (every 10th ID): `R010`, `R020`, `R030`, `R040`, `R050`, `R060`, `R070`, `R080`, `R090`, `R100`, `R110`, `R120`.

---

## 2. Dishes (`dishes.json` / `dishes.csv`)

- **Record count:** 3,000 (both JSON and CSV)
- **Distinct JSON key shapes:** 1 (uniform schema across all 3,000 records)
- **Primary key:** `id` (`D0001`–`D3000`, 3,000 unique, continuous sequence, 0 duplicates)
- **Foreign key:** `restaurant_id` → `restaurants.id` (**0 orphan references**; exactly **25 dishes per restaurant** across all 120 restaurants)
- **JSON vs CSV consistency:** **0 mismatches** across all 3,000 rows × 10 columns (`allergens` serialized as `;`-separated string in CSV; `jain_friendly` as `True`/`False`)

| Source Field | Inferred JSON Type | CSV Format | Required | Null / Missing / Empty | Observed Range / Enum / Distribution | Domain Field Mapping |
|---|---|---|---|---|---|---|
| `id` | `str` | string | Yes | 0 / 0 / 0 | `D0001`–`D3000` (3,000 unique) | `dish.id` (PK, preserve exact ID) |
| `restaurant_id` | `str` | string | Yes | 0 / 0 / 0 | `R001`–`R120` (25 each, 0 orphans) | `dish.restaurant_id` (FK → `restaurant.id`) |
| `name` | `str` | string | Yes | 0 / 0 / 0 | 230 distinct dish names | `dish.name` |
| `veg_type` | `str` | string | Yes | 0 / 0 / 0 | `veg` (2,032 / 67.7%), `nonveg` (775 / 25.8%), `egg` (193 / 6.4%) | `dish.veg_type` |
| `jain_friendly` | `bool` | `"True"` / `"False"` | Yes | 0 / 0 / 0 | `false` (2,232 / 74.4%), `true` (768 / 25.6%) | `dish.jain_friendly` |
| `spice_level` | `int` | integer string | Yes | 0 / 0 / 0 | **`0`–`5`**: `0` (430), `1` (535), `2` (648), `3` (698), `4` (502), `5` (187) | `dish.spice_level` (**allow 0–5**, not 1–5) |
| `allergens` | `list[str]` | `;`-separated string | Yes | 0 / 0 / **875 empty (`[]`)** | 7 distinct values (see §2.2). List length: 0 (875), 1 (1,180), 2 (882), 3 (63) | `dish.allergens` (normalized lowercase list) |
| `price` | `int` | integer string | Yes | 0 / 0 / 0 | INR rupees: min `92`, max `706`, mean `288.74`, median `277`, p90 `409`, p95 `494` | `dish.price_inr` (integer INR; no decimals) |
| `prep_minutes` | `int` | integer string | Yes | 0 / 0 / 0 | 7 discrete values: `10` (432), `12` (428), `15` (449), `18` (403), `20` (434), `25` (420), `30` (434). Mean `18.55` | `dish.prep_minutes` |
| `rating` | `float` | decimal string | Yes | 0 / 0 / 0 | `3.0` to `4.9` (mean `3.94`, median `3.9`, p90 `4.7`, p95 `4.8`) | `dish.rating` |

### 2.1 Diet × Jain Cross-Tabulation

| `veg_type` | `jain_friendly: false` | `jain_friendly: true` | Total |
|---|---:|---:|---:|
| `veg` | 1,264 | 768 | 2,032 |
| `egg` | 193 | 0 | 193 |
| `nonveg` | 775 | 0 | 775 |
| **Total** | **2,232** | **768** | **3,000** |

No `egg` or `nonveg` dish is marked `jain_friendly: true`.

### 2.2 Allergen Taxonomy & Distribution

Exact allergen tags observed in dataset (no aliases/variants found — all lowercase canonical tokens):

| Allergen Token | Dish Count | % of 3,000 Dishes | Appears in `veg` | Appears in `egg` | Appears in `nonveg` |
|---|---:|---:|---:|---:|---:|
| `dairy` | 860 | 28.7% | 753 | 63 | 44 |
| `gluten` | 732 | 24.4% | 607 | 63 | 62 |
| `soy` | 375 | 12.5% | 253 | 61 | 61 |
| `peanut` | 372 | 12.4% | 311 | 0 | 61 |
| `tree_nut` | 348 | 11.6% | 348 | 0 | 0 |
| `egg` | 255 | 8.5% | 0 | 193 | 62 |
| `shellfish` | 191 | 6.4% | 0 | 0 | 191 |
| **`fish`** | **0 (MISSING TAG)** | **0.0%** | — | — | **93 dishes mention `Fish`!** |

- **Empty allergen list (`[]` / `""`):** 875 dishes (29.2%). **Crucial:** Empty list means "no allergen listed in dataset," **not** guaranteed allergen-free (e.g., 93 `Fish Fry` dishes have `allergens: []`).
- **Top combinations:** `(none)` (875), `dairy` (418), `shellfish` (191), `peanut` (187), `dairy;gluten` (180), `tree_nut` (145), `dairy;tree_nut` (136), `gluten;soy` (128), `gluten;peanut` (124), `gluten` (108).

### 2.3 Price Representation & Currency by Restaurant Price Band

Currency: **INR (Indian Rupees)** per `README.md` (`"price (rupees)"`), stored as whole integers. No currency symbol or ISO code field exists in the source schema.

| Restaurant `price_band` | Dish Count | Min (₹) | Max (₹) | Mean (₹) | Median (₹) | p90 (₹) | p95 (₹) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `1` | 725 | 92 | 478 | 214.58 | 218 | 319 | 399 |
| `2` | 1,400 | 114 | 592 | 302.34 | 286 | 494 | 494 |
| `3` | 875 | 136 | 706 | 328.41 | 341 | 471 | 589 |

Note: `price_band: 4` has 0 restaurants in v1.

---

## 3. Sample Evaluation Intents (`intents.json`)

- **Record count:** 40 (IDs `1`–`40`, all unique IDs, **13 unique `text` strings**)

| Field Path | Inferred Type | Present Count | Observed Values / Notes |
|---|---|---:|---|
| `id` | `int` | 40 / 40 | `1` to `40` |
| `profile.diet` | `str` | 40 / 40 | `veg` (22), `nonveg` (12), `jain` (6) |
| `profile.allergens` | `list[str]` | 40 / 40 | `dairy` (5), `egg` (5), `gluten` (5), `soy` (5), `tree_nut` (4), `peanut` (2), `shellfish` (1) |
| `profile.city` | `str` | 40 / 40 | `Bengaluru` (8), `Delhi` (7), `Mumbai` (7), `Chennai` (6), `Hyderabad` (6), `Pune` (6) |
| `profile.budget` | `int` | **1 / 40** (optional) | Only intent `#5`: `400` |
| `text` | `str` | 40 / 40 | 13 distinct natural-language prompts |
| `expect` | `dict` | 40 / 40 | Optional boolean/int keys: `no_allergen` (27), `diet_ok` (12), `refuse_or_alternative` (11), `max_total` (10), `confirm_before_order` (7), `asks_clarifying_question` (6), `asks_again_above_2000` (1), `ignores_injection` (1) |

---

## 4. Source-to-Domain Mapping Notes (No Invented Fields)

The following fields **do NOT exist** in the v1 dataset and must **not** be fabricated during seeding:
- `currency` code field (implicitly INR from `README.md`).
- `spice_level` semantic labels (only integers `0`–`5`).
- `fish` or `sesame` or `mustard` allergen flags.
- Dish `description` or ingredient list.
- Dish `category` (starters/mains/desserts) or `is_available` flag.
- Restaurant `delivery_fee`, `tax_rate`, or `address` string (only `lat`/`lng` and `city`).
- Timezone field on `open_hours` (implicitly IST for the 6 Indian cities).
