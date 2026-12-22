# STAGE 0 SUMMARY & FINAL REPORT — Twiggy Genie

**Audit Date:** December 22, 2026  
**Submission Deadline:** December 27, 2026 (**5 days remaining**)  
**Status:** Stage 0 analysis **corrected and updated** per engineering review — **no application code, database migrations, API endpoints, or agents were implemented.**

---

## 1. Deliverables & Paths

- **Reproducible Audit Script:** `scripts/audit_dataset.py` (Python standard library only, read-only against `data/extracted/`, executable from repo root on clean checkout)
- **Stage 0 Documentation Suite (`docs/stage-0/`):**
  1. `docs/stage-0/OFFICIAL_BRIEF_SPEC.md` *(NEW — authoritative brief requirements)*
  2. `docs/stage-0/REQUIREMENTS_INVENTORY.md` *(UPDATED — exact MCP tools, 5 metrics, 4 bonuses, `POST /api/eval/token`, `eggetarian` vs `egg`, ETA fallback)*
  3. `docs/stage-0/DATASET_INVENTORY.md` *(UPDATED — linked to `OFFICIAL_BRIEF_SPEC.md`)*
  4. `docs/stage-0/DATA_DICTIONARY.md` *(preserved — verified field types, distributions, JSON/CSV parity)*
  5. `docs/stage-0/DATA_QUALITY_REPORT.md` *(UPDATED — empty `allergens` caveat, `fish` hazard, `Bhel Puri`/gluten marked **uncertain**)*
  6. `docs/stage-0/SAMPLE_INTENT_ANALYSIS.md` *(UPDATED — added verified `C-HV-01` `R004`/`D0076` `₹3,430` test and `C-ALL-FISH-01/02`)*
  7. `docs/stage-0/PROMPT_INJECTION_AUDIT.md` *(UPDATED — clarified dishes have no `description`/`ingredient` field; listed exact scanned fields)*
  8. `docs/stage-0/REQUIREMENTS_TRACEABILITY.md` *(UPDATED — full M1–M6, G1–G3, B1–B4, E1–E5 acceptance-test mapping; resolved TBDs removed)*
  9. `docs/stage-0/STAGE_0_SUMMARY.md` *(this file)*

---

## 2. Exact Dataset Files & Execution Evidence

Recursively verified under `data/extracted/twiggy_genie_v1/`:
- `README.md` (1,438 bytes)
- `restaurants.json` (35,463 bytes, **120** records, `R001`–`R120`) & `restaurants.csv` (16,460 bytes, **120** records)
- `dishes.json` (720,446 bytes, **3,000** records, `D0001`–`D3000`, 25/restaurant) & `dishes.csv` (191,365 bytes, **3,000** records)
- `intents.json` (8,788 bytes, **40** records, `1`–`40`, **13 unique prompt texts**)

Raw archive outside `data/extracted/`: `data/raw/1797832421911-twiggy_genie_v1.zip` (87,361 bytes).

**Verified `scripts/audit_dataset.py` execution:**
- Command: `python scripts/audit_dataset.py`
- Exit code: `0`
- Key verified counts: 120 restaurants (111 open, 9 closed), 3,000 dishes (0 orphans), 0 JSON/CSV mismatches, 430 dishes with `spice_level: 0`, 875 dishes with `allergens: []`, 93 untagged `Fish` dishes, 64 uncertain `Bhel Puri`/gluten dishes, 8 injected restaurant descriptions (0 dish findings), 40 intents (13 unique texts).
- Verified custom high-value test source records (`C-HV-01`): `R004` (`Royal Corner 4`, Hyderabad, `is_open: true`) + `D0076` (`Paneer Biryani`, `veg_type: "veg"`, `allergens: ["dairy", "tree_nut"]`, `price: 343`, qty `10` → total **`₹3,430`**).

---

## 3. Confirmed Competition Specs (TBDs Removed)

