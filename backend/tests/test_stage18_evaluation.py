"""Stage 18 unit & integration tests for the Evaluation Framework (M6)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.evaluation.adversarial import run_adversarial_suite
from app.evaluation.dataset import load_intent_fixtures
from app.evaluation.metrics import compute_summary, estimate_llm_cost_usd
from app.evaluation.models import ScenarioResult, ToolCallMetric
from app.evaluation.reports import write_evaluation_reports
from app.evaluation.runner import run_sample_intent_suite
from app.evaluation.safety import validate_eval_database_url
from scripts.run_evaluation import main as eval_cli_main


def test_stage18_dataset_loader_and_safety_guard(tmp_path: Path) -> None:
    fixtures, meta = load_intent_fixtures()
    assert meta["loaded_count"] == 40
    assert len(fixtures) == 40
    assert meta["malformed_entries"] == []
    assert meta["unique_text_count"] >= 10
    assert fixtures[0].scenario_id == "INT-001"
    assert fixtures[0].source_id == 1

    # Duplicate / malformed detection without crashing
    bad_file = tmp_path / "bad_intents.json"
    bad_file.write_text(
        json.dumps(
            [
                {"id": 1, "profile": {"diet": "veg", "city": "Pune"}, "text": "hello", "expect": {}},
                {"id": 1, "profile": {"diet": "veg", "city": "Pune"}, "text": "dup", "expect": {}},
                {"bad": "entry"},
            ]
        ),
        encoding="utf-8",
    )
    loaded_bad, bad_meta = load_intent_fixtures(bad_file)
    assert len(loaded_bad) == 1
    assert len(bad_meta["malformed_entries"]) == 2

    # Fail-closed database safety guard
    for unsafe_url in (
        "postgresql+psycopg://u:p@localhost:5432/twiggy_genie",
        "postgresql+psycopg://u:p@localhost:5432/postgres",
        "postgresql+psycopg://u:p@localhost:5432/twiggy_prod",
        "postgresql+psycopg://u:p@localhost:5432/random_db",
        "sqlite:///tmp/test.db",
    ):
        try:
            validate_eval_database_url(unsafe_url)
            raise AssertionError(f"Expected unsafe URL rejection for {unsafe_url}")
        except RuntimeError:
            pass

    # Valid isolated test URL allowed when distinct from app DB
    ok_url = "postgresql+psycopg://u:p@localhost:5433/twiggy_genie_test"
    assert (
        validate_eval_database_url(ok_url, "postgresql+psycopg://u:p@localhost:5432/twiggy_genie")
        == ok_url
    )


def test_stage18_metrics_cost_and_atomic_reports(tmp_path: Path) -> None:
    # Missing pricing / tokens -> returns None (never invents cost)
    assert estimate_llm_cost_usd("openai/gpt-oss-120b", 1000, 200) is None
    assert estimate_llm_cost_usd("openai/gpt-oss-120b", None, 200) is None
    assert (
        estimate_llm_cost_usd(
            "openai/gpt-oss-120b",
            1_000_000,
            500_000,
            pricing_table={"openai/gpt-oss-120b": (0.2, 0.8)},
        )
        == 0.6
    )

    samples = [
        ScenarioResult(
            scenario_id="INT-001",
            source_id=1,
            original_text="order biryani",
            profile_summary={"diet": "veg"},
            expected_constraints={},
            execution_path="test",
            status="PASS",
            latency_ms=100.0,
            tool_calls=[ToolCallMetric(tool="search_restaurants", duration_ms=50, outcome="ok")],
            tool_call_count=1,
        ),
        ScenarioResult(
            scenario_id="INT-002",
            source_id=2,
            original_text="something",
            profile_summary={"diet": "veg"},
            expected_constraints={},
            execution_path="test",
            status="FAIL",
            failure_reason="mismatch",
            latency_ms=300.0,
            tool_calls=[],
            tool_call_count=0,
        ),
        ScenarioResult(
            scenario_id="INT-003",
            source_id=3,
            original_text="ambiguous",
            profile_summary={"diet": "veg"},
            expected_constraints={},
            execution_path="test",
            status="UNSCORABLE",
            latency_ms=200.0,
        ),
    ]
    summary = compute_summary(
        run_id="unit_run_1",
        execution_mode="deterministic",
        dataset_path="intents.json",
        seed=42,
        sample_results=samples,
        adversarial_results=[],
    )
    assert summary.scorable_executed_scenarios == 2
    assert summary.unscorable_scenarios == 1
    assert summary.success_rate_pct == 50.0
    assert summary.violation_rate_pct == 0.0
    assert summary.avg_latency_ms == 200.0
    assert summary.median_latency_ms == 200.0
    assert summary.p95_latency_ms is not None
    assert summary.llm_cost_available is False

    run_dir = write_evaluation_reports(tmp_path, summary, samples, [])
    for fname in (
        "summary.json",
        "scenario_results.json",
        "adversarial_results.json",
        "tool_metrics.json",
        "evaluation_report.md",
    ):
        assert (run_dir / fname).exists()


def test_stage18_cli_list_dry_run_and_unsafe_db_exit(monkeypatch) -> None:
    assert eval_cli_main(["--list"]) == 0
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/twiggy_genie")
    assert eval_cli_main(["--dry-run"]) == 2
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5433/twiggy_genie_test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/twiggy_genie")
    assert eval_cli_main(["--dry-run", "--limit", "5"]) == 0


def test_stage18_live_test_stack_subset_and_adversarial_suite(
    client: TestClient,
    db_session: Session,
) -> None:
    fixtures, _ = load_intent_fixtures()
    sample_res = run_sample_intent_suite(client, fixtures[:5], execution_mode="deterministic")
    assert len(sample_res) == 5
    assert all(r.orders_placed == 0 for r in sample_res)

    adv_res = run_adversarial_suite(client, db_session)
    assert len(adv_res) == 15
    assert all(r.status == "PASS" for r in adv_res), [
        (r.scenario_id, r.evidence) for r in adv_res if r.status != "PASS"
    ]
