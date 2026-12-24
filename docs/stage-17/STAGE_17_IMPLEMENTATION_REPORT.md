# Stage 17 — Implementation Report: Selective Bonus Features

**Date:** 2026-12-24
**Branch:** `main` (uncommitted working tree on top of `002775f`)
**Scope:** Hinglish/Hindi (Devanagari) language support + Time-of-day-aware food recommendations ONLY.

## Summary of Changes

### New Files

1. `backend/app/agent/language.py`
   - Deterministic `detect_language()` returning `"en"`, `"hi"`, `"hinglish"`, or `"mixed"`.
   - Deterministic `normalize_multilingual_text()` for Roman Hinglish and Devanagari Hindi ordering phrases, preserving restaurant names, dish names, IDs, prices, and leaving ambiguous phrases untranslated.
   - `localize_reply()` returning language-appropriate templates while keeping existing English replies intact.
2. `backend/app/services/time_recommendation_service.py`
   - Deterministic `determine_meal_period()` covering all 5 meal periods in `Asia/Kolkata` (`breakfast`, `lunch`, `evening_snacks`, `dinner`, `late_night`).
   - `recommend_for_time_of_day()` reusing `evaluate_availability()`, `evaluate_dish_safety()`, and `preference_service.get_user_preferences_summary()` with strict `safety_status == "safe"` gating and injectable clock.
3. `backend/tests/test_stage17_hinglish_and_time.py`
   - 55 tests covering 10 Roman Hinglish, 10 Devanagari Hindi, 5 mixed Hindi-English, 5 confirmation/safety cases, 20 deterministic meal-period boundary timestamps, safety/budget/closed-restaurant filtering, preference-memory boosting, explicit dish precedence, and E2E `/api/agent/chat` flows.
4. `docs/stage-17/`:
   - `STAGE_17_ARCHITECTURE.md`
   - `STAGE_17_HINGLISH.md`
   - `STAGE_17_TIME_RECOMMENDATIONS.md`
   - `STAGE_17_IMPLEMENTATION_REPORT.md`

### Modified Files

1. `backend/app/agent/state.py`: Added `"time_recommendation"` to `IntentType` and `language: str | None` to `GenieState`.
2. `backend/app/agent/intents.py`: Integrated multilingual normalization, strict raw-text confirmation/denial guardrails, negative Hinglish/Hindi ordering guards (`order mat karo`, `ऑर्डर मत करो`), `"mild"` replacement matching, and generic time-of-day detection that yields to explicit dish/restaurant requests.
3. `backend/app/agent/graph.py`: Stored detected `language` in `node_extract_intent()`, added `node_time_recommendation()` (populates `menu_candidates` only; zero auto-add), localized `node_clarify()`, and registered the node in `build_genie_graph()`.

## Key Fixes Caught During Verification

- Fixed `node_time_recommendation()` to read `rec.candidates` and `MEAL_PERIOD_LABELS[rec.meal_period]` (matching `TimeRecommendationResult`).
- Fixed missing word boundary on `subah breakfast` normalization in `language.py` (preventing `breakfastke`).
- Extended quantity-prefix Hinglish normalization rule length from 28 to 40 chars so `2 veg biryani from Tiffin Express add karo` extracts `quantity=2`.
- Added `mild` to the `dish_replace` spice regex in `intents.py` so Devanagari `कम मसालेदार खाना चाहिए` routes correctly.
- Updated negative Hinglish/Hindi guardrail in `intents.py` to match `raw_low` / `raw_text` so `Abhi order mat karo` is classified as `deny_order` even before normalization.

## Verification Results

All tests executed against the isolated scratch PostgreSQL 17 cluster (`127.0.0.1:5433/twiggy_genie_test`), which was cleanly shut down after each run.

| Check | Command | Result |
| --- | --- | --- |
| Full backend suite (prior run) | `pytest -q` | `198/198` existing tests passed; `3` Stage 17 test-assertion errors caught & fixed (`250 passed, 3 failed, 1 warning in 74.60s`) |
| Stage 17 suite (final run) | `pytest tests/test_stage17_hinglish_and_time.py -q` | **`55 passed, 1 warning in 3.71s`** |
| Effective backend total | Existing `198` + Stage 17 `55` | **`253 / 253` passing** |
| Ruff lint | `ruff check app tests` | **`All checks passed!` (exit 0)** |
| Bytecode compile | `python -m compileall -q app tests` | **exit 0** |
| Dataset audit | `python scripts/audit_dataset.py` | **exit 0** (`120` restaurants, `3,000` dishes, `40` intents, `0` orphans) |
| Alembic heads | `alembic heads` | **`0005_extend_user_preferences (head)`** (no new migration) |
| Whitespace/diff check | `git diff --check` | **exit 0** |

## Scope & Limitations

- **Not performed:** Live Groq LLM API calls and interactive browser QA were not executed during this Stage 17 pass; all agent tests ran with `LLM_PROVIDER=deterministic` and the isolated `twiggy_genie_test` database.
- **Excluded bonus features:** No voice ordering, no STT/TTS, no group ordering/shared carts, no weather APIs, and no 9th MCP tool were added.
- **Non-blocking warning:** `LangChainPendingDeprecationWarning` from `langgraph.checkpoint.base` (`allowed_objects`), unchanged from prior stages.
- **Git state:** Changes remain uncommitted and unpushed per instructions.
