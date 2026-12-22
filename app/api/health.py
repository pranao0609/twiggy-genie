"""Health and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import Dish, Restaurant
from app.db.session import get_db


router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
        rest_count = int(db.scalar(select(func.count()).select_from(Restaurant)) or 0)
        dish_count = int(db.scalar(select(func.count()).select_from(Dish)) or 0)
        seeded = rest_count >= 120 and dish_count >= 3000
        status_code = 200 if seeded else 503
        return JSONResponse(
            status_code=status_code,
            content={
                "status": "ready" if seeded else "not_seeded",
                "db": "ok",
                "restaurants": rest_count,
                "dishes": dish_count,
            },
        )
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "db": "error"},
        )
