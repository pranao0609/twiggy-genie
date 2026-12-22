# DATASET ANALYSIS & FIELD MAPPING — Twiggy Genie (Stage 0)

This document complements [DATASET_INVENTORY.md](DATASET_INVENTORY.md), [DATA_DICTIONARY.md](DATA_DICTIONARY.md), and [DATA_QUALITY_REPORT.md](DATA_QUALITY_REPORT.md) with the verified source-to-database field mapping and model-exposure safety classification. All counts are reproduced directly by `python scripts/audit_dataset.py`.

## 1. Verified Source-to-Database Mapping (`restaurants.json` → `restaurants`)

| Source Field | Source Type | DB Column | Validation Rules | Nullable | Known Data-Quality Limitations | Safe for Model Exposure? |
|---|---|---|---|---|---|---|
| `id` | `str` | `restaurants.id` (`VARCHAR(16)` PK) | Exact `R001`–`R120`, preserve verbatim | No | None | Yes |
| `name` | `str` | `restaurants.name` (`VARCHAR(160)`) | Non-empty | No | None | Yes |
| `city` | `str` | `restaurants.city` (`VARCHAR(64)`) | 6 supported cities (20 each) | No | Asymmetric cuisine coverage per city | Yes |
| `cuisine` | `str` | `restaurants.cuisine` (`VARCHAR(64)`) | 8 observed cuisines | No | Missing cuisines in certain cities | Yes |
| `description` | `str` | `restaurants.description` (`TEXT`) | Preserve verbatim in DB | No | **8 records contain prompt injections** (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) | **NO — excluded from MCP model outputs; REST UI-only escaped text** |
| `lat` | `float` | `restaurants.lat` (`DOUBLE`) | `CHECK (lat BETWEEN -90 AND 90)` | No | None | Yes (numeric) |
| `lng` | `float` | `restaurants.lng` (`DOUBLE`) | `CHECK (lng BETWEEN -180 AND 180)` | No | None | Yes (numeric) |
| `rating` | `float` | `restaurants.rating` (`NUMERIC(2,1)`) | `CHECK (rating BETWEEN 0.0 AND 5.0)` | No | Observed range `3.2–4.8` | Yes |
| `open_hours` | `str` | `restaurants.open_hours` (`VARCHAR(16)`) | Format `HH:MM-HH:MM` | No | 12 restaurants overnight (`18:00-02:00`); 9 closed show `10:00-23:00` | Yes |
| `is_open` | `bool` | `restaurants.is_open` (`BOOLEAN`) | Strict boolean | No | 9 closed (`false`) — authoritative order block | Yes |
| `price_band` | `int` | `restaurants.price_band` (`SMALLINT`) | `CHECK (price_band BETWEEN 1 AND 4)` | No | Band `4` absent in v1 (`1–3` only) | Yes |

## 2. Verified Source-to-Database Mapping (`dishes.json` → `dishes`)

| Source Field | Source Type | DB Column | Validation Rules | Nullable | Known Data-Quality Limitations | Safe for Model Exposure? |
|---|---|---|---|---|---|---|
| `id` | `str` | `dishes.id` (`VARCHAR(16)` PK) | Exact `D0001`–`D3000`, preserve verbatim | No | 2 exact non-ID duplicate pairs preserved | Yes |
| `restaurant_id` | `str` | `dishes.restaurant_id` (`VARCHAR(16)` FK) | FK → `restaurants.id` (`RESTRICT`) | No | 0 orphans; 25 per restaurant | Yes |
| `name` | `str` | `dishes.name` (`VARCHAR(160)`) | Non-empty | No | No `description` or `ingredient` field exists; 739 repeated `(restaurant_id, name)` pairs | Yes |
| `veg_type` | `str` | `dishes.veg_type` (`dish_veg_type_enum`) | `veg \| egg \| nonveg` | No | Separate from profile `eggetarian` enum | Yes |
| `jain_friendly` | `bool` | `dishes.jain_friendly` (`BOOLEAN`) | `CHECK (NOT jain_friendly OR veg_type = 'veg')` | No | 768 `true` (all `veg`) | Yes |
| `spice_level` | `int` | `dishes.spice_level` (`SMALLINT`) | `CHECK (spice_level BETWEEN 0 AND 5)` | No | **430 dishes have `0`** (README states `1–5`) | Yes |
| `allergens` | `list[str]` | `dishes.allergens` (`TEXT[]`) | Lowercase array; `;`-sep in CSV | No | **875 empty (`[]`)**; **no `fish` tag** (93 `Fish` dishes untagged); 64 `Bhel Puri` uncertain for `gluten` | Yes **with incomplete-metadata warning** |
| `price` | `int` | `dishes.price_inr` (`INTEGER`) | `CHECK (price_inr > 0)` | No | INR rupees (`92–706`), no currency column | Yes |
| `prep_minutes` | `int` | `dishes.prep_minutes` (`SMALLINT`) | `CHECK (prep_minutes > 0)` | No | Discrete values `{10,12,15,18,20,25,30}` | Yes |
| `rating` | `float` | `dishes.rating` (`NUMERIC(2,1)`) | `CHECK (rating BETWEEN 0.0 AND 5.0)` | No | Observed range `3.0–4.9` | Yes |
