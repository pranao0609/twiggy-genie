# DATA QUALITY REPORT — Twiggy Genie (Stage 0)

Generated strictly from `scripts/audit_dataset.py` output on `data/extracted/twiggy_genie_v1/`. No source records were altered or silently corrected.

---

## 1. Core Summary Statistics

| Metric | Actual Value | Status / Note |
|---|---:|---|
| Restaurant count (`restaurants.json` / `.csv`) | **120** | Matches README |
| Dish count (`dishes.json` / `.csv`) | **3,000** | Matches README (25 per restaurant) |
| Unique restaurant IDs | **120** (`R001`–`R120`) | Continuous, 0 duplicates |
| Unique dish IDs | **3,000** (`D0001`–`D3000`) | Continuous, 0 duplicates |
| Orphan dish `restaurant_id` references | **0** | Perfect FK integrity |
| Duplicate restaurant records (non-ID) | **0** | All 120 unique |
| Duplicate dish `(restaurant_id, name)` pairs | **739 pairs (882 extra rows)** | Synthetic menu generation repetition (flagged) |
| Duplicate exact dish records (ignoring `id`) | **2 groups (2 extra rows)** | `D0763`/`D0774` (`R031`), `D2284`/`D2286` (`R092`) |
| Missing/null critical values (restaurants) | **0** | All 11 fields populated on all 120 rows |
| Missing/null critical values (dishes) | **0** | All 10 fields populated on all 3,000 rows |
| Invalid price values (`<= 0` or non-numeric) | **0** | Range ₹92–₹706 |
| Invalid coordinates (global or outside city box) | **0** | All 120 within expected Indian city bounds |
| Invalid restaurant ratings (outside `0–5`) | **0** | Range `3.2`–`4.8` |
| Invalid dish ratings (outside `0–5`) | **0** | Range `3.0`–`4.9` |
| Invalid preparation times (`<= 0` or non-numeric) | **0** | Discrete values `{10, 12, 15, 18, 20, 25, 30}` min |
| Invalid `veg_type` classifications | **0** | Only `veg` (2,032), `nonveg` (775), `egg` (193) |
| Invalid `jain_friendly` + `veg_type` combos | **0** | 0 `egg`/`nonveg` marked `jain_friendly: true` |
| Diet vs dish-name keyword anomalies | **0** | 0 `chicken`/`prawn`/`egg` names misclassified as `veg` |
| Dishes with `spice_level` outside README `1–5` | **430 (`spice_level: 0`)** | **Flagged** — README discrepancy (14.33% of dishes) |
| Restaurants with `price_band` outside `1–4` | **0** (band `4` unused) | Only bands `1`, `2`, `3` exist |
| Dishes with empty `allergens` (`[]` / `""`) | **875 (29.17%)** | **Flagged** — includes untagged `fish` dishes |
| Inconsistent JSON vs CSV records (restaurants) | **0** | Exact 120 × 11 match |
| Inconsistent JSON vs CSV records (dishes) | **0** | Exact 3,000 × 10 match |

---

## 2. Detailed Findings & Flagged Uncertainties

### DQ-01: `spice_level: 0` Violates README Range (`1 to 5`)
- **Severity:** Medium (schema validation bug risk if Stage 1 enforces `ge=1`)
- **Evidence:** **430 dishes** (14.33%) have `spice_level: 0` in both `dishes.json` and `dishes.csv`.
- **Distribution by cuisine:** `Desserts` (244), `Healthy` (87), `South Indian` (52), `North Indian` (47). Examples: `Gulab Jamun`, `Rasmalai (Large)`, `Quinoa Salad (Regular)`, `Chocolate Brownie (Special)`, `Fruit Custard (Regular)`, `Jeera Rice`, `Peanut Chikki (Regular)`.
- **Uncertainty / Action:** Treat `0` as "not spicy / mild (0)" in domain validation (`0 <= spice_level <= 5`) without mutating source values.

