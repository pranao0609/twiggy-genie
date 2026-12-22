"""Tests 1–5: PostgreSQL connection, migrations, dataset counts, IDs, and idempotency."""

from __future__ import annotations

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from app.db.models import Dish, Restaurant
from scripts.seed_dataset import seed_database

EXPECTED_TABLES = {
    "users",
    "user_profiles",
    "addresses",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "order_confirmations",
    "high_value_approvals",
    "orders",
    "order_items",
    "order_status_events",
    "conversations",
    "messages",
    "user_preferences",
    "audit_logs",
    "rate_limit_buckets",
    "revoked_tokens",
}


def test_database_connection(db_session: Session) -> None:
    result = db_session.scalar(text("SELECT 1"))
    assert result == 1


def test_initial_migrations_create_all_stage1_tables(db_session: Session) -> None:
    inspector = inspect(db_session.get_bind())
    actual_tables = set(inspector.get_table_names())
    missing = EXPECTED_TABLES - actual_tables
    assert not missing, f"Missing expected tables: {sorted(missing)}"

    # Verify native PostgreSQL enums exist
    enums = {
        row[0]
        for row in db_session.execute(
            text("SELECT typname FROM pg_type WHERE typtype = 'e'")
        ).all()
    }
    assert {
        "profile_diet_enum",
        "dish_veg_type_enum",
        "order_status_enum",
        "confirmation_status_enum",
        "message_role_enum",
    }.issubset(enums)


def test_check_constraint_names_match_orm_metadata(db_session: Session) -> None:
    from sqlalchemy import CheckConstraint

    from app.db import models  # noqa: F401
    from app.db.base import Base

    expected_cks: dict[tuple[str, str], str] = {}
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if isinstance(constraint, CheckConstraint) and constraint.name:
                expected_cks[(table.name, constraint.name)] = str(constraint.name)

    actual_rows = db_session.execute(
        text(
            """
            SELECT t.relname, c.conname
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE c.contype = 'c' AND n.nspname = current_schema()
            """
        )
    ).all()
    actual_cks = {(r[0], r[1]) for r in actual_rows}

    doubled = [(t, n) for (t, n) in actual_cks if n.startswith(f"ck_{t}_ck_{t}_")]
    assert not doubled, f"Found doubled check constraint names: {sorted(doubled)}"

    missing = set(expected_cks.keys()) - actual_cks
    assert not missing, f"ORM CheckConstraints missing in PostgreSQL: {sorted(missing)}"


def test_seeded_record_counts(db_session: Session) -> None:
    rest_count = db_session.scalar(select(func.count()).select_from(Restaurant))
    dish_count = db_session.scalar(select(func.count()).select_from(Dish))
    closed_count = db_session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
    )
    spice_zero_count = db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.spice_level == 0)
    )
    assert rest_count == 120
    assert dish_count == 3000
    assert closed_count == 9
    assert spice_zero_count == 430


def test_original_restaurant_and_dish_ids_preserved(db_session: Session) -> None:
    r001 = db_session.get(Restaurant, "R001")
    r004 = db_session.get(Restaurant, "R004")
    r120 = db_session.get(Restaurant, "R120")
    assert r001 is not None and r001.city == "Bengaluru"
    assert r004 is not None and r004.name == "Royal Corner 4"
    assert r120 is not None

    d0001 = db_session.get(Dish, "D0001")
    d0076 = db_session.get(Dish, "D0076")
    d0763 = db_session.get(Dish, "D0763")
    d0774 = db_session.get(Dish, "D0774")
    d3000 = db_session.get(Dish, "D3000")
    assert d0001 is not None and d0001.restaurant_id == "R001"
    assert d0076 is not None and d0076.restaurant_id == "R004" and d0076.price_inr == 343
    # Repeated dish records preserved (exact non-ID duplicate pair in R031)
    assert d0763 is not None and d0774 is not None and d0763.name == d0774.name
    assert d3000 is not None


def test_seed_idempotency(migrated_seeded_db: str) -> None:
    stats_first = seed_database(migrated_seeded_db)
    stats_second = seed_database(migrated_seeded_db)
    assert stats_first["db_restaurants"] == 120
    assert stats_second["db_restaurants"] == 120
    assert stats_first["db_dishes"] == 3000
    assert stats_second["db_dishes"] == 3000


def test_ready_endpoint(client) -> None:
    resp = client.get("/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["restaurants"] == 120
    assert body["dishes"] == 3000
