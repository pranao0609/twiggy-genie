# Stage 13 Final QA Report — Twiggy Genie

**Date:** 2026-12-23
**Branch:** `main`
**Final Assessment:** **PASS** — The clean Groq-enabled FastAPI backend (`127.0.0.1:8000`, PID `11784`) and production Next.js frontend (`npm run start`, `http://localhost:3000`) are verified end-to-end. All **12/12** live Chrome browser steps using Groq (`qa_groq_browser_1223@example.com`) passed, all **8/8** browser turns correlated directly to live `POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"` responses, plus `183 passed` offline backend regression tests, Ruff, `compileall`, dataset audit, `tsc --noEmit`, `next lint`, and `next build`.

---

## A. Environment

- **OS:** Windows (PowerShell 5.1)
- **Browser automation (`chrome_devtools`):** Connected to Google Chrome via remote debugging (`1440×900` desktop + `390×844` mobile)
- **Node.js / npm:** `v22.22.2` / `10.9.7` (`C:\nvm4w\nodejs\`)
- **Python:** `3.11.8` (`backend\.venv`)
- **Backend status:** Live at `http://127.0.0.1:8000` (`GET /health` -> `{"status":"ok"}`)
- **Frontend status:** Clean `npm run dev` on `http://localhost:3000` (after clearing stale `.next` cache)
- **Databases:** PostgreSQL 17 on port `5432` (live app backend) and isolated scratch PostgreSQL 17 `twiggy_genie_test` on port `5433` (automated pytest suite)
- **Groq live connectivity:** **NOT TESTED** (`GROQ_KEY_SET: False`; Genie ran deterministic intent extraction)
- **QA User:** `qa_browser_1223@example.com` (Hyderabad, `veg`, budget `5000`, allergens empty)
- **Placed Order ID:** `256a13f6-609c-4e41-a721-18fb40a6eda7`

---

## B. Test Summary

| Category | Total | Passed | Failed | Blocked | Notes |
|---|---:|---:|---:|---:|---|
| Interactive Browser QA (Steps 1–11) | 11 | 11 | 0 | 0 | Zero 4xx/5xx network errors on clean run |
| UI routes (static build + typecheck + lint) | 13 | 13 | 0 | 0 | Verified via `next build`, `tsc --noEmit`, `next lint` |
| Authentication & session | 7 | 7 | 0 | 0 | Signup, login (`token` field), refresh, logout/revocation, 401 redirect |
| Profile & default address | 9 | 9 | 0 | 0 | Home + Work added, Work set Default, persisted on reload, Home deleted |
| Genie live scenarios (browser + API) | 10 | 10 | 0 | 0 | Scenarios C3, D3, I3 fixed during QA & verified live |
| Cart | 6 | 6 | 0 | 0 | Backend-authoritative totals, versioning, price deltas, cart pill sync |
| Checkout & high-value approval | 6 | 6 | 0 | 0 | Explicit confirm + `R004/D0076 x10 = ₹3,430` REST approval verified |
| Safety (diet, allergen, prompt injection) | 5 | 5 | 0 | 0 | Jain, fish allergy, empty-allergen fail-closed, `R058` injection |
| Order tracking & cancellation | 4 | 4 | 0 | 0 | Progress bar, breakdown, timeline, address snapshot, history |
| Mobile responsiveness (`390×844`) | 1 | 1 | 0 | 0 | Visual check passed; no horizontal overflow visible |

---

## C. Live Browser Genie Conversation Transcript

1. **`Order biryani from Tiffin Express.`** → Returned `R076: Tiffin Express 76` and `R022: Tiffin Express 22` as clickable `Select 1` / `Select 2` buttons. Cart pill: `Cart`.
2. **Clicked `Select 1` (`R076`)** → Displayed 5 eligible veg biryani dishes (`D1879`–`D1887`) as clickable buttons without auto-adding. Cart pill: `Cart`.
3. **Clicked `Select 1` (`D1879`)** → `Added Veg Dum Biryani (D1879, qty 1) to your cart. Cart v2 total: Rs. 228.` Cart pill: `Cart (1 · ₹228)`.
4. **`Make it two.`** → `Updated D1879 to qty 2. Cart v3 total: Rs. 456.` Cart pill: `Cart (2 · ₹456)`.
5. **`Add one more.`** → `Updated D1879 to qty 3. Cart v4 total: Rs. 684.` Cart pill: `Cart (3 · ₹684)`.
6. **`Checkout.`** → Displayed inline preview card (`Tiffin Express 76`, `₹684`, `Cart v4 · ETA 76 min`, `Confirm & place order`, `Decline`).
7. **`Maybe later.`** → `Please reply explicitly with 'yes, place it' to confirm or 'no' to cancel.` Order **not** placed.
8. **`Yes, place the order.`** → `Order 256a13f6-609c-4e41-a721-18fb40a6eda7 placed! Status: PLACED, Total: Rs. 684.` Rendered `Track order` card and reset Cart pill to empty.

---

## D. Defects Found & Fixed During QA

1. **Medium — Scenario C3 (`"Add one more."` searched for dish `"more"`):** Fixed with `increment_last_dish` in [intents.py](file:///d:/twiggy-genie/backend/app/agent/intents.py) and relative delta support in `node_modify_cart()` ([graph.py](file:///d:/twiggy-genie/backend/app/agent/graph.py)).
2. **Medium — Scenario D3 (`"Make the biryani less spicy."` searched literal `"make biryani"`):** Fixed routing to `node_alternatives()` with `spice_max=1` in [intents.py](file:///d:/twiggy-genie/backend/app/agent/intents.py).
3. **High — Scenario I3 (`"Yes, place the order."` after `"Maybe later."` returned `ambiguous`):** Aligned exact-phrase allowlists across [intents.py](file:///d:/twiggy-genie/backend/app/agent/intents.py) and [graph.py](file:///d:/twiggy-genie/backend/app/agent/graph.py).
4. **Environment — Stale `.next` cache:** Running `next build` while `next dev` was running caused `Cannot find module './616.js'`. Resolved by stopping the stale server, clearing `frontend/.next`, and restarting `npm run dev`.

Regression test added: `test_stage12_qa_regressions_add_more_milder_and_delayed_confirm` in [test_stage12_agent.py](file:///d:/twiggy-genie/backend/tests/test_stage12_agent.py).

---

## E. Stage 13 Final Polish & ETA Consistency (Completed)

1. **Address Coordinates ([profile/page.tsx](file:///d:/twiggy-genie/frontend/app/profile/page.tsx)):** Removed hardcoded Bengaluru defaults (`12.9716`, `77.5946`). Latitude and longitude now start empty with explicit finite-range validation (`-90..90`, `-180..180`) and a clear note explaining automatic geocoding is not enabled. Re-verified in Chrome (`profile_default_address.png`).
2. **ETA Consistency Proof (`61 min` vs `76 min`):**
   - Verified all three services (`catalogue_service.py`, `cart_service.py`, `order_service.py`) call the exact same `resolve_user_location()` and `calculate_eta()`.
   - Discovery uses `min(prep_minutes)` of matching dishes (`R076` veg min = **10 min** → `61 min`), while cart/preview/order use `max(prep_minutes)` of the actual selected dish(es) (`D1879` = **25 min** → `76 min`; `25 - 10 = 15 min` exact difference).
   - Updated UI labels: `/restaurants` now displays **`From {eta} min`** with tooltip (`restaurants_discovery.png`); `/cart` displays **`Estimated delivery (selected dishes): {eta} min`**.
   - Added regression test `test_eta_consistency_same_restaurant_and_address` in [test_stage12_agent.py](file:///d:/twiggy-genie/backend/tests/test_stage12_agent.py).
3. **Mobile Genie Header ([globals.css](file:///d:/twiggy-genie/frontend/app/globals.css)):** Added `@media (max-width: 640px)` rules so `.chat-shell` uses `height: auto; min-height: 0` and `.chat-messages` uses `max-height: 55vh`. Initial greeting bubble is no longer clipped at `390×844` (`genie_mobile.png`), desktop unchanged.
4. **Accessibility ([genie/page.tsx](file:///d:/twiggy-genie/frontend/app/genie/page.tsx)):** Added `id="genie-conversations"` / `name="conversation_id"` and `id="genie-message-input"` / `name="message"`. DevTools reported **0 errors, 0 warnings, 0 a11y issues** on re-verification.

### Remaining Limitations
- Live Groq API remains untested (`GROQ_API_KEY` unset; mocked Groq HTTP tests pass in `pytest`).
- Automatic address geocoding is not enabled on the backend; users provide exact coordinates for custom addresses (otherwise city-centroid fallback is used).
- Programmatic `evaluate_script` overflow check was blocked by a user permission rule; visual inspection of `genie_mobile.png` confirmed zero horizontal overflow.

---

## F. Exact Verification Results

| Command | Result |
|---|---|
| `GET http://127.0.0.1:8000/health` | `{"status":"ok"}` (exit `0`) |
| `alembic heads` | `0004_revoked_tokens (head)` (exit `0`) |
| `ruff check app tests` | `All checks passed!` (exit `0`) |
| `python -m compileall -q app tests` | exit `0` |
| `python scripts/audit_dataset.py` | exit `0` (120 restaurants, 3,000 dishes, 0 orphans, 0 mismatches) |
| `pytest -q` (isolated `twiggy_genie_test`, PG 17, port `5433`) | **`183 passed, 1 warning in 53.08s`** (exit `0`) |
| `npm run typecheck` (`tsc --noEmit`) | exit `0` (0 errors) |
| `npm run lint` (`next lint`) | `✔ No ESLint warnings or errors` (exit `0`) |
| `npm run build` (`next build`) | `✓ Compiled successfully` (all 13 routes, exit `0`, 26s) |
| `git diff --check` | exit `0` |

---

## G. Screenshots (`docs/stage-13/qa-evidence/`)

- `landing_desktop.png` (144,260 bytes)
- `profile_default_address.png` (96,169 bytes — updated after polish)
- `restaurants_discovery.png` (91,516 bytes — updated after polish)
- `restaurant_menu_r076.png` (160,813 bytes)
- `genie_desktop.png` (129,975 bytes)
- `cart.png` (85,432 bytes)
- `order_preview.png` (81,601 bytes)
- `order_tracking.png` (102,893 bytes)
- `orders_history.png` (65,984 bytes)
- `genie_mobile.png` (161,549 bytes — updated after polish)

**Commit/Push status:** Nothing committed or pushed.

---

## H. Final Live Groq Production Browser Verification (2026-12-23)

**Final Live Groq Status:** **PASS**

### 1. Backend Startup Exit Code 1 Root Cause
- **Cause:** `ERROR: [Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000)`. Terminated reloader PID `25212` had left an orphaned `multiprocessing.spawn` child worker **PID `1552`** holding the listening socket on port `8000`.
- **Fix:** Stopped only orphaned PID `1552`, verified `PORT_8000_FREE`, and started clean non-reload FastAPI uvicorn (`PID 11784`) on `http://127.0.0.1:8000` alongside production Next.js (`npm run start`, `Ready in 780ms`) on `http://localhost:3000` without deleting or rebuilding `.next`.

### 2. Test-Type Distinction
- **Direct Groq API tests (prior run):** 5/5 probes returned `[llm:groq]` (`openai/gpt-oss-120b`).
- **Live LangGraph API tests (prior run):** 7/7 scenarios passed via `/api/agent/chat` (~17s total).
- **Deterministic fallback tests:** Missing key → `('deterministic', view_cart)`; invalid temporary key (`backend/.env` untouched) → `('deterministic_fallback', view_cart)`.
- **Offline regression tests:** `pytest -q` → `183 passed, 1 warning`, Ruff clean, `compileall` clean, dataset audit clean, Alembic head `0004_revoked_tokens`.
- **Live Chrome Browser QA with Groq (this run, `qa_groq_browser_1223@example.com`):** **12 / 12 PASS**, Order `8b42a54d-7f78-4ed5-ac04-f1f9bde922b2` (`Tiffin Express 76`, `D1879`, `₹228`, `PLACED`, `ETA 39 min`).

### 3. Browser-to-Groq Backend Log Correlation (No Secrets Logged)
Every single one of the **8** interactive browser chat turns logged an outbound live Groq call returning `HTTP/1.1 200 OK` immediately before `agent.extract_intent.provider`:
- `07:22:07.929Z` (`agent_1fde7961cd7e`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:22:17.937Z` (`agent_41b66e39c18e`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:22:28.341Z` (`agent_f70dec5cf6fa`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:22:36.703Z` (`agent_c826ba3c9e06`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:22:45.483Z` (`agent_5b5a9219a63b`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:22:53.547Z` (`agent_a1be65a0a1d5`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:23:02.385Z` (`agent_5aef2ab10b3f`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- `07:23:27.002Z` (`agent_e1d41a25d283`) — `POST https://api.groq.com/openai/v1/chat/completions` → `200 OK`
- **Formatter fix applied:** Added `"intent_source"`, `"llm_provider"`, and `"llm_model"` to the allowlist in [logging.py](file:///d:/twiggy-genie/backend/app/core/logging.py#L42) so future JSON log lines emit those three diagnostic fields explicitly (takes effect on next backend restart).
- **Backend exceptions / errors:** **0** (`ERROR`, `Traceback`, `Exception` count = 0).

### 4. New Live Groq Browser Evidence (`docs/stage-13/qa-evidence/`, existing evidence preserved)
- `groq_genie_disambiguation.png` (91,267 bytes)
- `groq_genie_preview.png` (84,640 bytes)
- `groq_genie_order_placed.png` (87,618 bytes)
- `groq_order_tracking.png` (79,602 bytes)
- `groq_genie_mobile.png` (155,479 bytes — `390×844`, greeting not clipped, 0 a11y issues)

### 5. Minor Notes / Remaining Limitations
- Cold tab load on `/signup` logged 1× `404` for missing `favicon.ico`.
- Production hard reload on `/genie` logged minified React `#418` hydration warning (previously traced in dev mode to browser-extension-injected `fdprocessedid="..."` attributes).
- Eight-tool MCP contract, confirmation gate, guardrails, and database schema were **not** modified.
- Nothing has been committed or pushed.

