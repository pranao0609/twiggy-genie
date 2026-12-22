# STAGE 3 & STAGE 4 COMPLETION AUDIT — Twiggy Genie (Gaps Closed)

**Original Audit Date:** December 22, 2026  
**Gaps Closed Date:** December 22, 2026  
**Database Verified:** Isolated PostgreSQL 17.7 (`twiggy_genie_test`, port `5433`, zero mutation to application DB)  
**Current Alembic Revision:** `0004_revoked_tokens (head)`  
**ER Diagram PNG:** `docs/stage-3-4/database_schema.png` (`2600x1780`, `288,019` bytes, all `18` tables)

---

## 1. Resolution of Every Original Audit Gap

| Gap | Original Priority | Resolution | Verification Status |
|---|---|---|---|
| **Allergen plural/alias mismatch** (`"peanuts"` vs `"peanut"`) | **Critical** | Added [backend/app/core/allergens.py](file:///D:/twiggy-genie/backend/app/core/allergens.py) with conservative canonical alias mapping (`peanuts`/`groundnut` → `peanut`, `tree nuts`/`tree-nut`/`treenut` → `tree_nut`, `eggs` → `egg`, `milk`/`lactose` → `dairy`, `wheat` → `gluten`, `soya`/`soybean` → `soy`, `prawns`/`shrimp`/`crab`/`lobster` → `shellfish`, `fish`/`fishes` → `fish`). Unknown values are lowercased and whitespace-collapsed only. Wired into signup, profile PATCH, and `POST /api/eval/token`. | **VERIFIED COMPLETE** |
| **No server-side JWT logout / revocation** | **Required** | Added `RevokedToken` ORM model (`jti CHAR(32) PK`, `user_id FK`, `expires_at`, `revoked_at`), Alembic migration `0004_revoked_tokens`, `require: ["sub", "exp", "iat", "jti"]`, reusable `authenticate_bearer_token(token, db)` helper in `dependencies.py` (checks `revoked_tokens` by `jti`), and `POST /api/auth/logout` storing only `jti` + opportunistic expired cleanup. Works identically for interactive and eval tokens. | **VERIFIED COMPLETE** |
| **Missing DB constraint & auth security tests** | **Required** | Added [backend/tests/test_stage3_4_gaps.py](file:///D:/twiggy-genie/backend/tests/test_stage3_4_gaps.py) covering: allergen normalization unit + API tests, logout & revocation isolation, tampered JWT signature, missing/invalid `sub`, `$argon2id$` hash check, PG `jain_friendly` CHECK, `spice_level` bounds (`-1`/`6`), `orders > ₹2,000` CHECK (both invalid & valid with `high_value_approval_id`), duplicate `(order_id, to_status)` UNIQUE constraint, and signup/login `429` rate limits. | **VERIFIED COMPLETE** |
| **Missing `database_schema.png` ER diagram** | **Required** | Generated crisp landscape [database_schema.png](file:///D:/twiggy-genie/docs/stage-3-4/database_schema.png) directly from SQLAlchemy `Base.metadata`, including all **18** tables (`16` domain + `revoked_tokens [OP]` + `rate_limit_buckets [OP]`) and visually inspected. Existing Mermaid `docs/stage-1/ER_DIAGRAM.md` retained. | **VERIFIED COMPLETE** |
| **Reusable `authenticate_bearer_token` helper for future `/mcp`** | **Optional** | Extracted cleanly in `backend/app/auth/dependencies.py` so future Streamable HTTP `/mcp` middleware shares identical JWT + revocation verification. | **VERIFIED COMPLETE** |
| **Single-item `GET/PATCH /api/addresses/{id}`** | **Optional** | Deferred (not required for Stage 4 exit criteria; list/create/delete + default switching already verified). | **OPTIONAL / DEFERRED** |

---

## 2. Files Created & Modified

- **Created:**
  - `backend/app/core/allergens.py`
  - `backend/alembic/versions/0004_add_revoked_tokens.py`
  - `backend/tests/test_stage3_4_gaps.py`
  - `docs/stage-3-4/database_schema.png`
- **Modified:**
  - `backend/app/schemas/auth.py` (delegates `_normalize_allergens` to shared helper)
  - `backend/app/db/models.py` (added `RevokedToken`)
  - `backend/app/auth/security.py` (added `jti` to required JWT claims)
  - `backend/app/auth/dependencies.py` (extracted `authenticate_bearer_token`, added `get_current_auth`, checks `revoked_tokens`)
  - `backend/app/services/auth_service.py` (added `revoke_token`)
  - `backend/app/api/auth.py` (added `POST /api/auth/logout`)
  - `backend/tests/conftest.py` (cleans `revoked_tokens` on isolated test DB)
  - `backend/tests/test_stage2_db_and_seed.py` (added `revoked_tokens` to `EXPECTED_TABLES`)
  - `README.md` (updated migration range, server-side logout & allergen normalization notes)
  - `docs/stage-3-4/STAGE_3_4_COMPLETION_AUDIT.md` (this report)

---

## 3. Verified Results

- **Migration Revision:** `0004_revoked_tokens (head)` (upgraded cleanly from `0003_rate_limit_buckets`)
- **Dataset Counts (unchanged):** `120` restaurants (`9` closed), `3,000` dishes (`430` `spice_level=0`, `875` empty `allergens`, `93` fish-named missing `fish` tag), `40` intents
- **Python Compile:** `python -m compileall -q app alembic scripts tests` → exit `0`
- **Ruff Check:** `python -m ruff check app scripts tests` → `All checks passed!` (after removing duplicate `logout` definition)
- **Pytest:** **`49 passed, 1 warning`** (37 existing + 12 new Stage 3/4 gap tests; exact `POST /api/eval/token` response `{"token": "..."}`, user isolation, logout revocation, and DB constraints all passing)
- **Frontend:** Unchanged (no shared API contract breaks on existing endpoints).

---

## 4. Remaining Blockers / Notes

- **No blockers for Stage 5** (Catalog API, Search, ETA, Cart, Orders & `/mcp` Streamable HTTP).
- Remember to keep `description` excluded from model-facing MCP outputs and enforce fish-name hard blocks + empty-allergen warnings in the Stage 5 policy layer.
- Do not proceed to Stage 5 until explicitly approved.
