# Stage 20.1 — Pre-Deployment Audit

**Date:** 2026-12-24
**Repository:** `D:\twiggy-genie` (`origin`: `https://github.com/pranao0609/twiggy-genie.git`, branch `main`)
**Current HEAD:** `002775f` (`feat: implement stage 15 preference memory`) + uncommitted verified Stages 16–19.1.1 work

## 1. Git & Security Audit
- **Commit history:** `21` commits spanning `2026-12-22` to `2026-12-23`.
- **Secrets / `.env` in Git history:** **`0`** files matched `.env`, `.env.local`, `.pem`, `.key`, `.dump`, or `.sql`.
- **Uncommitted changes preserved:** All Stage 16, 17, 18, 19, 19.1, 19.1.1, and frontend redesign work remains intact.
- **GitHub visibility / creation date:** Requires manual check in GitHub web UI (`gh` CLI not installed); push authorization required before publishing uncommitted work.

## 2. Stack & Dependency Audit
- **Backend:** Python `3.11.8`, FastAPI, SQLAlchemy 2.x, Alembic (`0005_extend_user_preferences (head)`), `mcp` Streamable HTTP, `pip check` clean (`0` broken requirements).
- **Frontend:** Next.js **`15.5.31`**, React `19.0.0`, TypeScript `^5.7.0`, `typecheck`/`lint`/`build` exit `0`.
- **Remaining dependency advisory:** `postcss <=8.5.22` (1 high + 1 moderate transitive under Next.js 15; mitigated as build-time CSS processing only; full clear requires breaking major `next@16.5.3`).

## 3. Infrastructure & CLI Readiness
- **Render CLI (`render`):** Not installed.
- **GitHub CLI (`gh`):** Not installed.
- **Docker (`docker.exe`):** Installed.
- **Created in Stage 20:**
  - [`render.yaml`](file:///d:/twiggy-genie/render.yaml) (Blueprint for PostgreSQL 17 + FastAPI Docker Web Service + Next.js Node Web Service)
  - [`backend/Dockerfile`](file:///d:/twiggy-genie/backend/Dockerfile) (non-root Python 3.11-slim image)
  - [`.env.example`](file:///d:/twiggy-genie/.env.example), [`docs/API.md`](file:///d:/twiggy-genie/docs/API.md), [`docs/MCP_SETUP.md`](file:///d:/twiggy-genie/docs/MCP_SETUP.md), [`docs/EVALUATION.md`](file:///d:/twiggy-genie/docs/EVALUATION.md)

## 4. Estimated Render Monthly Cost (Continuous Availability Through 31 January 2027)
| Resource | Plan | Approx. Monthly Cost (USD) | Spins Down? |
| --- | --- | --- | --- |
| `twiggy-genie-db` (PostgreSQL 17) | `basic-256mb` | ~$7/mo | No (persistent managed DB) |
| `twiggy-genie-backend` (FastAPI Docker) | `starter` | ~$7/mo | No (always-on) |
| `twiggy-genie-frontend` (Next.js Node 22) | `starter` | ~$7/mo | No (always-on) |
| **Estimated Total** | | **~$21/mo** | **Continuous uptime** |

*(Exact Render pricing should be confirmed on Render's billing screen prior to provisioning.)*
