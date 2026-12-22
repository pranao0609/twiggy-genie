# Twiggy Genie

MCP-native AI food-ordering assistant built for the **India AI Open Round 2 — AI Engineer (Build)** competition.

> **Current Status:** Stages 0–5 complete in a clean `frontend/` + `backend/` monorepo (dataset audit, system architecture, PostgreSQL 17 backend foundation, Alembic migrations through `0004_revoked_tokens`, dataset seeder, Argon2id auth, server-side logout, user profiles, `POST /api/eval/token`, Restaurant & Menu Catalogue API `M2`, Ruff lint setup, and Next.js frontend with live backend health check). Stage 6+ features (carts, orders, `/mcp` tools, LangGraph agent) are not yet implemented.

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

## Known Limitations

- Stage 6+ features (carts, orders, `/mcp` Streamable HTTP tools, LangGraph agent) are not yet implemented.
- `X-Forwarded-For` first-hop IP extraction in rate limiting requires a trusted reverse proxy in production to overwrite spoofed client headers.
- Automated TTL cleanup for expired `is_eval_user = true` accounts is not yet scheduled (bounded by `MAX_EVAL_USERS`).
