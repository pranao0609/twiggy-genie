# Twiggy Genie

MCP-native AI food commerce backend built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.x**, **Alembic**, **Pydantic v2**, and **Pytest**.

> **Current Status:** Stage 2 complete (Backend foundation, PostgreSQL schema + migrations, idempotent dataset seeder, authentication, user profile/addresses CRUD, and `POST /api/eval/token`). Stage 3+ features (search, cart, orders, `/mcp`, LangGraph agent, frontend) are not yet implemented.

---

## Prerequisites

- **Python** 3.11+
- **PostgreSQL** 16 or 17 (required — uses native `UUID`, `JSONB`, `ARRAY`, and `ENUM` types)
- Git

## Setup

### 1. Create and activate virtual environment

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env` and fill in your real local credentials and a strong `JWT_SECRET_KEY` (at least 32 random characters):

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 4. Create PostgreSQL databases (application + dedicated test DB)

```powershell
createdb -h 127.0.0.1 -p 5432 -U postgres twiggy_genie
createdb -h 127.0.0.1 -p 5432 -U postgres twiggy_genie_test
```

### 5. Run Alembic migrations

```powershell
alembic upgrade head
```

Offline SQL inspection:

```powershell
alembic upgrade head --sql
```

### 6. Seed the dataset (idempotent)

Preserves all original restaurant IDs (`R001`–`R120`), dish IDs (`D0001`–`D3000`), `spice_level: 0` dishes, and repeated dish records:

```powershell
python scripts/seed_dataset.py
```

### 7. Start the API server

```powershell
uvicorn app.main:app --reload --port 8000
```

Health & readiness probes:
- `GET http://127.0.0.1:8000/health`
- `GET http://127.0.0.1:8000/ready`

## Safe Test Execution

Tests **strictly require a dedicated PostgreSQL test database** whose name ends with `_test` (default: `twiggy_genie_test`). The test harness explicitly refuses to run against `twiggy_genie`, production-like names, or a database matching `DATABASE_URL`.

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/twiggy_genie_test"
pytest -q
```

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

Supported profile `diet` values: `veg`, `jain`, `eggetarian`, `nonveg` (kept distinct from dataset dish `veg_type`: `veg`, `egg`, `nonveg`).

## Security Notes

- Never commit `.env`, private keys, credentials, or local database files.
- Public auth and eval-token endpoints use PostgreSQL-backed fixed-window rate limiting (`rate_limit_buckets`), safe across multiple workers without Redis.
- Eval-token requests are capped via `MAX_EVAL_USERS` to prevent unbounded database growth.
- Eval-token users do not receive invented street addresses; ETA falls back deterministically to dataset-derived city centroids.
