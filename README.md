# Twiggy Genie

MCP-native AI food-ordering assistant built for the **India AI Open Round 2 — AI Engineer (Build)** competition.

> **Current Status:** **LIVE in production ($0 stack)** — Frontend on [Vercel Hobby](https://twiggy-genie-two-alpha.vercel.app/), Backend + MCP (`/mcp/`) on [Render Free](https://twiggy-genie-a9sq.onrender.com/health), PostgreSQL on Neon Free (`120` restaurants, `3,000` dishes, `0` orphans). `260` backend tests passing, `40/40` Stage 18 deterministic eval (`0.00%` violations, `15/15` adversarial), `38` redesigned UI screenshots, `7/7` live browser-to-Groq turns correlated.

---

## Quick Test Token (For Evaluators & MCP Clients)

Create a fresh isolated evaluation user and obtain a Bearer JWT usable on both REST (`/api/*`) and MCP (`/mcp/`):

```bash
curl -s -X POST https://twiggy-genie-a9sq.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```

Response: `{"token":"<JWT>"}`

Connect any Streamable HTTP MCP client to **`https://twiggy-genie-a9sq.onrender.com/mcp/`** with header `Authorization: Bearer <JWT>`. (Note: `POST /mcp` without trailing slash returns `307` redirecting to `/mcp/`.)

---

## Feature Status Matrix

| Feature | Status |
| --- | --- |
| M1 Authentication, profiles, addresses, `/api/eval/token` | **Implemented & verified live** |
| M2 Commerce API, search, ETA, menus, carts, orders, simulator | **Implemented & verified live** |
| M3 Exact 8 MCP tools over Streamable HTTP (`/mcp/`, Bearer auth) | **Implemented & verified live** |
| M4 LangGraph Genie agent (Groq `openai/gpt-oss-120b` + deterministic fallback) | **Implemented & verified** |
| M5 Dietary, allergen, budget (`quantity × price`), prompt-injection & high-value (`> ₹2,000`) guardrails | **Implemented & verified** |
| M6 Evaluation framework (`eval_20261226T062828Z_81baeb`) | **40/40 (100%), 0% violations, 15/15 adversarial, 0.75 avg tool calls, 214.5 ms avg latency, cost `null` (deterministic)** |
| G1 SSE streaming replies & tool trace | **Implemented & verified** |
| G2 Persistent preference memory | **Implemented & verified** |
| G3 Live order tracking SSE (`Last-Event-ID` replay) | **Implemented & verified** |
| Bonus: Hinglish & Devanagari Hindi support | **Implemented & verified** |
| Bonus: Time-of-day recommendations (`Asia/Kolkata`) | **Implemented & verified** |
| Bonus: Voice ordering / Group ordering / Weather recommendations | **Not implemented** |

## Documentation Links

- **System Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **Demo Walkthrough & Pitch Script:** [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md)
- **REST API Reference:** [docs/API.md](docs/API.md)
- **MCP Setup (Inspector, Cursor, Claude Desktop):** [docs/MCP_SETUP.md](docs/MCP_SETUP.md)
- **Security & Guardrails:** [docs/SECURITY.md](docs/SECURITY.md)
- **Evaluation Report (M6):** [docs/EVALUATION.md](docs/EVALUATION.md)
- **Environment Reference:** [.env.example](.env.example)
- **GitHub Repository:** https://github.com/pranao0609/twiggy-genie
- **Stage 20 Audit & Deployment Readiness:** [`docs/final-verification/`](docs/final-verification/)

## Public Deployment Status ($0 Zero-Cost Architecture)
- **Target Architecture:**
  - **Frontend:** Vercel Hobby (Next.js `15.5.31`) — [`frontend/vercel.json`](frontend/vercel.json)
  - **Backend + MCP (`/mcp/`):** Render Free (FastAPI Docker) — [`render.free.yaml`](render.free.yaml) + [`backend/Dockerfile`](backend/Dockerfile)
  - **Database:** Neon Free (PostgreSQL 17 serverless, `sslmode=require`)
  - **LLM:** Groq API free tier (`openai/gpt-oss-120b`, backend-only)
  - *(Paid always-on Render Blueprint preserved separately at [`render.yaml`](render.yaml).)*
- **Free-Tier Notice:** Render Free spins down after ~15 minutes of inactivity (typical cold start 30–60s) and Neon Free scales compute to zero when idle. **24/7 uninterrupted uptime is not guaranteed on free tiers.**
- **Production URLs:**
  - **Backend Health:** https://twiggy-genie-a9sq.onrender.com/health (**verified live `200 OK`**)
  - **Public MCP Endpoint (Streamable HTTP + Bearer JWT):** `https://twiggy-genie-a9sq.onrender.com/mcp/` (**verified live — exact 8 tools, auth, isolation, confirmation & prompt-injection stripping PASS**)
  - **Frontend (Vercel Hobby):** https://twiggy-genie-two-alpha.vercel.app/ (**live**)

## AI Tools Usage Log
- Built iteratively with AI coding assistance for architecture drafting, test authoring, UI refinement, and documentation verification; all code, database migrations, security policies, and live tests were executed and validated against isolated PostgreSQL 17 and live Groq API calls.

---

## Repository Structure

```text
twiggy-genie/
├── frontend/               # Next.js 15 App Router frontend (independent package.json)
├── backend/                # FastAPI modular monolith backend (independent pyproject.toml)
│   ├── app/                # api, auth, core, db, schemas, services
│   ├── alembic/            # Alembic migrations (0001 -> 0002 -> 0003 -> 0004)
│   ├── scripts/            # audit_dataset.py (read-only), seed_dataset.py (idempotent)
│   ├── tests/              # Pytest suite strictly isolated to *_test PostgreSQL DB
│   ├── data/
│   │   ├── raw/            # Preserved raw dataset archive
│   │   └── extracted/      # Extracted v1 dataset (R001-R120, D0001-D3000, 40 intents)
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── .env.example
├── docs/                   # Stage 0 & Stage 1 specs, data flow, security, tech stack
├── .github/                # Future CI/CD workflows
├── .gitignore
├── ARCHITECTURE.md         # Root architecture entry point
└── README.md
```

## Architecture & Documentation

- **System Architecture Overview:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **Quick References:** [docs/DATA_FLOW.md](docs/DATA_FLOW.md) · [docs/SECURITY.md](docs/SECURITY.md) · [docs/TECH_STACK.md](docs/TECH_STACK.md)
- **Stage 0 (Dataset & Requirements Audit):** [`docs/stage-0/`](docs/stage-0/)
- **Stage 1 (Detailed ADRs, ER, MCP, Threat Model):** [`docs/stage-1/`](docs/stage-1/)

## Technology Stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.x, psycopg 3, Alembic, Pydantic v2, `argon2-cffi`, `PyJWT`
- **Database:** PostgreSQL 16/17 (native `UUID`, `JSONB`, `ARRAY`, `ENUM`)
- **Frontend:** Next.js 15 (App Router), React 19, TypeScript 5, ESLint 9
- **Tooling:** Pytest, httpx, Ruff

---

## Prerequisites

- **Python** 3.11+
- **PostgreSQL** 16 or 17
- **Node.js** 20+ (verified with `v22.22.2`) & **npm** (verified with `10.9.7`)
- Git

---

## Local Setup (Windows PowerShell)

### 1. Backend virtual environment & dependencies

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install ruff
```

### 2. Configure backend environment

Copy `backend/.env.example` to `backend/.env` and set your PostgreSQL URL and a strong random `JWT_SECRET_KEY` (≥32 chars):

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 3. Create PostgreSQL databases

```powershell
createdb -h 127.0.0.1 -p 5432 -U postgres twiggy_genie
createdb -h 127.0.0.1 -p 5432 -U postgres twiggy_genie_test
```

### 4. Run Alembic migrations

`backend/alembic/env.py` automatically loads `backend/.env` and safely escapes `%` in URL-encoded passwords:

```powershell
python -m alembic upgrade head
python -m alembic current
```

### 5. Seed & audit dataset

Both scripts resolve `backend/data/` independently of the current working directory:

```powershell
python scripts/seed_dataset.py
python scripts/audit_dataset.py
```

### 6. Start the backend

From `backend/`:

```powershell
uvicorn app.main:app --reload --port 8000
```

- **Health check:** `http://127.0.0.1:8000/health`
- **Readiness check:** `http://127.0.0.1:8000/ready`
- **Swagger API docs (dev):** `http://127.0.0.1:8000/docs`

### 7. Set up and start the frontend

Open a second PowerShell terminal from the repository root:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000` (or `http://127.0.0.1:3000`). The landing page performs a live health check against `${NEXT_PUBLIC_API_URL}/health`.

---

## Genie intent fallback

Set `LLM_PROVIDER=groq` and add `GROQ_API_KEY` to the backend environment or local `backend/.env`. Both Groq models use this key. Add `GEMINI_API_KEY` to enable Google as a backup. Restart the backend after changing settings. Keep keys out of frontend variables and source control.

Genie tries these options in order until it gets a valid intent.

1. Groq primary (`LLM_MODEL=openai/gpt-oss-120b`)
2. Groq secondary (`GROQ_FALLBACK_MODEL=openai/gpt-oss-20b`)
3. Google Gemini (`GEMINI_MODEL=gemini-3.1-flash-lite`)
4. Local deterministic parser

Missing keys skip the corresponding provider. To disable a backup, leave its model setting empty. When Gemini is enabled and Groq is unavailable or returns invalid output, Google receives the current message and a flag indicating whether confirmation is pending. Set `LLM_PROVIDER=deterministic` to keep intent parsing entirely local.

With multiple models configured, Genie divides `LLM_TIMEOUT_SECONDS` between them and tries each once. A single Groq model retains the existing `LLM_MAX_RETRIES` behavior. The fallback covers classification only. It never retries cart or order actions.

## Testing, Linting & Build Commands

### Backend (from `backend/`)

```powershell
python -m compileall -q app alembic scripts tests
python -m ruff check app scripts tests
python -m alembic current
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/twiggy_genie_test"
python -m pytest -q
```

> **Safety Guard:** `backend/tests/conftest.py` strictly refuses to run destructive test setup/cleanup against `twiggy_genie`, `postgres`, production-like names, or any database matching `DATABASE_URL`. The test DB name must end with `_test`.

### Frontend (from `frontend/`)

```powershell
npm run lint
npm run typecheck
npm run build
```

---

## Exact Evaluation Token Contract

```http
POST /api/eval/token
Content-Type: application/json

{"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}
```

Response (`200 OK`):

```json
{"token": "<jwt_bearer_token>"}
```

Supported profile `diet` values: `veg`, `jain`, `eggetarian`, `nonveg` (kept distinct from dish `veg_type`: `veg`, `egg`, `nonveg`).

---

## Security Notes

- Never commit `backend/.env`, `frontend/.env.local`, private keys, credentials, or local database files.
- Never place secrets in `NEXT_PUBLIC_*` environment variables.
- Passwords are hashed with Argon2id; JWTs require `sub`, `exp`, `iat`, and `jti`.
- Server-side logout (`POST /api/auth/logout`) revokes JWT `jti` identifiers in PostgreSQL (`revoked_tokens`); raw access tokens are never stored.
- Allergen normalization maps common plural forms and aliases (e.g., `peanuts` → `peanut`, `tree nuts` → `tree_nut`) consistently across signup, profile updates, and `POST /api/eval/token`.
- Public auth and eval-token endpoints use PostgreSQL-backed multi-worker safe rate limiting (`rate_limit_buckets`) and `MAX_EVAL_USERS` capping.
- Structured JSON logs redact `password`, `token`, `secret`, `authorization`, `api_key`, `confirmation_id`, and `Bearer ...` headers.
- Restaurant `description` text contains 8 known prompt-injection payloads and must remain excluded from model-facing MCP outputs in Stage 4+.

## Catalogue API Endpoints (Stage 5 — `M2`)

All catalogue endpoints accept optional Bearer authentication (invalid, expired, revoked, or malformed non-Bearer `Authorization` headers return `401`).

- `GET /api/restaurants` — search/filter/sort/paginate (`only_open=true` filters by `is_orderable`)
- `GET /api/restaurants/{restaurant_id}` — single restaurant detail + availability + ETA
- `GET /api/restaurants/{restaurant_id}/availability` — exact `Asia/Kolkata` availability status (`?at_time=...`)
- `GET /api/restaurants/{restaurant_id}/menu` — restaurant menu with safety & allergen metadata statuses
- `GET /api/restaurants/{restaurant_id}/dishes/{dish_id}` — single dish detail (cross-restaurant ID returns `404`)

## Test Logins & Dataset Instructions

- **Test accounts (no hardcoded production passwords):**
  - **Web UI:** Sign up directly at https://twiggy-genie-two-alpha.vercel.app/signup with any email, password (`≥ 8` chars), city, and dietary profile (`veg`, `jain`, `eggetarian`, or `nonveg`).
  - **Automated API / MCP evaluations:** Call `POST https://twiggy-genie-a9sq.onrender.com/api/eval/token` (see snippet at top of README) to create an isolated user and receive a fresh Bearer JWT usable on both REST and `/mcp/`.
- **Dataset download:** https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip (`120` restaurants, `3,000` dishes, `40` sample intents; extract into `backend/data/extracted/twiggy_genie_v1/`, then run `python scripts/seed_dataset.py` and `python scripts/audit_dataset.py`).

## Known Limitations

- **Free-tier cold starts:** Render Free spins down after ~15 minutes idle (30–60s cold start) and Neon Free scales compute to zero when idle (~1–3s wake). Continuous 24/7 zero-latency uptime is not guaranteed on free tiers.
- **Unimplemented bonus features:** Voice ordering, group ordering via shared links, and weather-based suggestions are not implemented (Hinglish, Devanagari Hindi, and time-of-day recommendations are implemented and verified).
- **Transitive build-time advisory:** `postcss <=8.5.22` remains under Next.js `15.5.31` (mitigated as build-time CSS processing only; full clear requires breaking major Next.js 16).
- **External GUI client screenshots:** Live production `/mcp/` is verified end-to-end via the official Python MCP SDK (`Streamable HTTP`); interactive Cursor and Claude Desktop GUI screenshots were not captured in this environment.
- `X-Forwarded-For` first-hop IP extraction in rate limiting requires a trusted reverse proxy in production to overwrite spoofed client headers.
- Automated TTL cleanup for expired `is_eval_user = true` accounts is not yet scheduled (bounded by `MAX_EVAL_USERS`).
