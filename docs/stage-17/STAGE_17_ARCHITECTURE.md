# Stage 17 — Architecture: Selective Bonus Features

## Scope

Stage 17 implements **exactly two** selective bonus features for Twiggy Genie:

1. **Hinglish, Hindi (Devanagari), and mixed Hindi-English language support**
2. **Time-of-day-aware food recommendations**

Explicitly excluded from this stage:

- Voice ordering (STT/TTS)
- Group ordering or shared carts
- Weather API integrations
- Additional MCP tools (the remote MCP server remains strictly at 8 tools)
- Database schema migrations (zero new tables or columns required)

## Component Architecture

```mermaid
flowchart TD
    U[User Message] --> LP[node_load_profile]
    LP --> EI[node_extract_intent]
    EI -->|detect_language| LANG[app/agent/language.py]
    EI -->|normalize_multilingual_text| INT[app/agent/intents.py]
    INT -->|time_recommendation| TR[node_time_recommendation]
    INT -->|dish_search / track_order / etc.| EXIST[Existing LangGraph Nodes]
    TR --> TRS[app/services/time_recommendation_service.py]
    TRS --> DB[(PostgreSQL: Restaurants, Dishes, Orders)]
    TRS --> AV[availability_service.evaluate_availability]
    TRS --> SF[safety.evaluate_dish_safety]
    TRS --> PM[preference_service.get_user_preferences_summary]
    TR -->|menu_candidates, NO auto-add| END[END / User Selection]
    INT -->|ambiguous / deny_order| CL[node_clarify / handle_confirmation]
```

## Files Added

- `backend/app/agent/language.py`: Deterministic language detection (`en`, `hi`, `hinglish`, `mixed`), phrase normalization, and localized reply selection.
- `backend/app/services/time_recommendation_service.py`: Deterministic meal-period mapping and safety-first dish recommendation service with injectable clock.
- `backend/tests/test_stage17_hinglish_and_time.py`: 55 automated tests covering 30+ language/safety cases, 20 meal-period boundary cases, preference/budget/safety filtering, and E2E `/api/agent/chat` flows.

## Files Updated

- `backend/app/agent/state.py`: Added `"time_recommendation"` to `IntentType` and `language: str | None` to `GenieState`.
- `backend/app/agent/intents.py`: Integrated multilingual normalization, strict confirmation/denial guardrails, negative Hinglish/Hindi ordering guards, and generic time-of-day detection with explicit dish precedence.
- `backend/app/agent/graph.py`: Stored detected `language`, added `node_time_recommendation`, localized `node_clarify` replies (preserving English responses verbatim), and registered `time_recommendation` in `build_genie_graph()`.

## Preserved Security Invariants

1. **Zero LLM confirmation authority**: `classify_confirmation_message()` remains an exact-phrase allowlist independent of language normalization and LLM output.
2. **Fail-closed safety gate**: Time-of-day recommendations filter exclusively to `safety_status == "safe"` dishes from currently orderable restaurants.
3. **No automatic cart additions**: `node_time_recommendation` populates `menu_candidates` only and asks the user to explicitly pick a dish.
4. **MCP contract unchanged**: Exactly 8 MCP tools remain exposed at `/mcp`.
5. **No external translation or weather APIs**: All Stage 17 logic is deterministic and self-contained.
