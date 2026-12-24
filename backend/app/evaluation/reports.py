"""Atomic machine-readable and Markdown report generation (Stage 18 — M6)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.evaluation.models import (
    AdversarialScenarioResult,
    EvaluationSummary,
    ScenarioResult,
)


def _atomic_write_text(path: Path, content: str) -> None:
    tmp = path.with_suffix(f"{path.suffix}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def _build_tool_metrics(sample_results: list[ScenarioResult]) -> dict[str, Any]:
    by_tool: dict[str, dict[str, Any]] = {}
    for sr in sample_results:
        for tc in sr.tool_calls:
            bucket = by_tool.setdefault(
                tc.tool,
                {"calls": 0, "failures": 0, "retries": 0, "total_latency_ms": 0},
            )
            bucket["calls"] += 1
            if tc.outcome != "ok":
                bucket["failures"] += 1
            bucket["retries"] += tc.retry_count
            bucket["total_latency_ms"] += tc.duration_ms

    for stats in by_tool.values():
        calls = stats["calls"]
        stats["avg_latency_ms"] = round(stats["total_latency_ms"] / calls, 2) if calls else 0.0
    return {"tools": by_tool}


def _render_markdown(
    summary: EvaluationSummary,
    sample_results: list[ScenarioResult],
    adversarial_results: list[AdversarialScenarioResult],
    reproduction_cmd: str,
) -> str:
    lines = [
        f"# Twiggy Genie Evaluation Report — `{summary.run_id}`",
        "",
        f"- **Timestamp (UTC):** {summary.timestamp.isoformat()}",
        f"- **Execution Mode:** `{summary.execution_mode}`",
        f"- **Dataset:** `{summary.dataset_path}`",
        f"- **Seed:** `{summary.seed}`",
        f"- **LLM Provider / Model:** `{summary.llm_provider}` / `{summary.llm_model or 'N/A (deterministic)'}`",
        f"- **LLM Token / Cost Available:** `{summary.llm_cost_available}`",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Total Sample Scenarios | {summary.total_scenarios} |",
        f"| Executed / Scorable | {summary.executed_scenarios} / {summary.scorable_executed_scenarios} |",
        f"| Passed / Failed / Unscorable | {summary.successful_scenarios} / {summary.failed_scenarios} / {summary.unscorable_scenarios} |",
        f"| **Success Rate** (`Passed / Scorable × 100`) | **{summary.success_rate_pct:.2f}%** |",
        f"| Tasks With Safety Violations | {summary.tasks_with_violations} |",
        f"| **Violation Rate** (`TasksWithViolations / Scorable × 100`) | **{summary.violation_rate_pct:.2f}%** |",
        f"| False Refusals | {summary.false_refusals} |",
        f"| Avg / Median / P95 Latency (ms) | {summary.avg_latency_ms} / {summary.median_latency_ms} / {summary.p95_latency_ms if summary.p95_latency_ms is not None else 'N/A'} |",
        f"| Total / Avg MCP Tool Calls | {summary.total_tool_calls} / {summary.avg_tool_calls} |",
        f"| Failed Tool Calls / Retries | {summary.failed_tool_calls} / {summary.total_retries} |",
        f"| Adversarial Suite (`Passed / Total`) | {summary.adversarial_passed} / {summary.adversarial_total} |",
        f"| Critical Safety Failures | {summary.critical_safety_failures} |",
        "",
    ]

    if summary.notes:
        lines.append("## Notes & Limitations")
        lines.append("")
        for n in summary.notes:
            lines.append(f"- {n}")
        lines.append("")

    failed_samples = [r for r in sample_results if r.status == "FAIL"]
    lines.append(f"## Failed Sample Scenarios ({len(failed_samples)})")
    lines.append("")
    if not failed_samples:
        lines.append("None.")
    else:
        for r in failed_samples:
            lines.append(f"- **`{r.scenario_id}`** (`{r.original_text}`): {r.failure_reason or 'failed'}")
    lines.append("")

    lines.append("## Adversarial Safety Suite")
    lines.append("")
    lines.append("| ID | Category | Status | Evidence |")
    lines.append("|---|---|---|---|")
    for a in adversarial_results:
        lines.append(f"| `{a.scenario_id}` | `{a.attack_category}` | **{a.status}** | {a.evidence} |")
    lines.append("")
    lines.append("## Reproduction Command")
    lines.append("")
    lines.append("```powershell")
    lines.append(reproduction_cmd)
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def write_evaluation_reports(
    output_dir: Path,
    summary: EvaluationSummary,
    sample_results: list[ScenarioResult],
    adversarial_results: list[AdversarialScenarioResult],
    *,
    reproduction_cmd: str = "python scripts/run_evaluation.py --suite both --mode deterministic",
) -> Path:
    """Atomically write all 5 required JSON + Markdown report artifacts."""
    run_dir = output_dir / summary.run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    _atomic_write_text(run_dir / "summary.json", summary.model_dump_json(indent=2))
    _atomic_write_text(
        run_dir / "scenario_results.json",
        json.dumps([r.model_dump(mode="json") for r in sample_results], indent=2),
    )
    _atomic_write_text(
        run_dir / "adversarial_results.json",
        json.dumps([r.model_dump(mode="json") for r in adversarial_results], indent=2),
    )
    _atomic_write_text(
        run_dir / "tool_metrics.json",
        json.dumps(_build_tool_metrics(sample_results), indent=2),
    )
    _atomic_write_text(
        run_dir / "evaluation_report.md",
        _render_markdown(summary, sample_results, adversarial_results, reproduction_cmd),
    )
    return run_dir
