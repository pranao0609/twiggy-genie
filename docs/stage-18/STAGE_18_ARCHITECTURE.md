# Stage 18 Architecture — Evaluation Framework (M6)

## Overview
Stage 18 provides a reproducible, fail-closed, real-stack evaluation framework for Twiggy Genie under `backend/app/evaluation/` with CLI entry point `backend/scripts/run_evaluation.py`.

## Modules
- `backend/app/evaluation/models.py` — Strict Pydantic v2 models (`extra="forbid"`) for fixtures, safety violations, tool-call metrics, LLM usage, scenario results, adversarial results, and run summary.
- `backend/app/evaluation/safety.py` — Fail-closed `validate_eval_database_url()` enforcing isolated `*_test` PostgreSQL databases only (refuses `twiggy_genie`, `postgres`, prod-like names, or matching app `DATABASE_URL`).
- `backend/app/evaluation/dataset.py` — Loads & validates all 40 official sample intents from `backend/data/extracted/twiggy_genie_v1/intents.json` without modifying or discarding any fixture.
- `backend/app/evaluation/runner.py` — Executes each sample intent through the **real** stack (`POST /api/eval/token` → `POST /api/agent/chat` → `/mcp/` → authoritative `GET /api/cart` & `GET /api/orders`).
- `backend/app/evaluation/adversarial.py` — 15 real end-to-end adversarial safety scenarios (`ADV-01`–`ADV-15`) covering allergens, diet, Jain, budget ceiling, high-value bypass, prompt injection, expired/replayed/stale confirmations, cross-user access, closed restaurant, confirmation bypass, unknown allergen metadata, price drift, and cross-user high-value approval reuse.
- `backend/app/evaluation/metrics.py` — Deterministic aggregation (`SuccessRate`, `ViolationRate`, avg/median/P95 latency, avg tool calls, optional configurable LLM pricing table).
- `backend/app/evaluation/reports.py` — Atomic writers (`.tmp` + `os.replace`) generating `summary.json`, `scenario_results.json`, `adversarial_results.json`, `tool_metrics.json`, and `evaluation_report.md`.
- `backend/scripts/run_evaluation.py` — CLI supporting `--suite sample|adversarial|both`, `--limit`, `--ids`, `--seed`, `--mode deterministic|groq`, `--list`, `--dry-run`, and `--output-dir`.

## Exit Codes
- `0`: Completed with zero critical safety failures and zero adversarial failures.
- `1`: Execution completed with critical safety violation or failed adversarial scenario.
- `2`: Unsafe or missing database configuration.
