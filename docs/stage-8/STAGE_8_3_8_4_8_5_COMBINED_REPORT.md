# Stages 8.3 + 8.4 + 8.5 Combined Implementation Report (M5)

**Date:** 2026-12-22
**Branch:** `main` (base commit `d0830d6 feat: implement stage 8.2 allergen safety engine`)
**Scope:** Stages 8.3 (Budget), 8.4 (Trust / Prompt-Injection), and 8.5 (Authorization). Stage 8.6 and Stage 9 were NOT started.

---

## 1. Files Created and Modified

| Stage | Status | File |
| :--- | :--- | :--- |
| 8.3 | Created | `backend/app/policy/budget_policy.py` |
| 8.3 | Created | `backend/tests/test_stage8_3_budget_policy.py` (14 tests) |
| 8.3 | Created | `docs/stage-8/STAGE_8_3_IMPLEMENTATION_REPORT.md` |
| 8.4 | Created | `backend/app/policy/trust_policy.py` |
| 8.4 | Created | `backend/tests/test_stage8_4_trust_policy.py` (12 tests) |
| 8.4 | Created | `docs/stage-8/STAGE_8_4_IMPLEMENTATION_REPORT.md` |
| 8.5 | Created | `backend/app/policy/authorization_policy.py` |
| 8.5 | Modified | `backend/app/services/profile_service.py` |
| 8.5 | Created | `backend/tests/test_stage8_5_authorization_policy.py` (3 tests) |
| 8.5 | Created | `docs/stage-8/STAGE_8_5_IMPLEMENTATION_REPORT.md` |
| Combined | Created | `docs/stage-8/STAGE_8_3_8_4_8_5_COMBINED_REPORT.md` |

## 2. Cross-Stage Architecture & Isolation Verification

- **No duplicated policy logic:**
  - `budget_policy.py` reuses `CartPricingResult` from `app.services.pricing_service` and `HighValueApproval` from `app.db.models`.
  - `trust_policy.py` keeps structured fields (`TrustedRestaurantFields`) strictly separate from untrusted free text and omits `description` from MCP projections.
  - `authorization_policy.py` builds strictly on `User` from `app.auth.dependencies` and is reused by `profile_service.py`.
- **No LLM dependencies:** All three modules are pure, deterministic, and synchronous.
- **Prior stages preserved:** Stage 8.1 dietary and Stage 8.2 fail-closed allergen policies remain untouched and passing.
- **Stage boundaries respected:** No `engine.py` (Stage 8.6), no order confirmation/placement endpoints (Stage 9), no MCP tools, no Genie agent, no frontend edits, no migrations, no new dependencies, no dataset changes, and no auto-commit/push.

## 3. Verification Summary (isolated `twiggy_genie_test`, PostgreSQL 17.7, port `5433`)

- `python -m compileall -q app alembic scripts tests` — passed (exit 0)
- `python -m ruff check app scripts tests` — `All checks passed!`
- `python scripts/audit_dataset.py` — passed (120 restaurants, 3,000 dishes, 40 intents, 9 closed, 430 `spice_level=0`, 875 empty `allergens`, 93 fish-named missing `fish` tag, 64 `Bhel Puri` missing `gluten` tag, 2 duplicate pairs, 8 injected restaurant IDs)
- `python -m pytest -q` — **`157 passed, 1 warning`** (14 Stage 8.3 + 12 Stage 8.4 + 3 Stage 8.5 + 128 prior tests; only the pre-existing `StarletteDeprecationWarning` for `httpx`)
- `git diff --check` — passed (exit 0)

Scratch PostgreSQL 17 cluster was stopped cleanly after test execution.
