# Stage 12 Implementation Report — Groq Integration & Deterministic Order Authorization (M4)

**Date:** 2026-12-22
**Branch:** `main` (base commit `605ff43 test: complete stage 11 external MCP integration and docs`)

---

## 1. Files Created & Modified

- Modified: `backend/app/core/config.py` (`LLM_PROVIDER=groq`, `LLM_MODEL=openai/gpt-oss-120b`, `GROQ_API_KEY`, `LLM_BASE_URL=https://api.groq.com/openai/v1`)
- Modified: `backend/.env.example` (added empty `GROQ_API_KEY=` placeholder; user `.env` untouched)
- Modified: `backend/app/agent/intents.py` (removed OpenAI & Gemini; implemented Groq strict JSON Schema client with bounded transient retries & deterministic fallback)
- Modified: `backend/app/agent/graph.py` (added `classify_confirmation_message()` exact-phrase gate across interrupt, restart recovery, and `node_place_order`)
- Modified: `backend/tests/test_stage12_agent.py` (mocked Groq tests + prompt-injection confirmation gate tests + all prior Stage 12 tests)
- Updated: `docs/stage-12/STAGE_12_AGENT_ARCHITECTURE.md`, `docs/stage-12/STAGE_12_IMPLEMENTATION_REPORT.md`

---

## 2. Test Status

- **Mocked Groq HTTP tests (endpoint, model, Bearer header, strict JSON schema, no query key, missing key, invalid JSON, 429/503 retry, 401 no retry, timeout fallback):** **PASS**
- **Deterministic confirmation gate & prompt-injection tests (incl. spoofed LLM `confirm_order`):** **PASS**
- **Real live Groq API request:** **NOT TESTED** (no live `GROQ_API_KEY` configured in this environment).
- **Exact 8-tool MCP contract:** Unchanged.

---

## 3. Verification Summary (isolated `twiggy_genie_test`, PostgreSQL 17.7, port `5433`)

- `python -m compileall -q app alembic scripts tests` — exit `0`
- `python -m ruff check app scripts tests` — `All checks passed!`
- `python scripts/audit_dataset.py` — exit `0` (unchanged dataset counts: 120 restaurants, 3,000 dishes, 40 intents, 9 closed, 875 empty `allergens`, 93 fish-named missing `fish` tag, 64 `Bhel Puri` missing `gluten` tag, 8 injected restaurant IDs)
- `python -m alembic heads` — `0004_revoked_tokens (head)` (no migration required)
- `python -m pytest -q` — **`181 passed, 1 warning in 55.61s`** (exit `0`; `LangChainPendingDeprecationWarning` on `allowed_objects` in `langgraph`)
- `git diff --check` — exit `0`

---

## 4. Restaurant + Dish Intent Resolution & `get_menu` Compatibility Verification (2026-12-22)

- **Root cause:** `extract_intent()` placed the entire raw sentence into `dish_query` for requests such as `"order biryani from tiffin express"` instead of separating `restaurant_query` and `dish_query`.
- **`get_menu` MCP schema check:** Inspected `backend/app/mcp/schemas.py` (`GetMenuInput`) and `backend/app/mcp/server.py` (`get_menu`). Both strictly accept `restaurant_id`, `max_price_inr`, `jain_friendly`, and `spice_max`. `_browse_restaurant_menu()` in `backend/app/agent/graph.py` passes only `restaurant_id` and optional `max_price_inr`/`spice_max`, so no incompatible arguments are sent; `_filter_menu_dishes()` also enforces price, spice, and `safety_status == "safe"` locally.
- **Modified:**
  - `backend/app/agent/intents.py`: Added restaurant clause extraction (`from`/`at <restaurant>`), dish-query cleaning with plural singularization, stripping of inline price clauses and mild-spice adjectives (`mild`, `less spicy`, `not spicy`, `low spice`) from `dish_query`, ordinal candidate selection (`"the first one"`, `"the second one"`, etc.), expanded dish/drink/spice keywords, direct `R[0-9]{3}` ID handling, and updated `_build_intent_prompt()` to instruct Groq to separate `restaurant_query` from `dish_query`.
  - `backend/app/agent/state.py` & `backend/app/api/agent.py`: Added `pending_dish_query`, `pending_quantity`, and `restaurant_candidates` to `GenieState` and PostgreSQL persistence (`_sanitize_state_for_persistence`) so multi-turn selection survives restarts.
  - `backend/app/agent/graph.py`: Added normalized restaurant matching (`_match_restaurant_candidates`), closed-restaurant detection (`only_open=False` on named lookups + `_is_restaurant_orderable`), safe menu filtering (`_filter_menu_dishes`, always enforcing `safety_status == "safe"`), and multi-restaurant disambiguation (`R022: Tiffin Express 22` vs `R076: Tiffin Express 76`) without auto-adding dishes to the cart.
  - `backend/tests/test_stage12_agent.py`:
    - Added `test_stage12_restaurant_dish_intent_resolution` covering structured extraction, `"order biryani from tiffin express"`, numeric suffix (`Tiffin Express 76`), multi-restaurant selection across restart recovery, multiple biryani candidates without auto-add, no safe matching dishes (`paneer tikka` at `R076` + Jain profile at `R076`), closed restaurant (`R052: Urban Junction 52`), follow-up quantity change (`"Make it two"`), and prompt-injection exclusion (`R058: Dosa Darbar 58`).
    - Added `test_stage12_get_menu_price_and_spice_filters` verifying `GetMenuInput` exact field contract and end-to-end MCP calls for max price (`R076` under `250`), spice limit (`R010` mild lemon rice), combined price + spice (`R010` mild lemon rice under `300`), no matching safe dishes (`R076` under `50`), and normal restaurant-specific biryani selection.
    - Added `test_stage12_multiturn_filter_persistence` verifying `pending_max_price_inr` and `pending_spice_max` survive restaurant disambiguation (price alone, spice alone, and both together), survive simulated process restart via PostgreSQL, are cleared on completion/empty-match, and are overridden by new follow-up constraints.
- **Exact 8-tool MCP contract:** Unchanged. All commerce calls continue exclusively via `GenieMcpAdapter -> /mcp/`.
- **Known limitation:** `search_restaurants` filters out restaurants with zero safe dishes for strict dietary profiles (e.g., `jain` on `R076`), so the agent reports that no safe available dishes were found for that restaurant/profile instead of listing the restaurant's unsafe menu. Real live Groq API calls remain untested without a configured `GROQ_API_KEY`.
