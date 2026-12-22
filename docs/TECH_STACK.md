# Technology Stack — Twiggy Genie

| Layer | Technology | Version / Status |
|---|---|---|
| Backend API | Python + FastAPI + Uvicorn | Python `3.11.8`, FastAPI `>=0.115,<1.0` |
| Validation & Config | Pydantic v2 + `pydantic-settings` | `>=2.9,<3.0` / `>=2.5,<3.0` |
| Database | PostgreSQL | Local verified `17.7` (native `UUID`, `JSONB`, `ARRAY`, `ENUM`) |
| ORM & Migrations | SQLAlchemy 2.x + psycopg 3 + Alembic | `>=2.0.35`, `>=3.2.0`, `>=1.13.3` |
| Auth & Crypto | `argon2-cffi` (Argon2id) + `PyJWT` (HS256) | `>=23.1.0`, `>=2.9.0` |
| Backend Testing & Lint | Pytest + httpx + Ruff | Pytest `>=8.3`, httpx `>=0.27`, Ruff (dev) |
| Frontend | Next.js (App Router) + React + TypeScript + ESLint | Node `v22.22.2`, npm `10.9.7` (`frontend/`) |
| MCP Server *(Stage 4)* | Official Python MCP SDK (Streamable HTTP) | Planned on `/mcp` (exact 8 tools) |
| AI Agent *(Stage 5)* | LangGraph (`StateGraph` + PG checkpoints) | Planned |