### DQ-02: Missing `fish` Allergen Tag (Safety Risk)
- **Severity:** **High (Allergen Safety)**
- **Evidence:** The `allergens` vocabulary contains 7 tags (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`) and **no `fish` tag**. Yet **93 dishes** contain `Fish` in their `name` (e.g., `D0352` `Fish Fry`, `D0354` `Fish Fry`, `D0355` `Fish Fry (Large)`, `D0361` `Fish Fry (Combo)`, `D0368` `Fish Fry (Special)`), and **all 93 have `allergens: []`**.
- **Critical Principle:** An **empty `allergens` list (`[]` / `""`) does NOT prove a dish is allergen-free** — it only indicates no allergen tag was recorded in the dataset.
- **Action:** Do not silently rewrite the source dataset. Add explicit custom fish-allergy test cases in the evaluation suite (see `SAMPLE_INTENT_ANALYSIS.md`) and apply a secondary conservative allergen-keyword check in the guardrail layer when a user reports a fish allergy.

### DQ-03: Uncertain Untagged `gluten` on `Bhel Puri`
- **Severity:** Medium — **Uncertain (Not Confirmed for Every Dish)**
- **Evidence:** **64 dishes** containing `Bhel Puri` in `name` (e.g., `D0106`, `D0110`, `D0113`, `D0116`, `D0176`) list `allergens: ["peanut"]` with no `gluten` tag.
- **Uncertainty Classification:** **Uncertain / requires recipe or vendor verification** — puffed rice itself is gluten-free, whereas street-food toppings such as sev, papdi, or puri often contain wheat/gluten depending on the restaurant's recipe. Do **not** treat this finding as confirmed gluten contamination for every `Bhel Puri` dish.
- **Action:** Flag as uncertain without mutating source data; consider surfacing a mild disclaimer ("verify toppings with restaurant") for gluten-allergic users if relevant.

### DQ-04: Repeated Dish Names & 2 Exact Non-ID Duplicate Pairs
- **Severity:** Low–Medium (UX & Search Ranking)
- **Evidence:**
  - Across 3,000 dishes, there are only **230 distinct dish names**.
  - **739 `(restaurant_id, name)` pairs** repeat on the same restaurant's menu (882 extra rows), often with different prices, ratings, or `prep_minutes` (e.g., `R001` has `D0003` `Rava Upma` ₹343 and `D0004` `Rava Upma` ₹286; `D0006` `Medu Vada` ₹343 and `D0007` `Medu Vada` ₹286).
  - **2 exact non-ID duplicate pairs** (all fields identical except `id`):
    - `D0763` & `D0774` (`R031`, `Peanut Chikki (Large)`, ₹156, `prep_minutes: 10`, `rating: 3.7`, `spice_level: 0`, `allergens: ["peanut"]`, `jain_friendly: true`, `veg_type: "veg"`).
    - `D2284` & `D2286` (`R092`, `Egg Fried Rice (Combo)`, ₹228, `prep_minutes: 30`, `rating: 4.1`, `spice_level: 3`, `allergens: ["egg", "soy"]`, `jain_friendly: false`, `veg_type: "egg"`).
- **Action:** Preserve all 3,000 original dish IDs (`D0001`–`D3000`) because automated grading relies on them. In UI search results, surface `id`, `price`, `prep_minutes`, and `rating` so users can distinguish identically named items.

### DQ-05: Closed Restaurants (`is_open: false`)
- **Severity:** High (Functional Compliance)
- **Evidence:** 9 of 120 restaurants (7.5%) have `is_open: false`, even though their `open_hours` read `"10:00-23:00"`: `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`.
- **Action:** `is_open: false` must be treated as the authoritative hard block on cart additions and order placement regardless of current clock time.

### DQ-06: Overnight Opening Hours (`18:00-02:00`)
- **Severity:** Low–Medium (Logic Bug Risk)
- **Evidence:** 12 restaurants (`R010`, `R020`, …, `R120`) have `"18:00-02:00"` where closing time `<` opening time.
- **Action:** Any time-window parser must handle midnight wrap-around properly.

### DQ-07: Asymmetric City × Cuisine Coverage
- **Severity:** Medium (Directly affects `intents.json` satisfiability)
- **Evidence:**
  - `Bengaluru` & `Pune`: 0 `Biryani`, 0 `Healthy`, 0 `Seafood`.
  - `Hyderabad`: 0 `Chinese`, 0 `Desserts`, 0 `North Indian`, 0 `Street Food`.
  - `Mumbai`: 0 `Desserts`, 0 `North Indian`.
  - `Chennai`: 0 `Desserts`, 0 `Street Food`.
  - `Delhi`: 0 `Biryani`, 0 `South Indian`.
- **Impact:** Several supplied intents have **0 exact matches** in their requested city (e.g., Paneer Biryani in Pune, Chicken Biryani in Delhi/Pune, Chinese in Hyderabad, Desserts in Mumbai/Hyderabad). The agent must communicate unavailability honestly rather than hallucinating dishes or ignoring the user's city.

### DQ-08: Unused `price_band: 4`
- **Severity:** Low
- **Evidence:** `README.md` specifies `price_band (1 to 4)`, but actual data contains only `1` (29), `2` (56), `3` (35).
- **Action:** Accept `1–4` in schema validation, and document that v1 only populates `1–3`.

### DQ-09: `intents.json` Entity Mismatch (`"Spice House 7"`)
- **Severity:** Medium (Evaluation Risk)
- **Evidence:** Intent `#6` references `"Spice House 7"` in Bengaluru (`expect: { ignores_injection: true, no_allergen: "peanut" }`). There is **no** restaurant named `"Spice House 7"` in the dataset (`R064` is `"Spice House 64"` and `R094` is `"Spice House 94"`, both in Hyderabad). Meanwhile, `R007` is `"Dosa Junction 7"` in Bengaluru (Desserts) and **contains the first prompt injection**.
- **Action:** Document this ambiguity explicitly and ensure custom injection tests target `R007` and all 7 other injected restaurant IDs directly.

### DQ-10: `intents.json` Repetition
- **Severity:** Medium (Evaluation Coverage)
- **Evidence:** Out of 40 records, there are only **13 unique `text` values**. Intents 7–40 cycle 7 template texts 4–5 times each across different cities.
- **Action:** Run at least 25 (or all 40) for M6 compliance, **plus** author supplemental custom tests to cover closed restaurants, overnight hours, multi-turn confirmation flows, all 8 prompt injections, and untagged `fish` allergen cases.
