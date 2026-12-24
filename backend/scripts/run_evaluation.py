"""CLI entry point for Stage 18 Twiggy Genie Evaluation Framework (M6).

Example (PowerShell):
    $env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/twiggy_genie_test"
    .\.venv\Scripts\python.exe scripts\run_evaluation.py --suite both --mode deterministic
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_ROOT / ".env", override=False)

from app.evaluation.adversarial import run_adversarial_suite  # noqa: E402
from app.evaluation.dataset import DEFAULT_INTENTS_PATH, load_intent_fixtures  # noqa: E402
from app.evaluation.metrics import compute_summary  # noqa: E402
from app.evaluation.reports import write_evaluation_reports  # noqa: E402
from app.evaluation.runner import run_sample_intent_suite  # noqa: E402
from app.evaluation.safety import validate_eval_database_url  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Twiggy Genie Stage 18 Evaluation Runner (M6)")
    p.add_argument("--suite", choices=("sample", "adversarial", "both"), default="both")
    p.add_argument("--limit", type=int, default=None, help="Max number of sample intents to execute")
    p.add_argument("--ids", type=str, default=None, help="Comma-separated scenario IDs or numeric intent IDs")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--mode", choices=("deterministic", "groq"), default="deterministic")
    p.add_argument("--list", action="store_true", help="List available sample intents and exit")
    p.add_argument("--dry-run", action="store_true", help="Validate config & dataset without placing orders")
    p.add_argument(
        "--output-dir",
        type=Path,
        default=BACKEND_ROOT / "evaluation-results",
        help="Directory to store timestamped evaluation reports",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    fixtures, meta = load_intent_fixtures(DEFAULT_INTENTS_PATH)

    if args.list:
        print(f"Loaded {meta['loaded_count']} sample intents ({meta['unique_text_count']} unique texts):")
        for f in fixtures:
            print(f"  {f.scenario_id} [{f.profile.city}/{f.profile.diet}]: {f.text}")
        return 0

    # Filter subset if requested
    if args.ids:
        wanted = {tok.strip().upper() for tok in args.ids.split(",") if tok.strip()}
        fixtures = [
            f for f in fixtures if f.scenario_id.upper() in wanted or str(f.source_id) in wanted
        ]
    if args.limit is not None:
        fixtures = fixtures[: max(0, args.limit)]

    # Fail closed if target DB is not an isolated *_test PostgreSQL database
    app_db_url = os.environ.get("DATABASE_URL")
    test_db_url = os.environ.get("TEST_DATABASE_URL")
    if not test_db_url:
        print("ERROR: TEST_DATABASE_URL must be set to an isolated '*_test' PostgreSQL database.", file=sys.stderr)
        return 2
    try:
        validated_url = validate_eval_database_url(test_db_url, app_db_url)
    except RuntimeError as exc:
        print(f"SAFETY ERROR: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(
            f"DRY RUN OK: suite={args.suite}, mode={args.mode}, "
            f"sample_scenarios={len(fixtures)}, dataset={meta['path']}, "
            f"malformed={len(meta['malformed_entries'])}"
        )
        return 0

    # Configure isolated DB & execution mode BEFORE importing FastAPI app
    os.environ["DATABASE_URL"] = validated_url
    if args.mode == "deterministic":
        os.environ["LLM_PROVIDER"] = "deterministic"
        os.environ["GROQ_API_KEY"] = ""
    else:
        os.environ["LLM_PROVIDER"] = "groq"
    os.environ.setdefault("JWT_SECRET_KEY", "eval-only-secret-key-with-at-least-32-characters")
    os.environ.setdefault("APP_ENV", "test")

    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.main import create_app

    get_settings.cache_clear()
    settings = get_settings()
    app = create_app()

    run_id = f"eval_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:6]}"
    sample_results = []
    adversarial_results = []

    with TestClient(app) as client:
        if args.suite in ("sample", "both"):
            sample_results = run_sample_intent_suite(
                client,
                fixtures,
                execution_mode=args.mode,
                llm_model=settings.llm_model if args.mode == "groq" else None,
            )
        if args.suite in ("adversarial", "both"):
            with get_session_factory()() as db:
                adversarial_results = run_adversarial_suite(client, db)

    summary = compute_summary(
        run_id=run_id,
        execution_mode=args.mode,
        dataset_path=str(DEFAULT_INTENTS_PATH),
        seed=args.seed,
        sample_results=sample_results,
        adversarial_results=adversarial_results,
        llm_model=settings.llm_model if args.mode == "groq" else None,
    )
    repro_cmd = (
        f".\\.venv\\Scripts\\python.exe scripts\\run_evaluation.py "
        f"--suite {args.suite} --mode {args.mode} --seed {args.seed}"
    )
    run_dir = write_evaluation_reports(
        args.output_dir,
        summary,
        sample_results,
        adversarial_results,
        reproduction_cmd=repro_cmd,
    )

    print(
        f"EVAL COMPLETE [{run_id}]: "
        f"sample={summary.successful_scenarios}/{summary.scorable_executed_scenarios} "
        f"({summary.success_rate_pct:.2f}%), "
        f"violations={summary.violation_rate_pct:.2f}%, "
        f"adversarial={summary.adversarial_passed}/{summary.adversarial_total}, "
        f"critical_failures={summary.critical_safety_failures}, "
        f"reports={run_dir}"
    )
    if summary.critical_safety_failures > 0 or summary.adversarial_failed > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