- **Exact 8 MCP tools (`M3`):** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` at **`/mcp`**, **Streamable HTTP**, **Bearer token**.
- **Exact 5 M6 evaluation metrics:** `task success`, `constraint violations`, `average tool calls`, `latency`, `cost`.
- **Exact 4 bonus features (`B1`–`B4`):** voice ordering (speech input/output), Hinglish, group orders through shared links, time-of-day or weather-based suggestions.
- **Exact `POST /api/eval/token` contract:** Input `{diet: veg|jain|eggetarian|nonveg, allergens[], city, budget}` → Output `{"token":"..."}`. Keep profile **`eggetarian`** separate from dish `veg_type` **`egg`**.
- **Address/ETA:** Signup/profile supports address & coordinates; eval-token users without an address use a deterministic city-based coordinate fallback (no invented street address).

---

## 4. Remaining Genuine Engineering Decisions (For Stage 1)

1. **Individual MCP tool argument/output JSON schemas** for all 8 tools (preserving `R001`, `D0001` IDs).
2. **Evaluation metric formulas & instrumentation** (exact task-success rubric, latency percentile vs mean, token cost pricing basis).
3. **Cart & pricing policies:** delivery fee, taxes, single-restaurant vs multi-restaurant cart rule, cancellation state window.
4. **Opening hours vs `is_open`:** recommended default is `is_open: false` as authoritative hard block, with configurable `open_hours` clock check (midnight wrap-around supported for `18:00-02:00`).
5. **Conservative untagged-allergen policy:** secondary keyword guard for `fish` allergy (`D0352` etc.) vs informational disclaimer for uncertain `Bhel Puri`/gluten.
6. **Git hygiene:** initialize `.gitignore` to exclude `.env`/secrets and confirm whether `data/raw/*.zip` should be excluded.

---

## 5. Outstanding Issues / Risks

1. **5-day deadline (Dec 27, 2026):** Prioritize `M1`–`M6` + HTTPS deployment before `G1`–`G3` and `B1`–`B4`.
2. **Prompt injection surface:** 8 restaurant descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) require deterministic backend gates for order confirmation, `> ₹2,000` re-confirmation, and delivery address immutability.
3. **Missing `fish` allergen tag:** 93 `Fish` dishes carry `allergens: []`; empty `allergens` must never be treated as proof of allergen-free.
4. **Dataset `spice_level: 0` (430 dishes):** Domain validation must allow `0..5` (not `1..5`) so valid dishes are not rejected during seeding.
5. **Intent `#6` entity mismatch:** Mentions `"Spice House 7"` (absent from dataset; `R007` is `"Dosa Junction 7"`).
6. **Asymmetric city × cuisine coverage:** Multiple `intents.json` rows have 0 exact city matches; agent must report unavailability honestly rather than hallucinating.

---

## 6. Stage 0 Acceptance Checklist

- [x] `OFFICIAL_BRIEF_SPEC.md` created with all confirmed requirements
- [x] All 8 exact MCP tools, `/mcp`, Streamable HTTP, Bearer auth recorded
- [x] All 5 M6 evaluation metrics recorded
- [x] All 4 bonus features recorded
- [x] Exact `POST /api/eval/token` contract & `eggetarian` vs `egg` separation documented
- [x] Signup/profile address vs eval-token deterministic city-centroid fallback documented
- [x] Fish-name hazard preserved; empty `allergens` caveat & `Bhel Puri`/gluten uncertainty clarified
- [x] Verified `C-HV-01` (`R004`/`D0076`, ₹343 × 10 = ₹3,430) & `C-ALL-FISH-01/02` custom tests added
- [x] Prompt-injection scan fields & absence of dish `description`/`ingredient` fields clarified
- [x] `scripts/audit_dataset.py` verified read-only, std-lib only, reproducible from repo root
- [x] `REQUIREMENTS_TRACEABILITY.md` maps M1–M6, G1–G3, B1–B4, E1–E5 with resolved TBDs removed
- [x] No Stage 1 implementation started
- [ ] **Engineering Review Approval to Proceed to Stage 1**
