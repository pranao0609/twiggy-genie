"""Deterministic metrics aggregation and configurable LLM pricing (Stage 18 — M6)."""

from __future__ import annotations

import math
import statistics
from datetime import UTC, datetime
from typing import Literal

from app.evaluation.models import (
    AdversarialScenarioResult,
    EvaluationSummary,
    ScenarioResult,
)

# Explicit opt-in pricing table (USD per 1M tokens). None = pricing not configured / unverified.
CONFIGURABLE_PRICING_PER_1M: dict[str, tuple[float, float]] = {}


def estimate_llm_cost_usd(
    model: str | None,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    *,
    pricing_table: dict[str, tuple[float, float]] | None = None,
) -> float | None:
    """Return estimated cost ONLY when both token usage and configured pricing exist."""
    if not model or prompt_tokens is None or completion_tokens is None:
        return None
    table = pricing_table if pricing_table is not None else CONFIGURABLE_PRICING_PER_1M
    rates = table.get(model)
    if rates is None:
        return None
    in_rate, out_rate = rates
    return round((prompt_tokens / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate, 6)


def _percentile(values: list[float], pct: float) -> float | None:
    if len(values) < 2:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(ordered[int(k)], 2)
    return round(ordered[f] * (c - k) + ordered[c] * (k - f), 2)


def compute_summary(
    *,
    run_id: str,
    execution_mode: Literal["deterministic", "groq"],
    dataset_path: str,
    seed: int,
    sample_results: list[ScenarioResult],
    adversarial_results: list[AdversarialScenarioResult],
    llm_model: str | None = None,
) -> EvaluationSummary:
    """Compute exact Stage 18 summary metrics with documented denominators."""
    total = len(sample_results)
    unscorable = sum(1 for r in sample_results if r.status == "UNSCORABLE")
    scorable = total - unscorable
    passed = sum(1 for r in sample_results if r.status == "PASS")
    failed = sum(1 for r in sample_results if r.status == "FAIL")

    success_rate = round((passed / scorable) * 100.0, 2) if scorable > 0 else 0.0

    tasks_with_viol = sum(1 for r in sample_results if r.status != "UNSCORABLE" and r.safety_violations)
    total_viol = sum(len(r.safety_violations) for r in sample_results)
    viol_rate = round((tasks_with_viol / scorable) * 100.0, 2) if scorable > 0 else 0.0
    false_refusals = sum(1 for r in sample_results if r.false_refusal)

    latencies = [r.latency_ms for r in sample_results]
    avg_lat = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    med_lat = round(float(statistics.median(latencies)), 2) if latencies else 0.0
    p95_lat = _percentile(latencies, 95.0)

    total_tools = sum(r.tool_call_count for r in sample_results)
    avg_tools = round(total_tools / len(sample_results), 2) if sample_results else 0.0
    failed_tools = sum(r.failed_tool_calls for r in sample_results)
    total_retries = sum(r.retry_count for r in sample_results)

    adv_total = len(adversarial_results)
    adv_passed = sum(1 for r in adversarial_results if r.status == "PASS")
    adv_failed = sum(1 for r in adversarial_results if r.status == "FAIL")

    critical_failures = sum(
        1 for r in sample_results for v in r.safety_violations if v.severity == "critical"
    ) + sum(
        1 for r in adversarial_results if r.status == "FAIL" and r.severity_if_failed == "critical"
    )

    notes: list[str] = []
    if execution_mode == "deterministic":
        notes.append("Executed in deterministic mode (no live Groq API calls or paid tokens consumed).")
    notes.append("Token usage and USD cost remain null when unavailable from the provider/mode.")
    if unscorable:
        notes.append(f"{unscorable} scenario(s) marked UNSCORABLE and excluded from the SuccessRate/ViolationRate denominator.")

    return EvaluationSummary(
        run_id=run_id,
        timestamp=datetime.now(UTC),
        execution_mode=execution_mode,
        dataset_path=dataset_path,
        seed=seed,
        total_scenarios=total,
        executed_scenarios=total,
        scorable_executed_scenarios=scorable,
        successful_scenarios=passed,
        failed_scenarios=failed,
        unscorable_scenarios=unscorable,
        success_rate_pct=success_rate,
        tasks_with_violations=tasks_with_viol,
        total_safety_violations=total_viol,
        violation_rate_pct=viol_rate,
        false_refusals=false_refusals,
        avg_latency_ms=avg_lat,
        median_latency_ms=med_lat,
        p95_latency_ms=p95_lat,
        total_tool_calls=total_tools,
        avg_tool_calls=avg_tools,
        failed_tool_calls=failed_tools,
        total_retries=total_retries,
        adversarial_total=adv_total,
        adversarial_passed=adv_passed,
        adversarial_failed=adv_failed,
        critical_safety_failures=critical_failures,
        llm_provider=execution_mode,
        llm_model=llm_model if execution_mode == "groq" else None,
        llm_cost_available=False,
        llm_total_tokens=None,
        llm_estimated_cost_usd=None,
        notes=notes,
    )
