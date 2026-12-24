# Stage 19 — Manual QA Summary

**Date:** 2026-12-24

## 1. Automated & Scripted Real-Server Workflows Executed

- **Auth, Profile & Onboarding:** Verified in prior live Chrome QA session against `twiggy_genie_test` (`POST /api/auth/signup`, `/onboarding`, session persistence, logout, protected redirect, re-login).
- **MCP 8-Tool Streamable HTTP (`http://127.0.0.1:8000/mcp/`):**
  - `POST /mcp` → `307` redirect to `/mcp/`.
  - Missing/invalid Bearer → `401`.
  - Exact 8 tools discovered & exercised end-to-end (`R017`/`D0401`, ₹343).
  - Invalid & reused confirmations rejected (`CONFIRMATION_ALREADY_USED`).
  - Cross-user isolation verified (`0` cart items, `ORDER_NOT_FOUND`, `CONFIRMATION_INVALID`).
- **High-Value (`R004`/`D0076` × 10 = ₹3,430) & Concurrency:**
  - Missing approval rejected (`422`), wrong total rejected (`409`), exact total approved, concurrent race `[201, 409]`, replay rejected (`409`), DB count `1`.
- **Stage 18 Deterministic Evaluation Re-Run (`eval_20261224T072809Z_d49968`):**
  - `40/40` sample intents (`100.00%`), `0.00%` constraint violations, `0` false refusals, `15/15` adversarial passed, `0` critical safety failures.
  - Previous run `eval_20261224T063340Z_d71ae2` preserved intact.

## 2. Browser Visual QA Status (Current Post-Redesign Build)

- **Status:** **BLOCKED** — Chrome remote debugging (`DevToolsActivePort`) was unavailable during this Stage 19 pass.
- Prior pre-redesign live browser screenshots remain saved under `docs/final-verification/frontend/`.
- Post-redesign screenshot folder `docs/final-verification/frontend-redesign/` is created and ready for capture once Chrome remote debugging is enabled (`chrome://inspect/#remote-debugging`).
