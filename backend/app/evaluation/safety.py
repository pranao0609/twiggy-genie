"""Database safety guard for Stage 18 evaluation runs (fail-closed)."""

from __future__ import annotations

from sqlalchemy.engine import make_url

FORBIDDEN_DB_NAMES = frozenset({"twiggy_genie", "postgres", "template0", "template1"})


def validate_eval_database_url(url: str, app_database_url: str | None = None) -> str:
    """Refuse to run evaluation writes against anything except an isolated `*_test` PostgreSQL DB."""
    if not url or not url.strip():
        raise RuntimeError("Evaluation database URL must not be empty.")

    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        raise RuntimeError(f"Evaluation database must be PostgreSQL, got {parsed.drivername!r}.")

    db_name = (parsed.database or "").strip().lower()
    if not db_name:
        raise RuntimeError("Evaluation database URL must include an explicit database name.")

    if db_name in FORBIDDEN_DB_NAMES:
        raise RuntimeError(f"Refusing to run evaluation against forbidden database {db_name!r}.")

    if "prod" in db_name or "production" in db_name:
        raise RuntimeError(f"Refusing to run evaluation against production-like database {db_name!r}.")

    if not db_name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run evaluation against {db_name!r}: database name must end with '_test'."
        )

    if app_database_url:
        app_parsed = make_url(app_database_url)
        app_db_name = (app_parsed.database or "").strip().lower()
        if app_db_name and app_db_name == db_name:
            raise RuntimeError(
                f"Refusing to run evaluation: URL database {db_name!r} matches application DATABASE_URL."
            )

    return url
