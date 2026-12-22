"""Pytest fixtures strictly isolated to a dedicated PostgreSQL test database."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic.config import Config
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_ROOT = Path(__file__).resolve().parent.parent

# Load backend/.env before reading DATABASE_URL or TEST_DATABASE_URL without
# overriding explicitly supplied environment variables.
load_dotenv(BACKEND_ROOT / ".env", override=False)

FORBIDDEN_DB_NAMES = frozenset({"twiggy_genie", "postgres", "template0", "template1"})


def validate_test_database_url(url: str, app_database_url: str | None = None) -> str:
    """Validate that url strictly points to an isolated PostgreSQL test database.

    Refuses the application database (`twiggy_genie`), production-like names,
    any database matching `DATABASE_URL`, or any database not ending in `_test`.
    """
    if not url or not url.strip():
        raise RuntimeError("TEST_DATABASE_URL must not be empty.")

    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        raise RuntimeError(f"TEST_DATABASE_URL must be PostgreSQL, got driver {parsed.drivername!r}.")

    db_name = (parsed.database or "").strip().lower()
    if not db_name:
        raise RuntimeError("TEST_DATABASE_URL must include an explicit database name.")

    if db_name in FORBIDDEN_DB_NAMES:
        raise RuntimeError(f"Refusing to run destructive tests against forbidden database {db_name!r}.")

    if "prod" in db_name or "production" in db_name:
        raise RuntimeError(f"Refusing to run destructive tests against production-like database {db_name!r}.")

    if not db_name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run tests against database {db_name!r}: test database name must end with '_test'."
        )

    if app_database_url:
        app_parsed = make_url(app_database_url)
        app_db_name = (app_parsed.database or "").strip().lower()
        if app_db_name and app_db_name == db_name:
            raise RuntimeError(
                f"Refusing to run tests: TEST_DATABASE_URL database {db_name!r} matches application DATABASE_URL."
            )

    return url


# Save original app DATABASE_URL (from env or backend/.env) strictly for collision detection.
_ORIGINAL_APP_DATABASE_URL = os.environ.get("DATABASE_URL")
_RAW_TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if not _RAW_TEST_DATABASE_URL or not _RAW_TEST_DATABASE_URL.strip():
    raise RuntimeError(
        "TEST_DATABASE_URL is not configured. Set TEST_DATABASE_URL in backend/.env "
        "(or export it in your shell) pointing to a dedicated PostgreSQL database "
        "whose name ends with '_test' (for example, twiggy_genie_test)."
    )

TEST_DATABASE_URL = validate_test_database_url(_RAW_TEST_DATABASE_URL, _ORIGINAL_APP_DATABASE_URL)

# Point app settings at the validated test DB ONLY after validation passes.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test-only-secret-key-with-at-least-32-characters-length",
)
os.environ.setdefault("APP_ENV", "test")

from app.core.config import get_settings  # noqa: E402
from app.db.session import get_db, get_engine, get_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from scripts.seed_dataset import seed_database  # noqa: E402


@pytest.fixture(scope="session")
def test_engine() -> Generator:
    validate_test_database_url(TEST_DATABASE_URL, _ORIGINAL_APP_DATABASE_URL)
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_seeded_db(test_engine) -> Generator[str, None, None]:
    """Run Alembic migrations to head and seed the dataset ONLY on the validated test DB."""
    validate_test_database_url(TEST_DATABASE_URL, _ORIGINAL_APP_DATABASE_URL)
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")
    seed_database(TEST_DATABASE_URL)
    yield TEST_DATABASE_URL


@pytest.fixture()
def db_session(migrated_seeded_db: str, test_engine) -> Generator[Session, None, None]:
    SessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(migrated_seeded_db: str, test_engine) -> Generator[TestClient, None, None]:
    """FastAPI TestClient with get_db explicitly overridden to the isolated test DB."""
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()

    SessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db() -> Generator[Session, None, None]:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def cleanup_test_tables(migrated_seeded_db: str, test_engine) -> Generator[None, None, None]:
    """Clean mutable user/operational rows ONLY in the validated dedicated test DB."""
    yield
    validate_test_database_url(TEST_DATABASE_URL, _ORIGINAL_APP_DATABASE_URL)
    with test_engine.begin() as conn:
        conn.execute(text("DELETE FROM revoked_tokens"))
        conn.execute(text("DELETE FROM rate_limit_buckets"))
        conn.execute(text("DELETE FROM audit_logs"))
        conn.execute(text("DELETE FROM orders"))
        conn.execute(text("DELETE FROM users"))
