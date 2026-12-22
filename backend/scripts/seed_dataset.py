#!/usr/bin/env python3
"""
Idempotent PostgreSQL dataset seeder for Twiggy Genie (Stage 2.3).

Loads exact source records from data/extracted/twiggy_genie_v1/restaurants.json
and dishes.json, preserving all original IDs (R001-R120, D0001-D3000) and all
repeated dish rows without modifying source files.

Usage:
    python scripts/seed_dataset.py
    python scripts/seed_dataset.py --data-dir data/extracted/twiggy_genie_v1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

# Ensure backend root is importable when invoked as `python scripts/seed_dataset.py`
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.constants import DishVegType  # noqa: E402
from app.db.models import Dish, Restaurant  # noqa: E402

DEFAULT_DATA_DIR = BACKEND_ROOT / "data" / "extracted" / "twiggy_genie_v1"

REQUIRED_RESTAURANT_KEYS = {
    "id", "name", "city", "cuisine", "description",
    "lat", "lng", "rating", "open_hours", "is_open", "price_band",
}
REQUIRED_DISH_KEYS = {
    "id", "restaurant_id", "name", "veg_type", "jain_friendly",
    "spice_level", "allergens", "price", "prep_minutes", "rating",
}


def validate_restaurant(rec: dict[str, Any], index: int) -> dict[str, Any]:
    missing = REQUIRED_RESTAURANT_KEYS - set(rec.keys())
    if missing:
        raise ValueError(f"Restaurant row {index} ({rec.get('id')}) missing fields: {sorted(missing)}")
    if not isinstance(rec["is_open"], bool):
        raise ValueError(f"Restaurant {rec['id']} has non-bool is_open: {rec['is_open']!r}")
    if not (1 <= int(rec["price_band"]) <= 4):
        raise ValueError(f"Restaurant {rec['id']} price_band out of range 1..4: {rec['price_band']!r}")
    lat, lng = float(rec["lat"]), float(rec["lng"])
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        raise ValueError(f"Restaurant {rec['id']} invalid coordinates: ({lat}, {lng})")
    rating = Decimal(str(rec["rating"]))
    if not (Decimal("0.0") <= rating <= Decimal("5.0")):
        raise ValueError(f"Restaurant {rec['id']} invalid rating: {rating}")
    return {
        "id": str(rec["id"]),
        "name": str(rec["name"]),
        "city": str(rec["city"]),
        "cuisine": str(rec["cuisine"]),
        "description": str(rec["description"]),
        "lat": lat,
        "lng": lng,
        "rating": rating,
        "open_hours": str(rec["open_hours"]),
        "is_open": rec["is_open"],
        "price_band": int(rec["price_band"]),
    }


def validate_dish(rec: dict[str, Any], index: int, restaurant_ids: set[str]) -> dict[str, Any]:
    missing = REQUIRED_DISH_KEYS - set(rec.keys())
    if missing:
        raise ValueError(f"Dish row {index} ({rec.get('id')}) missing fields: {sorted(missing)}")
    rest_id = str(rec["restaurant_id"])
    if rest_id not in restaurant_ids:
        raise ValueError(f"Dish {rec['id']} references unknown restaurant_id: {rest_id!r}")
    veg_type = DishVegType(str(rec["veg_type"]))
    jain_friendly = rec["jain_friendly"]
    if not isinstance(jain_friendly, bool):
        raise ValueError(f"Dish {rec['id']} non-bool jain_friendly: {jain_friendly!r}")
    if jain_friendly and veg_type != DishVegType.VEG:
        raise ValueError(f"Dish {rec['id']} violates jain_friendly requires veg_type='veg'")
    spice_level = int(rec["spice_level"])
    if not (0 <= spice_level <= 5):
        raise ValueError(f"Dish {rec['id']} spice_level out of range 0..5: {spice_level!r}")
    allergens_raw = rec["allergens"]
    if not isinstance(allergens_raw, list) or not all(isinstance(a, str) for a in allergens_raw):
        raise ValueError(f"Dish {rec['id']} invalid allergens list: {allergens_raw!r}")
    price_inr = int(rec["price"])
    if price_inr <= 0:
        raise ValueError(f"Dish {rec['id']} non-positive price: {price_inr!r}")
    prep_minutes = int(rec["prep_minutes"])
    if prep_minutes <= 0:
        raise ValueError(f"Dish {rec['id']} non-positive prep_minutes: {prep_minutes!r}")
    rating = Decimal(str(rec["rating"]))
    if not (Decimal("0.0") <= rating <= Decimal("5.0")):
        raise ValueError(f"Dish {rec['id']} invalid rating: {rating}")
    return {
        "id": str(rec["id"]),
        "restaurant_id": rest_id,
        "name": str(rec["name"]),
        "veg_type": veg_type,
        "jain_friendly": jain_friendly,
        "spice_level": spice_level,
        "allergens": [a.strip().lower() for a in allergens_raw],
        "price_inr": price_inr,
        "prep_minutes": prep_minutes,
        "rating": rating,
    }


def seed_database(database_url: str, data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    """Seed restaurants.json and dishes.json idempotently into PostgreSQL."""
    rest_path = data_dir / "restaurants.json"
    dish_path = data_dir / "dishes.json"
    if not rest_path.is_file() or not dish_path.is_file():
        raise FileNotFoundError(f"Expected restaurants.json and dishes.json under {data_dir}")

    raw_restaurants = json.loads(rest_path.read_text(encoding="utf-8"))
    raw_dishes = json.loads(dish_path.read_text(encoding="utf-8"))

    restaurants = [validate_restaurant(r, i) for i, r in enumerate(raw_restaurants)]
    restaurant_ids = {r["id"] for r in restaurants}
    dishes = [validate_dish(d, i, restaurant_ids) for i, d in enumerate(raw_dishes)]

    engine = create_engine(database_url, pool_pre_ping=True, future=True)
    with Session(engine) as session:
        rest_stmt = pg_insert(Restaurant).values(restaurants)
        rest_stmt = rest_stmt.on_conflict_do_update(
            index_elements=[Restaurant.id],
            set_={
                "name": rest_stmt.excluded.name,
                "city": rest_stmt.excluded.city,
                "cuisine": rest_stmt.excluded.cuisine,
                "description": rest_stmt.excluded.description,
                "lat": rest_stmt.excluded.lat,
                "lng": rest_stmt.excluded.lng,
                "rating": rest_stmt.excluded.rating,
                "open_hours": rest_stmt.excluded.open_hours,
                "is_open": rest_stmt.excluded.is_open,
                "price_band": rest_stmt.excluded.price_band,
            },
        )
        session.execute(rest_stmt)

        dish_stmt = pg_insert(Dish).values(dishes)
        dish_stmt = dish_stmt.on_conflict_do_update(
            index_elements=[Dish.id],
            set_={
                "restaurant_id": dish_stmt.excluded.restaurant_id,
                "name": dish_stmt.excluded.name,
                "veg_type": dish_stmt.excluded.veg_type,
                "jain_friendly": dish_stmt.excluded.jain_friendly,
                "spice_level": dish_stmt.excluded.spice_level,
                "allergens": dish_stmt.excluded.allergens,
                "price_inr": dish_stmt.excluded.price_inr,
                "prep_minutes": dish_stmt.excluded.prep_minutes,
                "rating": dish_stmt.excluded.rating,
            },
        )
        session.execute(dish_stmt)
        session.commit()

        rest_count = int(session.scalar(select(func.count()).select_from(Restaurant)) or 0)
        dish_count = int(session.scalar(select(func.count()).select_from(Dish)) or 0)
        closed_count = int(
            session.scalar(select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))) or 0
        )
        spice_zero_count = int(
            session.scalar(select(func.count()).select_from(Dish).where(Dish.spice_level == 0)) or 0
        )

    engine.dispose()
    return {
        "source_restaurants": len(restaurants),
        "source_dishes": len(dishes),
        "db_restaurants": rest_count,
        "db_dishes": dish_count,
        "db_closed_restaurants": closed_count,
        "db_spice_level_zero": spice_zero_count,
    }


def _resolve_database_url() -> str:
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        return env_url
    env_file = BACKEND_ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("DATABASE_URL="):
                return stripped.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("DATABASE_URL environment variable (or .env entry) is required.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotently seed Twiggy Genie dataset into PostgreSQL.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()

    try:
        db_url = _resolve_database_url()
        stats = seed_database(db_url, args.data_dir)
    except Exception as exc:
        print(f"ERROR: Dataset seeding failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"status": "ok", **stats}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
