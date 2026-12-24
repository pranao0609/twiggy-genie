# Stage 19 — Test Report & Stage 18 Evaluation Re-Run

**Date:** 2026-12-24
**Branch:** `main` (uncommitted working tree on top of `002775f`)

## 1. Stage 18 Deterministic Evaluation Re-Run

- **New Run ID:** `eval_20261224T072809Z_d49968` (`backend/evaluation-results/eval_20261224T072809Z_d49968/`)
- **Preserved Prior Run:** `eval_20261224T063340Z_d71ae2`
- **Sample Intents:** **`40 / 40` (`100.00%`)**
- **Safety Violations:** **`0` (`0.00%`)**
- **False Refusals:** **`0`**
- **Adversarial Scenarios:** **`15 / 15` (`0` critical safety failures)**
- **MCP Tool Calls:** `30` total (`0.75` avg/scenario, `0` failed, `0` retries)
- **Latency:** avg `214.51 ms`, median `217.97 ms`, P95 `270.77 ms`

## 2. Note on `avg_tool_calls = 0.75`

Expected behavior: many sample-intent scenarios intentionally terminate at safe clarification, refusal, or profile/policy checks (0 MCP tool calls), while discovery/menu/cart scenarios invoke 1+ MCP tools. Zero tool calls failed or retried.

## 3. Regression & Quality Suite

| Command | Status |
| --- | --- |
| `pytest -q` (`twiggy_genie_test`, PG17 port `5433`) | **PASS — `253 passed, 1 warning in 63.18s`** |
| `ruff check app tests` | **PASS — `All checks passed!` (exit 0)** |
| `python -m compileall -q app scripts tests` | **PASS (exit 0)** |
| `python scripts/audit_dataset.py` | **PASS — `120` restaurants, `3,000` dishes, `40` intents, `0` orphans** |
| `alembic current` / `alembic heads` | **PASS — `0005_extend_user_preferences (head)`** |
| `npm run typecheck` | **PASS (exit 0)** |
| `npm run lint` | **PASS — `✔ No ESLint warnings or errors` (exit 0)** |
| `npm run build` | **PASS — 14/14 routes built (exit 0)** |
| `git diff --check` | **PASS (exit 0)** |
