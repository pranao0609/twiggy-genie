"""Stage 5 Restaurant and Menu Catalogue REST API router (M2)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import get_optional_auth
from app.core.allergens import normalize_allergens
from app.core.constants import DishVegType, ProfileDiet
from app.core.errors import AppError
from app.db.models import User
from app.db.session import get_db
from app.schemas.catalogue import (
    AvailabilityResponse,
    DishDetailResponse,
    RestaurantDetailResponse,
    RestaurantListResponse,
    RestaurantMenuResponse,
    SortBy,
)
from app.services.catalogue_service import (
    CatalogueFilters,
    get_dish_detail,
    get_restaurant_availability,
    get_restaurant_detail,
    get_restaurant_menu,
    list_restaurants,
)

router = APIRouter(prefix="/api/restaurants", tags=["catalogue"])


def _parse_exclude_allergens(raw: str | None) -> list[str] | None:
    if raw is None or not raw.strip():
        return None
    parts = [p for p in raw.split(",")]
    try:
        return normalize_allergens(parts)
    except ValueError as exc:
        raise AppError("INVALID_INPUT", str(exc), status_code=422) from exc


def _extract_user(auth: tuple[User, dict[str, Any]] | None) -> User | None:
    return auth[0] if auth is not None else None


@router.get("", response_model=RestaurantListResponse)
def get_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    query: str | None = Query(default=None, max_length=120),
    diet: ProfileDiet | None = Query(default=None),
    veg_type: DishVegType | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    min_price_inr: int | None = Query(default=None, ge=1),
    max_price_inr: int | None = Query(default=None, ge=1),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    spice_min: int | None = Query(default=None, ge=0, le=5),
    spice_max: int | None = Query(default=None, ge=0, le=5),
    exclude_allergens: str | None = Query(default=None),
    only_open: bool = Query(
        default=True,
        description="Filters by is_orderable under current ENFORCE_OPEN_HOURS_CLOCK policy.",
    ),
    sort_by: SortBy = Query(default="relevance"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    auth: tuple[User, dict[str, Any]] | None = Depends(get_optional_auth),
    db: Session = Depends(get_db),
) -> RestaurantListResponse:
    filters = CatalogueFilters(
        city=city,
        cuisine=cuisine,
        query=query,
        diet=diet,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        min_price_inr=min_price_inr,
        max_price_inr=max_price_inr,
        max_eta_minutes=max_eta_minutes,
        min_rating=min_rating,
        spice_min=spice_min,
        spice_max=spice_max,
        exclude_allergens=_parse_exclude_allergens(exclude_allergens),
        only_open=only_open,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )
    return list_restaurants(db, filters, current_user=_extract_user(auth))


@router.get("/{restaurant_id}", response_model=RestaurantDetailResponse)
def read_restaurant(
    restaurant_id: str,
    auth: tuple[User, dict[str, Any]] | None = Depends(get_optional_auth),
    db: Session = Depends(get_db),
) -> RestaurantDetailResponse:
    return get_restaurant_detail(db, restaurant_id, current_user=_extract_user(auth))


@router.get("/{restaurant_id}/availability", response_model=AvailabilityResponse)
def read_restaurant_availability(
    restaurant_id: str,
    at_time: datetime | None = Query(
        default=None,
        description="Optional ISO-8601 timezone-aware timestamp evaluated in Asia/Kolkata.",
    ),
    auth: tuple[User, dict[str, Any]] | None = Depends(get_optional_auth),
    db: Session = Depends(get_db),
) -> AvailabilityResponse:
    _ = auth
    return get_restaurant_availability(db, restaurant_id, at_time=at_time)


@router.get("/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def read_restaurant_menu(
    restaurant_id: str,
    veg_type: DishVegType | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    min_price_inr: int | None = Query(default=None, ge=1),
    max_price_inr: int | None = Query(default=None, ge=1),
    spice_min: int | None = Query(default=None, ge=0, le=5),
    spice_max: int | None = Query(default=None, ge=0, le=5),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    exclude_allergens: str | None = Query(default=None),
    auth: tuple[User, dict[str, Any]] | None = Depends(get_optional_auth),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    return get_restaurant_menu(
        db,
        restaurant_id,
        current_user=_extract_user(auth),
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        min_price_inr=min_price_inr,
        max_price_inr=max_price_inr,
        spice_min=spice_min,
        spice_max=spice_max,
        min_rating=min_rating,
        exclude_allergens=_parse_exclude_allergens(exclude_allergens),
    )


@router.get("/{restaurant_id}/dishes/{dish_id}", response_model=DishDetailResponse)
def read_dish_detail(
    restaurant_id: str,
    dish_id: str,
    auth: tuple[User, dict[str, Any]] | None = Depends(get_optional_auth),
    db: Session = Depends(get_db),
) -> DishDetailResponse:
    return get_dish_detail(db, restaurant_id, dish_id, current_user=_extract_user(auth))
