# Stage 20.5 — Render Backend Startup Fix (`ModuleNotFoundError: No module named 'langgraph'`)

**Date:** 2026-12-24
**Repository:** `https://github.com/pranao0609/twiggy-genie` (branch `main`)

---

## 1. Root Cause

`backend/Dockerfile` installs dependencies from `backend/requirements.txt`, which was stale from Stage 2 and **missing runtime packages** already declared in `backend/pyproject.toml`:

| Package | Status in Old `requirements.txt` | Status in `pyproject.toml` | Impact |
| --- | --- | --- | --- |
| `langgraph>=0.3.0,<1.0.0` | **MISSING** | Declared | Immediate crash on startup: `ModuleNotFoundError: No module named 'langgraph'` |
| `mcp==1.30.0` | **MISSING** | Pinned (`StrictFastMCP`) | Would have crashed next on `import app.main` |
| `python-dotenv>=1.0.0,<2.0.0` | **MISSING** | Used by `alembic/env.py` | Required for Alembic `.env` loading |
| `tzdata>=2024.1` | **MISSING** | Needed on `python:3.11-slim` | Required for `ZoneInfo("Asia/Kolkata")` on Linux slim images |
| `pytest>=8.3.0,<9.0.0` | Present (dev-only) | In `[project.optional-dependencies].dev` | Removed from production `requirements.txt` |

**Transitive resolution confirmed:** `langgraph==0.6.11` requires `langgraph-checkpoint<4.0.0,>=2.1.0` (installed `3.0.1`), so `from langgraph.checkpoint.memory import MemorySaver` resolves cleanly.

## 2. Changes Made

1. [`backend/requirements.txt`](file:///d:/twiggy-genie/backend/requirements.txt): Added `python-dotenv>=1.0.0,<2.0.0`, `mcp==1.30.0`, `langgraph>=0.3.0,<1.0.0`, `tzdata>=2024.1`; removed dev-only `pytest`. Existing version constraints preserved verbatim.
2. [`backend/.dockerignore`](file:///d:/twiggy-genie/backend/.dockerignore): Added to ensure `.env`, `.env.*`, `.venv/`, caches, logs, `evaluation-results/`, and `tests/` never enter the Docker build context.
3. No application code, database schema, Neon DB data, or Render billing plan was modified.

## 3. Verification Results

| Check | Status | Result |
| --- | --- | --- |
| `from langgraph.checkpoint.memory import MemorySaver` | **PASS** | `InMemorySaver` |
| `import app.main` | **PASS** | `Twiggy Genie API` |
| `langgraph-checkpoint` transitive dep | **PASS** | `langgraph-checkpoint==3.0.1` (`>=2.1.0,<4.0.0`) |
| `ruff check app tests` | **PASS** | `All checks passed!` (exit 0) |
| `git diff --check` | **PASS** | exit 0 |
| Local Docker image build (`docker info`) | **BLOCKED** | Docker Desktop Linux engine daemon is not running locally (`npipe:////./pipe/dockerDesktopLinuxEngine` not found); Render will execute the Docker build directly on push. |
| Live Render redeploy & `GET /health` | **PENDING** | Awaiting Render rebuild from pushed commit; verify `GET https://<RENDER_HOST>/health` → `200 {"status":"ok"}` once Render completes deploy. |

## 4. Safety Confirmations
- Neon database untouched (no migrations or seeds re-run).
- Render stays strictly on **Free ($0)**.
- Zero secrets staged, printed, or committed.
- `backend/.env.example` (unrelated local edit) left unstaged.
