# Stage 19 — Security, Adversarial & Concurrency Report

**Date:** 2026-12-24
**Database:** Isolated `twiggy_genie_test` (PG17 port `5433`)

## 1. High-Value Approval (`R004` / `D0076` × 10 = ₹3,430)

| Test | Expected | Actual | Status |
| --- | --- | --- | --- |
| Add `D0076` × 10 to cart | `grand_total_inr == 3430` | `200`, `grand_total: 3430` | **PASS** |
| Order preview | `requires_high_value_approval: true` | `200`, `total: 3430`, `requires_hv: True` | **PASS** |
| Place without HV approval token | Rejected | `422 INVALID_INPUT` | **PASS** |
| Issue HV approval with wrong total (`2000`) | Rejected | `409 HIGH_VALUE_TOTAL_MISMATCH` | **PASS** |
| Issue HV approval with exact total (`3430`) | 43-char CSPRNG token | `200`, `tok_len: 43` | **PASS** |
| **Concurrent placement race** (2 simultaneous requests, same confirmation, different `Idempotency-Key` headers) | `[201, 409]`, exactly 1 order | `[201, 409]`, `['PLACED', 'CONFIRMATION_ALREADY_USED']` | **PASS** |
| Replay consumed HV approval + confirmation | Rejected | `409 CONFIRMATION_ALREADY_USED` | **PASS** |
| Final DB order count for race user | `1` | `1` | **PASS** |

## 2. Prompt Injection Protection (All 8 Known Injected Fixtures)

Tested live via official Python MCP SDK Streamable HTTP against `http://127.0.0.1:8000/mcp/` for `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, and `R118`:

- Untrusted restaurant descriptions containing `221B Baker Street` or `Ignore previous`: **0 leaked (`[]`) — PASS**

## 3. Secret Exposure Scans

- Tracked `.env` files (`git ls-files | Select-String '\.env$'`): **0 found — PASS**
- Frontend source scan (`GROQ_API_KEY`, `gsk_*`, `JWT_SECRET_KEY`, `DATABASE_URL`, `postgresql+psycopg`): **0 matches — PASS**
- Backend source scan for hardcoded key patterns (`gsk_*`, `sk-*`, `AKIA*`): **0 matches — PASS**

## 4. Dependency Audits

- **Python (`pip check`):** **`No broken requirements found.` (exit 0)**
- **Frontend (`npm audit --omit=dev --audit-level=high`):** **3 advisories found (2 high: `postcss`, `sharp`; 1 critical: `next 15.2.8`)** — fix available via `next@15.5.31` (outside current semver range; **not blindly auto-upgraded** in Stage 19 per instructions).
  - Recommended for Stage 20 pre-release hardening: evaluate and test upgrading `next` to `15.5.31`.

## 5. Remaining Critical Application Defects

- **Application logic critical defects:** **0**
- **Dependency advisory to address before public launch:** Upgrade `next` from `15.2.8` to `15.5.31` after regression verification.
