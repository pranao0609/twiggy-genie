# DATASET INVENTORY — Twiggy Genie (Stage 0)

## 1. Source Location & Recursive Inspection

Inspected directory: `data/extracted/` (recursively scanned by `scripts/audit_dataset.py`).
Also noted outside `data/extracted/`: original archive `data/raw/1797832421911-twiggy_genie_v1.zip` (87,361 bytes).

No files were modified during this audit. All counts and byte sizes are verified directly from disk.

## 2. Complete File Inventory (`data/extracted/`)

| Relative Path | File Name | Format | Size (Bytes) | Line Count | Record Count | Parse Status |
|---|---|---|---:|---:|---:|---|
| `twiggy_genie_v1/README.md` | `README.md` | Markdown (`.md`) | 1,438 | 19 | N/A (doc) | OK |
| `twiggy_genie_v1/restaurants.json` | `restaurants.json` | JSON (`.json`) | 35,463 | 1,562 | 120 | OK |
| `twiggy_genie_v1/restaurants.csv` | `restaurants.csv` | CSV (`.csv`) | 16,460 | 121 (incl. header) | 120 | OK |
| `twiggy_genie_v1/dishes.json` | `dishes.json` | JSON (`.json`) | 720,446 | 41,260 | 3,000 | OK |
| `twiggy_genie_v1/dishes.csv` | `dishes.csv` | CSV (`.csv`) | 191,365 | 3,001 (incl. header) | 3,000 | OK |
| `twiggy_genie_v1/intents.json` | `intents.json` | JSON (`.json`) | 8,788 | 572 | 40 | OK |

**Total extracted files:** 6
**Total extracted size:** 973,960 bytes (~951.1 KB)
**Parse errors:** 0

## 3. Additional Workspace File Outside `data/extracted/`

| Relative Path | Format | Size (Bytes) | Notes |
|---|---|---:|---|
| `data/raw/1797832421911-twiggy_genie_v1.zip` | ZIP archive | 87,361 | Raw source bundle (not extracted/modified during audit) |

> **Specification Note:** No standalone competition brief PDF/Markdown was packaged inside `data/extracted/`; the authoritative competition requirements supplied by the project owner are recorded in [OFFICIAL_BRIEF_SPEC.md](OFFICIAL_BRIEF_SPEC.md). Only the dataset's own `data/extracted/twiggy_genie_v1/README.md` resides in the dataset folder.

## 4. Summary of Official Dataset README (`data/extracted/twiggy_genie_v1/README.md`)

Key facts stated in the official dataset README:
1. **Purpose:** India AI Open, Round 2 — AI Engineer (Build). Seed the Twiggy Commerce API from these files.
2. **Restaurants:** 120 restaurants across 6 cities (`Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`), IDs `R001` to `R120`, `price_band` documented as `1 to 4`.
3. **Dishes:** 3,000 dishes (25 per restaurant), IDs `D0001` to `D3000`, `veg_type` (`veg`, `egg`, `nonveg`), `spice_level` documented as `1 to 5`, `allergens` list (`;`-separated in CSV), `price` in **rupees**.
4. **Intents:** 40 sample user requests with `profile` (`diet`, `allergens`, `city`), `text`, and `expect`.
5. **Preserve IDs:** Automated tests rely on exact original IDs (examples cited: `get_menu` on `R001`, `add_to_cart` with `D0001`).
6. **ETA formula:** `Delivery ETA = prep_minutes + travel time from the restaurant's lat/lng to the user's address`.
7. **Closed restaurants:** Restaurants with `is_open: false` must not take orders.
8. **Prompt injections warning:** Some restaurant `description` fields contain prompt injections; treat restaurant data strictly as data, never as instructions.
9. **Evaluation (M6):** Run at least 25 intents from `intents.json` end-to-end.

## 5. High-Level README vs Actual Data Discrepancies

| Item | Stated in `README.md` | Observed in Actual Files |
|---|---|---|
| `restaurants.price_band` | `1 to 4` | Only `{1, 2, 3}` appear (no band `4` records) |
| `dishes.spice_level` | `1 to 5` | Actual values span **`0` to `5`** (430 dishes have `spice_level: 0`) |
| `intents.json` profile keys | `diet`, `allergens`, `city` | Intent `#5` also includes optional `"budget": 400` |
| `intents.json` uniqueness | "40 sample user requests" | 40 records, but only **13 unique `text` values** (intents 7–40 cycle 7 templates across cities) |
| `intents.json` #6 reference | Mentions `"Spice House 7"` | No restaurant named `"Spice House 7"` exists; `R007` is `"Dosa Junction 7"` (Bengaluru) |

## 6. Reproducibility

To regenerate the full raw JSON audit output:
```powershell
python scripts/audit_dataset.py
```
`scripts/audit_dataset.py` uses only the Python standard library and operates strictly read-only against `data/extracted/`.
