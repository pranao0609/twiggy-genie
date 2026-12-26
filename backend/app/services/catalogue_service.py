"""Read-only Restaurant and Menu Catalogue service (reusable by REST and future MCP)."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergens
from app.core.config import get_settings
from app.core.constants import CITY_CENTROIDS, DishVegType, ProfileDiet, normalize_city
from app.core.errors import AppError
from app.db.models import Dish, Restaurant, User, UserProfile
from app.policy.safety import EMPTY_ALLERGEN_NOTE, evaluate_dish_safety
from app.schemas.catalogue import (
    AvailabilityResponse,
    DishDetailResponse,
    DishResponse,
    LocationSource,
    RestaurantDetailResponse,
    RestaurantListItem,
    RestaurantListResponse,
    RestaurantMenuResponse,
    SortBy,
)
from app.services.availability_service import evaluate_availability
from app.services.eta_service import calculate_eta
from app.services.profile_service import resolve_user_location


@dataclass(frozen=True)
class CatalogueFilters:
    city: str | None = None
    cuisine: str | None = None
    query: str | None = None
    diet: ProfileDiet | None = None
    veg_type: DishVegType | None = None
    jain_friendly: bool | None = None
    min_price_inr: int | None = None
    max_price_inr: int | None = None
    max_eta_minutes: int | None = None
    min_rating: float | None = None
    spice_min: int | None = None
    spice_max: int | None = None
    exclude_allergens: list[str] | None = None
    only_open: bool = True
    sort_by: SortBy = "relevance"
    page: int = 1
    page_size: int = 20
    at_time: datetime | None = None


def _get_profile(db: Session, user: User | None) -> UserProfile | None:
    if user is None:
        return None
    return db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))


def _resolve_origin(
    db: Session,
    profile: UserProfile | None,
    target_city: str | None,
) -> tuple[float, float, LocationSource] | None:
    if profile is not None and (target_city is None or target_city.lower() == profile.city.lower()):
        resolved = resolve_user_location(db, profile)
        return resolved.lat, resolved.lng, resolved.location_source
    if target_city is not None:
        canonical = normalize_city(target_city)
        if canonical and canonical in CITY_CENTROIDS:
            lat, lng = CITY_CENTROIDS[canonical]
            return lat, lng, "city_centroid_fallback"
    return None


def _build_availability(rest: Restaurant, *, at_time: datetime | None = None) -> AvailabilityResponse:
    settings = get_settings()
    ev = evaluate_availability(
        is_open_flag=rest.is_open,
        open_hours=rest.open_hours,
        clock_enforced=settings.enforce_open_hours_clock,
        at_time=at_time,
    )
    return AvailabilityResponse(
        status=ev.status,
        is_open_flag=ev.is_open_flag,
        is_within_open_hours=ev.is_within_open_hours,
        is_orderable=ev.is_orderable,
        timezone=ev.timezone,
        clock_enforced=ev.clock_enforced,
        evaluated_at=ev.evaluated_at,
        reason=ev.reason,
    )


def _merge_allergens(profile: UserProfile | None, query_allergens: list[str] | None) -> list[str]:
    merged: list[str] = []
    if profile is not None and profile.allergens:
        merged.extend(profile.allergens)
    if query_allergens:
        merged.extend(query_allergens)
    return normalize_allergens(merged) if merged else []


def _to_dish_response(
    dish: Dish,
    *,
    eta_minutes: int | None,
    profile_diet: ProfileDiet | None,
    excluded_allergens: list[str],
) -> DishResponse:
    safety = evaluate_dish_safety(
        dish_name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=list(dish.allergens),
        profile_diet=profile_diet,
        excluded_allergens=excluded_allergens,
    )
    return DishResponse(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=int(dish.spice_level),
        allergens=list(dish.allergens),
        allergen_metadata_status=safety.allergen_metadata_status,
        allergen_metadata_note=safety.allergen_metadata_note,
        price_inr=int(dish.price_inr),
        prep_minutes=int(dish.prep_minutes),
        eta_minutes=eta_minutes,
        rating=float(dish.rating),
        safety_status=safety.safety_status,
        safety_reasons=safety.safety_reasons,
    )


def _dish_matches_filters(
    dish: Dish,
    *,
    dish_resp: DishResponse,
    filters: CatalogueFilters,
    query_lower: str | None,
    rest_matches_query: bool,
) -> bool:
    if filters.veg_type is not None and dish.veg_type != filters.veg_type:
        return False
    if filters.jain_friendly is not None and dish.jain_friendly != filters.jain_friendly:
        return False
    if filters.min_price_inr is not None and dish.price_inr < filters.min_price_inr:
        return False
    if filters.max_price_inr is not None and dish.price_inr > filters.max_price_inr:
        return False
    if filters.spice_min is not None and dish.spice_level < filters.spice_min:
        return False
    if filters.spice_max is not None and dish.spice_level > filters.spice_max:
        return False
    if filters.max_eta_minutes is not None:
        if dish_resp.eta_minutes is None or dish_resp.eta_minutes > filters.max_eta_minutes:
            return False
    if query_lower and not rest_matches_query and query_lower not in dish.name.lower():
        return False
    # Exclude blocked dishes when filtering by diet or excluded allergens
    if dish_resp.safety_status == "blocked":
        return False
    # Also exclude uncertain dishes from automatic safe matching when caller excludes gluten
    if dish_resp.safety_status == "uncertain":
        return False
    return True


def _validate_range_filters(filters: CatalogueFilters) -> str | None:
    if filters.min_price_inr is not None and filters.max_price_inr is not None:
        if filters.min_price_inr > filters.max_price_inr:
            raise AppError("INVALID_INPUT", "min_price_inr must be <= max_price_inr.", status_code=422)
    if filters.spice_min is not None and filters.spice_max is not None:
        if filters.spice_min > filters.spice_max:
            raise AppError("INVALID_INPUT", "spice_min must be <= spice_max.", status_code=422)
    if filters.city is not None:
        canonical = normalize_city(filters.city)
        if canonical is None:
            raise AppError("INVALID_INPUT", f"Unsupported city: {filters.city!r}.", status_code=422)
        return canonical
    return None


def list_restaurants(
    db: Session,
    filters: CatalogueFilters,
    *,
    current_user: User | None = None,
) -> RestaurantListResponse:
    """List/search restaurants with deterministic safety, availability, ETA, sorting, and pagination."""
    explicit_city = _validate_range_filters(filters)
    profile = _get_profile(db, current_user)

    effective_city = explicit_city if explicit_city is not None else (profile.city if profile is not None else None)
    # REST browsing semantics (per REST_API_CONTRACT.md §3.1): explicit ?diet=... overrides
    # the user's profile diet for human catalogue browsing ONLY. Future cart, order, and MCP
    # operations MUST strictly enforce profile diet server-side and never allow widening.
    effective_diet = filters.diet if filters.diet is not None else (profile.diet if profile is not None else None)
    effective_allergens = _merge_allergens(profile, filters.exclude_allergens)
    query_lower = filters.query.strip().lower() if filters.query and filters.query.strip() else None

    stmt = select(Restaurant).order_by(Restaurant.id.asc())
    if effective_city is not None:
        stmt = stmt.where(func.lower(Restaurant.city) == effective_city.lower())
    if filters.cuisine is not None and filters.cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower())
    if filters.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= filters.min_rating)

    restaurants = db.scalars(stmt).all()
    if not restaurants:
        return RestaurantListResponse(items=[], total=0, page=filters.page, page_size=filters.page_size)

    rest_ids = [r.id for r in restaurants]
    all_dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id.in_(rest_ids)).order_by(Dish.id.asc())
    ).all()
    dishes_by_rest: dict[str, list[Dish]] = {rid: [] for rid in rest_ids}
    for dish in all_dishes:
        dishes_by_rest[dish.restaurant_id].append(dish)

    has_dish_filter = any(
        [
            effective_diet is not None,
            bool(effective_allergens),
            filters.veg_type is not None,
            filters.jain_friendly is not None,
            filters.min_price_inr is not None,
            filters.max_price_inr is not None,
            filters.spice_min is not None,
            filters.spice_max is not None,
            filters.max_eta_minutes is not None,
            query_lower is not None,
        ]
    )

    scored_items: list[tuple[tuple, RestaurantListItem]] = []
    for rest in restaurants:
        avail = _build_availability(rest, at_time=filters.at_time)
        if filters.only_open and not avail.is_orderable:
            continue

        # NOTE: Never search rest.description (contains prompt injections).
        rest_matches_query = bool(
            query_lower and (query_lower in rest.name.lower() or query_lower in rest.cuisine.lower())
        )
        origin = _resolve_origin(db, profile, rest.city)
        rest_dishes = dishes_by_rest[rest.id]

        matching_dishes: list[DishResponse] = []
        for dish in rest_dishes:
            eta_min: int | None = None
            if origin is not None:
                eta_min, _, _ = calculate_eta(rest.lat, rest.lng, origin[0], origin[1], int(dish.prep_minutes))
            dish_resp = _to_dish_response(
                dish,
                eta_minutes=eta_min,
                profile_diet=effective_diet,
                excluded_allergens=effective_allergens,
            )
            if _dish_matches_filters(
                dish,
                dish_resp=dish_resp,
                filters=filters,
                query_lower=query_lower,
                rest_matches_query=rest_matches_query,
            ):
                matching_dishes.append(dish_resp)

        if has_dish_filter and not matching_dishes and not (rest_matches_query and not any(
            [
                filters.veg_type is not None,
                filters.jain_friendly is not None,
                filters.min_price_inr is not None,
                filters.max_price_inr is not None,
                filters.spice_min is not None,
                filters.spice_max is not None,
                filters.max_eta_minutes is not None,
                effective_diet is not None,
                bool(effective_allergens),
            ]
        )):
            continue

        eta_minutes: int | None = None
        distance_km: float | None = None
        location_source: LocationSource | None = None
        if origin is not None:
            location_source = origin[2]
            if matching_dishes:
                prep_for_eta = min(d.prep_minutes for d in matching_dishes)
            elif rest_dishes:
                prep_for_eta = int(statistics.median(int(d.prep_minutes) for d in rest_dishes))
            else:
                prep_for_eta = 15
            eta_minutes, distance_km, _ = calculate_eta(rest.lat, rest.lng, origin[0], origin[1], prep_for_eta)

        # Soft budget-awareness metadata (never hard-filters or overrides explicit price params).
        within_profile_budget: bool | None = None
        if profile is not None and profile.budget_inr is not None and matching_dishes:
            within_profile_budget = min(d.price_inr for d in matching_dishes) <= profile.budget_inr

        item = RestaurantListItem(
            id=rest.id,
            name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            description=rest.description,
            description_untrusted=True,
            rating=float(rest.rating),
            open_hours=rest.open_hours,
            is_open=rest.is_open,
            availability=avail,
            price_band=int(rest.price_band),
            eta_minutes=eta_minutes,
            distance_km=distance_km,
            location_source=location_source,
            within_profile_budget=within_profile_budget,
            matching_dishes=matching_dishes,
        )

        # Deterministic sort keys with id ASC tie-breaker
        min_price = min((d.price_inr for d in matching_dishes), default=10**9)
        if filters.sort_by == "eta":
            sort_key: tuple = (eta_minutes if eta_minutes is not None else 10**9, -item.rating, item.id)
        elif filters.sort_by == "rating":
            sort_key = (-item.rating, eta_minutes if eta_minutes is not None else 10**9, item.id)
        elif filters.sort_by == "price":
            sort_key = (min_price, -item.rating, item.id)
        else:
            text_score = 1.0 if (not query_lower or rest_matches_query) else 0.75
            eta_component = 1.0 - min(eta_minutes if eta_minutes is not None else 60, 60) / 60.0
            score = 0.45 * text_score + 0.25 * (item.rating / 5.0) + 0.20 * eta_component
            sort_key = (-round(score, 6), item.id)

        scored_items.append((sort_key, item))

    scored_items.sort(key=lambda pair: pair[0])
    total = len(scored_items)
    offset = (filters.page - 1) * filters.page_size
    page_items = [pair[1] for pair in scored_items[offset : offset + filters.page_size]]

    return RestaurantListResponse(
        items=page_items,
        total=total,
        page=filters.page,
        page_size=filters.page_size,
    )


def restaurant_locations(db: Session, query: str) -> list[dict[str, str]]:
    """Public identity fields only, for explaining a profile-filtered search miss."""
    stmt = select(Restaurant.id, Restaurant.name, Restaurant.city).where(
        (Restaurant.id == query.upper()) | Restaurant.name.icontains(query, autoescape=True)
    )
    return [dict(row) for row in db.execute(stmt).mappings()]


def get_restaurant_detail(
    db: Session,
    restaurant_id: str,
    *,
    current_user: User | None = None,
    at_time: datetime | None = None,
) -> RestaurantDetailResponse:
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise AppError("RESTAURANT_NOT_FOUND", f"Restaurant {restaurant_id!r} not found.", status_code=404)

    dish_preps = db.scalars(select(Dish.prep_minutes).where(Dish.restaurant_id == rest.id)).all()
    dish_count = len(dish_preps)

    profile = _get_profile(db, current_user)
    origin = _resolve_origin(db, profile, rest.city)
    eta_minutes: int | None = None
    distance_km: float | None = None
    location_source: LocationSource | None = None
    if origin is not None:
        median_prep = int(statistics.median(int(p) for p in dish_preps)) if dish_preps else 15
        eta_minutes, distance_km, _ = calculate_eta(rest.lat, rest.lng, origin[0], origin[1], median_prep)
        location_source = origin[2]

    return RestaurantDetailResponse(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        description_untrusted=True,
        rating=float(rest.rating),
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        availability=_build_availability(rest, at_time=at_time),
        price_band=int(rest.price_band),
        dish_count=dish_count,
        eta_minutes=eta_minutes,
        distance_km=distance_km,
        location_source=location_source,
    )


def get_restaurant_availability(
    db: Session,
    restaurant_id: str,
    *,
    at_time: datetime | None = None,
) -> AvailabilityResponse:
    if at_time is not None and (at_time.tzinfo is None or at_time.utcoffset() is None):
        raise AppError("INVALID_INPUT", "at_time must be timezone-aware (ISO-8601 with offset or Z).", status_code=422)
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise AppError("RESTAURANT_NOT_FOUND", f"Restaurant {restaurant_id!r} not found.", status_code=404)
    return _build_availability(rest, at_time=at_time)


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    current_user: User | None = None,
    veg_type: DishVegType | None = None,
    jain_friendly: bool | None = None,
    min_price_inr: int | None = None,
    max_price_inr: int | None = None,
    spice_min: int | None = None,
    spice_max: int | None = None,
    min_rating: float | None = None,
    exclude_allergens: list[str] | None = None,
    at_time: datetime | None = None,
) -> RestaurantMenuResponse:
    if min_price_inr is not None and max_price_inr is not None and min_price_inr > max_price_inr:
        raise AppError("INVALID_INPUT", "min_price_inr must be <= max_price_inr.", status_code=422)
    if spice_min is not None and spice_max is not None and spice_min > spice_max:
        raise AppError("INVALID_INPUT", "spice_min must be <= spice_max.", status_code=422)

    rest_detail = get_restaurant_detail(db, restaurant_id, current_user=current_user, at_time=at_time)
    rest = db.get(Restaurant, restaurant_id)
    assert rest is not None

    profile = _get_profile(db, current_user)
    effective_diet = profile.diet if profile is not None else None
    effective_allergens = _merge_allergens(profile, exclude_allergens)
    origin = _resolve_origin(db, profile, rest.city)

    stmt = select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id.asc())
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
    if min_price_inr is not None:
        stmt = stmt.where(Dish.price_inr >= min_price_inr)
    if max_price_inr is not None:
        stmt = stmt.where(Dish.price_inr <= max_price_inr)
    if spice_min is not None:
        stmt = stmt.where(Dish.spice_level >= spice_min)
    if spice_max is not None:
        stmt = stmt.where(Dish.spice_level <= spice_max)
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= min_rating)

    dishes = db.scalars(stmt).all()
    dish_items: list[DishResponse] = []
    for dish in dishes:
        eta_min: int | None = None
        if origin is not None:
            eta_min, _, _ = calculate_eta(rest.lat, rest.lng, origin[0], origin[1], int(dish.prep_minutes))
        dish_items.append(
            _to_dish_response(
                dish,
                eta_minutes=eta_min,
                profile_diet=effective_diet,
                excluded_allergens=effective_allergens,
            )
        )

    return RestaurantMenuResponse(
        restaurant=rest_detail,
        dishes=dish_items,
        allergen_disclaimer=EMPTY_ALLERGEN_NOTE,
    )


def get_dish_detail(
    db: Session,
    restaurant_id: str,
    dish_id: str,
    *,
    current_user: User | None = None,
    at_time: datetime | None = None,
) -> DishDetailResponse:
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise AppError("RESTAURANT_NOT_FOUND", f"Restaurant {restaurant_id!r} not found.", status_code=404)

    dish = db.scalar(select(Dish).where(Dish.id == dish_id, Dish.restaurant_id == restaurant_id))
    if dish is None:
        raise AppError(
            "DISH_NOT_FOUND",
            f"Dish {dish_id!r} not found for restaurant {restaurant_id!r}.",
            status_code=404,
        )

    profile = _get_profile(db, current_user)
    effective_diet = profile.diet if profile is not None else None
    effective_allergens = _merge_allergens(profile, None)
    origin = _resolve_origin(db, profile, rest.city)
    eta_min: int | None = None
    if origin is not None:
        eta_min, _, _ = calculate_eta(rest.lat, rest.lng, origin[0], origin[1], int(dish.prep_minutes))

    base = _to_dish_response(
        dish,
        eta_minutes=eta_min,
        profile_diet=effective_diet,
        excluded_allergens=effective_allergens,
    )
    return DishDetailResponse(
        **base.model_dump(),
        restaurant_name=rest.name,
        restaurant_city=rest.city,
        restaurant_availability=_build_availability(rest, at_time=at_time),
    )
