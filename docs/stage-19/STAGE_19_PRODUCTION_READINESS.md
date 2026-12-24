# Stage 19 — Production Configuration Readiness (Stage 20 Prerequisites)

**Date:** 2026-12-24
**Target Hosting Architecture:** Render with managed PostgreSQL 17 (not deployed during Stage 19)

## Checklist

| Area | Status | Notes / Action for Stage 20 |
| --- | --- | --- |
| `DATABASE_URL` & Alembic migrations | **READY** | Alembic head is `0005_extend_user_preferences (head)`. Run `alembic upgrade head` in Render release/pre-deploy command. |
| `JWT_SECRET_KEY` (>= 32 chars) | **READY** | Enforced by Pydantic settings validator (`min_length=32`). Generate a unique production secret in Render. |
| `GROQ_API_KEY` secret management | **READY** | Backend-only; absent from frontend bundles and Git. Configure in Render secret manager. |
| `ALLOWED_ORIGINS` (CORS) | **ACTION NEEDED** | Update from localhost defaults to the deployed HTTPS frontend origin. |
| `MCP_ALLOWED_HOSTS` | **ACTION NEEDED** | Add the deployed Render backend hostname. |
| `/mcp/` trailing-slash behavior | **VERIFIED** | `POST /mcp` returns `307` redirect to `/mcp/`; document clients to connect directly to `https://<DOMAIN>/mcp/`. |
| Health check endpoint | **READY** | `GET /health` → `200 {"status":"ok"}` (`avg 2.8 ms`). |
| Frontend `NEXT_PUBLIC_API_URL` | **ACTION NEEDED** | Set to the deployed HTTPS backend URL at build time on Render/Vercel. |
| Frontend `next` dependency advisory | **ACTION NEEDED** | Upgrade `next` (`15.2.8` → `15.5.31`) to clear 3 `npm audit` advisories (1 critical, 2 high) and re-run build/QA. |
| Deployment manifest (`Dockerfile` / `render.yaml`) | **ACTION NEEDED** | Not yet created; add in Stage 20 when authorizing deployment. |
| Production startup command | **READY** | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
